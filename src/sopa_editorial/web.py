"""Servidor web local (FastAPI) para el repositorio de números y estudio editorial."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .curation import (
    apply_imported_theme_json,
    apply_small_model_updates,
    build_large_model_prompt,
    build_small_model_prompt,
)
from .exporter import export_issue_package
from .llm_runners import run_large_model_via_agy, run_small_model_via_api
from .models import (
    Issue,
    IssueLinks,
    IssueSpecs,
    IssueStatus,
    ListApprovalStatus,
    create_empty_issue,
)
from .solver import generate_issue_puzzles, generate_puzzle
from .spanish import clean_display_word, normalize_for_grid, slugify
from .storage import IssueStore
from .svg_renderer import (
    render_dotted_notes_page_svg,
    render_full_puzzle_page_svg,
    render_grid_only_svg,
    render_main_cover_svg,
    render_section_cover_svg,
    render_solutions_cover_svg,
)
from .validator import validate_issue, validate_word_list

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Revista de Sopa de Letras — Estudio Editorial")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

store = IssueStore()


class CreateIssueRequest(BaseModel):
    number: int
    title: str
    subtitle: str = "Glosario sensorial en ochenta sopas de letras"
    edition_date: str = ""
    themes: list[str] = []


class UpdateIssueMetaRequest(BaseModel):
    number: Optional[int] = None
    title: Optional[str] = None
    subtitle: Optional[str] = None
    tagline: Optional[str] = None
    status: Optional[IssueStatus] = None
    edition_date: Optional[str] = None
    isbn: Optional[str] = None
    sku: Optional[str] = None
    price: Optional[str] = None
    links: Optional[IssueLinks] = None
    notes: Optional[str] = None
    specs: Optional[IssueSpecs] = None


class UpdateThemeRequest(BaseModel):
    title: Optional[str] = None
    sensory_brief: Optional[str] = None
    epigraph: Optional[str] = None
    accent_color: Optional[str] = None


class UpdateListRequest(BaseModel):
    title: Optional[str] = None
    subtitle: Optional[str] = None
    words: Optional[list[str]] = None
    status: Optional[ListApprovalStatus] = None
    reviewer_note: Optional[str] = None
    seed: Optional[int] = None


class ImportJsonRequest(BaseModel):
    raw_json: str


class GenerateRequest(BaseModel):
    only_approved: bool = False


def _load_or_404(issue_id: str) -> Issue:
    try:
        return store.load_issue(issue_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/", response_class=HTMLResponse)
def index_page() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/api/issues")
def api_list_issues() -> list[dict]:
    return store.list_issues()


@app.post("/api/issues")
def api_create_issue(req: CreateIssueRequest) -> dict:
    issue_id = f"num-{req.number:03d}-{slugify(req.title)[:24]}"
    if store.issue_file(issue_id).exists():
        raise HTTPException(status_code=409, detail=f"Ya existe un número con id '{issue_id}'.")
    issue = create_empty_issue(
        issue_id=issue_id,
        number=req.number,
        title=req.title.strip(),
        subtitle=req.subtitle.strip(),
        themes_titles=[t.strip() for t in req.themes if t.strip()] or None,
    )
    issue.edition_date = req.edition_date.strip()
    store.save_issue(issue)
    return issue.model_dump(mode="json")


@app.get("/api/issues/{issue_id}")
def api_get_issue(issue_id: str) -> dict:
    issue = _load_or_404(issue_id)
    validation = validate_issue(issue)
    bundle = store.load_puzzles(issue_id)
    out_dir = store.output_dir(issue_id)
    pdf_path = out_dir / "preview" / f"{issue_id}-a5-preview.pdf"
    return {
        "issue": issue.model_dump(mode="json"),
        "validation": validation,
        "puzzles_count": len(bundle.puzzles) if bundle else 0,
        "generated_at": bundle.generated_at if bundle else None,
        "output_dir": str(out_dir.resolve()),
        "pdf_ready": pdf_path.exists(),
    }


@app.patch("/api/issues/{issue_id}")
def api_update_issue(issue_id: str, req: UpdateIssueMetaRequest) -> dict:
    issue = _load_or_404(issue_id)
    for key in req.model_fields_set:
        value = getattr(req, key)
        if value is not None:
            setattr(issue, key, value)
    store.save_issue(issue)
    return issue.model_dump(mode="json")


@app.delete("/api/issues/{issue_id}")
def api_delete_issue(issue_id: str) -> dict:
    _load_or_404(issue_id)
    store.delete_issue(issue_id)
    return {"deleted": issue_id}


@app.patch("/api/issues/{issue_id}/themes/{theme_index}")
def api_update_theme(issue_id: str, theme_index: int, req: UpdateThemeRequest) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    for key, value in req.model_dump(exclude_none=True).items():
        setattr(theme, key, value)
    store.save_issue(issue)
    return theme.model_dump(mode="json")


@app.patch("/api/issues/{issue_id}/themes/{theme_index}/lists/{list_index}")
def api_update_list(
    issue_id: str, theme_index: int, list_index: int, req: UpdateListRequest
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    wl = next((l for l in theme.lists if l.index == list_index), None)
    if not wl:
        raise HTTPException(status_code=404, detail="Lista no encontrada.")

    if req.title is not None:
        wl.title = req.title.strip()
    if req.subtitle is not None:
        wl.subtitle = req.subtitle.strip()
    if req.words is not None:
        wl.words = [clean_display_word(w) for w in req.words if clean_display_word(w)]
    if req.status is not None:
        wl.status = req.status
    if req.reviewer_note is not None:
        wl.reviewer_note = req.reviewer_note
    if req.seed is not None:
        wl.seed = req.seed

    store.save_issue(issue)
    alerts = validate_word_list(
        wl,
        theme_index=theme.index,
        grid_size=issue.specs.grid_size,
        words_per_list=issue.specs.words_per_list,
        words_per_puzzle=issue.specs.words_per_puzzle,
    )
    return {
        "list": wl.model_dump(mode="json"),
        "alerts": [a.model_dump() for a in alerts],
        "normalized_preview": [
            {"display": w, "grid": normalize_for_grid(w), "length": len(normalize_for_grid(w))}
            for w in wl.words
        ],
    }


@app.post("/api/issues/{issue_id}/themes/{theme_index}/approve-valid")
def api_approve_valid_in_theme(issue_id: str, theme_index: int) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    approved = 0
    for wl in theme.lists:
        alerts = validate_word_list(
            wl,
            theme_index=theme.index,
            grid_size=issue.specs.grid_size,
            words_per_list=issue.specs.words_per_list,
            words_per_puzzle=issue.specs.words_per_puzzle,
        )
        if not any(a.level == "error" for a in alerts):
            wl.status = ListApprovalStatus.APROBADA
            approved += 1
    store.save_issue(issue)
    return {"approved": approved}


@app.get("/api/issues/{issue_id}/prompts/large/{theme_index}")
def api_prompt_large(issue_id: str, theme_index: int) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    return {"prompt": build_large_model_prompt(issue, theme)}


@app.get("/api/issues/{issue_id}/prompts/small")
def api_prompt_small(issue_id: str, theme_index: Optional[int] = None) -> dict:
    issue = _load_or_404(issue_id)
    return {"prompt": build_small_model_prompt(issue, theme_index=theme_index)}


@app.post("/api/issues/{issue_id}/import/theme/{theme_index}")
def api_import_theme(issue_id: str, theme_index: int, req: ImportJsonRequest) -> dict:
    issue = _load_or_404(issue_id)
    try:
        text = req.raw_json.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:])
        payload = json.loads(text)
        updated = apply_imported_theme_json(issue, theme_index, payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Error al importar JSON: {exc}") from exc
    store.save_issue(issue)
    return {"updated_lists": updated}


@app.post("/api/issues/{issue_id}/run/large-agy/{theme_index}")
def api_run_large_agy(issue_id: str, theme_index: int) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    try:
        result = run_large_model_via_agy(issue, theme)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    store.save_issue(issue)
    return result


@app.post("/api/issues/{issue_id}/run/small-api")
def api_run_small_api(issue_id: str, theme_index: Optional[int] = None) -> dict:
    issue = _load_or_404(issue_id)
    try:
        result = run_small_model_via_api(issue, theme_index=theme_index)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    store.save_issue(issue)
    return result


@app.post("/api/issues/{issue_id}/import/small-updates")
def api_import_small(issue_id: str, req: ImportJsonRequest) -> dict:
    issue = _load_or_404(issue_id)
    try:
        text = req.raw_json.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:])
        payload = json.loads(text)
        updated = apply_small_model_updates(issue, payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Error al aplicar parches JSON: {exc}") from exc
    store.save_issue(issue)
    return {"updated_lists": updated}


@app.get("/api/issues/{issue_id}/preview-list/{theme_index}/{list_index}")
def api_preview_single_list(
    issue_id: str,
    theme_index: int,
    list_index: int,
    solution: bool = False,
    seed: Optional[int] = None,
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    wl = next((l for l in theme.lists if l.index == list_index), None)
    if not wl:
        raise HTTPException(status_code=404, detail="Lista no encontrada.")

    global_index = (theme_index - 1) * issue.specs.puzzles_per_theme + list_index
    wl_copy = wl.model_copy(deep=True)
    if seed is not None:
        wl_copy.seed = seed

    try:
        puzzle = generate_puzzle(
            word_list=wl_copy,
            theme=theme,
            global_index=global_index,
            grid_size=issue.specs.grid_size,
            words_per_puzzle=issue.specs.words_per_puzzle,
            allow_diagonals=issue.specs.allow_diagonals,
            allow_backwards=issue.specs.allow_backwards,
            base_seed=issue.specs.seed,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    svg = render_full_puzzle_page_svg(puzzle, issue, show_solution=solution)
    return {
        "svg": svg,
        "seed": puzzle.seed,
        "intersections": puzzle.intersections,
        "placed_words": [p.display_word for p in puzzle.placements],
        "reserve_words": [r.model_dump() for r in puzzle.reserve_words],
    }


@app.post("/api/issues/{issue_id}/generate")
def api_generate_issue(issue_id: str, req: GenerateRequest) -> dict:
    issue = _load_or_404(issue_id)
    try:
        bundle = generate_issue_puzzles(issue, only_approved=req.only_approved)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store.save_puzzles(bundle)
    result = export_issue_package(issue, bundle, store.output_dir(issue.id))
    return result


@app.get("/api/issues/{issue_id}/svg/cover-main")
def api_svg_cover_main(issue_id: str) -> Response:
    issue = _load_or_404(issue_id)
    return Response(content=render_main_cover_svg(issue), media_type="image/svg+xml")


@app.get("/api/issues/{issue_id}/svg/section/{theme_index}")
def api_svg_section_cover(issue_id: str, theme_index: int) -> Response:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    return Response(content=render_section_cover_svg(theme, issue), media_type="image/svg+xml")


@app.get("/api/issues/{issue_id}/svg/cover-solutions")
def api_svg_solutions_cover(issue_id: str) -> Response:
    issue = _load_or_404(issue_id)
    return Response(content=render_solutions_cover_svg(issue), media_type="image/svg+xml")


@app.get("/api/issues/{issue_id}/svg/dotted-page")
def api_svg_dotted_page(issue_id: str) -> Response:
    _load_or_404(issue_id)
    return Response(content=render_dotted_notes_page_svg(), media_type="image/svg+xml")


@app.get("/api/issues/{issue_id}/svg/puzzle/{global_index}")
def api_svg_puzzle(
    issue_id: str,
    global_index: int,
    solution: bool = False,
    grid_only: bool = False,
) -> Response:
    issue = _load_or_404(issue_id)
    bundle = store.load_puzzles(issue_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Aún no se han generado las sopas de este número.")
    puzzle = next((p for p in bundle.puzzles if p.global_index == global_index), None)
    if not puzzle:
        raise HTTPException(status_code=404, detail=f"No se encontró la sopa #{global_index}.")
    svg = (
        render_grid_only_svg(puzzle, show_solution=solution)
        if grid_only
        else render_full_puzzle_page_svg(puzzle, issue, show_solution=solution)
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/api/issues/{issue_id}/pdf")
def api_download_pdf(issue_id: str) -> FileResponse:
    _load_or_404(issue_id)
    pdf_path = store.output_dir(issue_id) / "preview" / f"{issue_id}-a5-preview.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="Aún no existe el PDF. Genera el paquete primero.")
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=f"{issue_id}-a5-preview.pdf",
    )
