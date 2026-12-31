"""Exportador completo para Affinity Publisher en A5 y Media Carta (DeviceCMYK sin ICC + SVGs + Data Merge)."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Optional

from .models import (
    GeneratedIssueBundle,
    Issue,
    issue_with_page_format,
    resolve_page_preset,
)
from .pdf_renderer import (
    build_a5_preview_pdf,
    export_anecdote_cmyk_pdfs,
    export_single_cover_cmyk_pdf,
    export_single_grid_cmyk_pdf,
)
from .prepress import inspect_pdf_prepress
from .settings import SettingsStore
from .svg_renderer import (
    render_anecdote_pages_svg,
    render_dotted_notes_page_svg,
    render_full_puzzle_page_svg,
    render_grid_only_svg,
    render_main_cover_svg,
    render_section_cover_svg,
    render_solutions_cover_svg,
)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _affinity_guide_markdown(issue: Issue, preset: dict) -> str:
    bleed = issue.specs.bleed_mm
    safety = issue.specs.safety_margin_mm
    w_mm = preset["width_mm"]
    h_mm = preset["height_mm"]
    grid_mm = preset["grid_mm"]
    sol_mm = preset["solution_mm"]
    slug = preset["slug"]
    return f"""# Guía de formación y preprensa para `{issue.id}` en Affinity Publisher ({preset["label"]})

Este paquete editorial cumple los lineamientos de imprenta para **Affinity Publisher** en formato **{preset["label"]}**:

## Checklist de preprensa aplicado

- **Formato físico:** `{w_mm:.1f} × {h_mm:.1f} mm` ({preset["label"]}).
- **Espacio de color CMYK puro (DeviceCMYK):** todos los activos en `pdf-cmyk/` y el PDF maestro están generados únicamente en CMYK (texto en negro puro `C0 M0 Y0 K100`, sin operadores RGB).
- **Sin perfiles ICC:** ningún PDF incrusta perfiles ICC (`/ICCBased` ni `/OutputIntents`). En Affinity Publisher, al exportar el arte final, desmarca *Incrustar perfiles ICC*.
- **Rebase (Bleed) y zona segura:** `{bleed:.1f} mm` de rebase exterior (con `/BleedBox` y `/TrimBox` exactos) y `{safety:.1f} mm` de margen interno mínimo de seguridad respecto al corte, más **guías de corte** en las 4 esquinas.
- **Sobreimpresión (Overprint):** desactivada explícitamente en vectores, fondos y blancos para evitar que desaparezcan en imprenta; controlada (`overprint_black_text={issue.specs.overprint_black_text}`) en texto negro puro 100% K.
- **Resolución de imágenes:** si agregas fotografías o ilustraciones raster en Affinity Publisher, conviértelas a **CMYK** a **300 DPI** (mínimo 250 DPI) y sin perfil ICC. Puedes auditarlas con `uv run sopa check-image <archivo>`.

## Carpetas exportadas

- `pdf-cmyk/` **(Recomendado para impresión en Affinity Publisher):**
  - `pdf-cmyk/covers/` — Portada principal, 8 portadas de sección y portada de respuestas ({preset["label"]} + rebase `{bleed:.1f} mm` + guías de corte).
  - `pdf-cmyk/grids/` — 80 rejillas `15×15` (`{grid_mm:.0f} × {grid_mm:.0f} mm`) en negro puro `100% K` para Marcos de Imagen + Data Merge.
  - `pdf-cmyk/solutions/` — 80 soluciones (`{sol_mm:.0f} × {sol_mm:.0f} mm`) en DeviceCMYK.
  - `pdf-cmyk/notes/dotted-page.pdf` — Hoja punteada (retícula 5 mm) con rebase y guías de corte.
- `svg/` — Equivalentes vectoriales SVG.
- `affinity/` — CSVs en UTF-8 (con BOM) y JSON para **Fusión de Datos (Data Merge)**. Usa preferentemente `grid_pdf_cmyk_path` y `solution_pdf_cmyk_path`.
- `preview/{issue.id}-{slug}-preview.pdf` — Maqueta completa en **DeviceCMYK sin ICC**, con rebase `{bleed:.1f} mm` y guías de corte.

## Flujo rápido en Affinity Publisher

1. Crea un documento de **`{w_mm:.1f} × {h_mm:.1f} mm`** en **CMYK/8**, **300 DPI**, rebase de **{bleed:.1f} mm** por lado y margen interior seguro de al menos **{safety:.1f} mm**.
2. En tu **Página Maestra** de sopas:
   - Coloca un **Marco de Imagen** de `{grid_mm:.0f} × {grid_mm:.0f} mm` vinculado a `grid_pdf_cmyk_path` (modo *Passthrough*).
   - Vincula los marcos de texto a `theme_title`, `puzzle_number`, `puzzle_title`, `puzzle_subtitle`, `col1_words`, `col2_words`, `col3_words`.
3. Abre **Documento → Administrador de Fusión de Datos** y carga `affinity/puzzles-data-merge.csv`.
4. Para el solucionario (4 por página), carga `affinity/solutions-4up-data-merge.csv` usando `s1_pdf_cmyk_path` … `s4_pdf_cmyk_path` en cuadros de `{sol_mm:.0f} × {sol_mm:.0f} mm`.
5. Al exportar el PDF final en Affinity Publisher: **CMYK**, **300 DPI**, **Incluir sangrado**, **Incluir marcas de corte**, **desmarcar Incrustar perfiles ICC** y verificar overprint en preflight.
"""


def export_issue_package(
    issue: Issue,
    bundle: GeneratedIssueBundle,
    output_dir: Path,
    page_format: Optional[str] = None,
) -> dict:
    """Exporta un formato físico completo (A5 o Media Carta) en `output_dir`."""
    fmt_key = page_format or issue.specs.page_size or "A5"
    preset = resolve_page_preset(fmt_key)
    sized_issue = issue_with_page_format(issue, preset["code"])
    slug = preset["slug"]
    grid_mm = float(preset["grid_mm"])
    sol_mm = float(preset["solution_mm"])

    svg_covers = output_dir / "svg" / "covers"
    svg_grids = output_dir / "svg" / "grids"
    svg_pages = output_dir / "svg" / "pages"
    svg_solutions = output_dir / "svg" / "solutions"
    svg_notes = output_dir / "svg" / "notes"

    pdf_covers = output_dir / "pdf-cmyk" / "covers"
    pdf_grids = output_dir / "pdf-cmyk" / "grids"
    pdf_solutions = output_dir / "pdf-cmyk" / "solutions"
    pdf_notes = output_dir / "pdf-cmyk" / "notes"
    pdf_anecdote = output_dir / "pdf-cmyk" / "anecdote"
    svg_anecdote = output_dir / "svg" / "anecdote"

    affinity_dir = output_dir / "affinity"
    preview_dir = output_dir / "preview"

    for d in (
        svg_covers,
        svg_grids,
        svg_pages,
        svg_solutions,
        svg_notes,
        svg_anecdote,
        pdf_covers,
        pdf_grids,
        pdf_solutions,
        pdf_notes,
        pdf_anecdote,
        affinity_dir,
        preview_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Portadas y hoja punteada
    (svg_covers / "cover-main.svg").write_text(
        render_main_cover_svg(sized_issue), encoding="utf-8"
    )
    (svg_covers / "cover-solutions.svg").write_text(
        render_solutions_cover_svg(sized_issue), encoding="utf-8"
    )
    (svg_notes / "dotted-page.svg").write_text(
        render_dotted_notes_page_svg(
            page_w=sized_issue.specs.page_width_mm,
            page_h=sized_issue.specs.page_height_mm,
        ),
        encoding="utf-8",
    )

    export_single_cover_cmyk_pdf(sized_issue, pdf_covers / "cover-main.pdf", kind="main")
    export_single_cover_cmyk_pdf(sized_issue, pdf_covers / "cover-solutions.pdf", kind="solutions")
    export_single_cover_cmyk_pdf(sized_issue, pdf_notes / "dotted-page.pdf", kind="dotted")

    section_rows: list[dict] = []
    for theme in sized_issue.themes:
        sec_svg = svg_covers / f"section-{theme.index:02d}.svg"
        sec_pdf = pdf_covers / f"section-{theme.index:02d}.pdf"
        sec_svg.write_text(render_section_cover_svg(theme, sized_issue), encoding="utf-8")
        export_single_cover_cmyk_pdf(sized_issue, sec_pdf, kind="section", theme=theme)
        start_n = (theme.index - 1) * sized_issue.specs.puzzles_per_theme + 1
        end_n = theme.index * sized_issue.specs.puzzles_per_theme
        section_rows.append(
            {
                "theme_index": theme.index,
                "theme_number": f"{theme.index:02d}",
                "theme_title": theme.title,
                "epigraph": theme.epigraph,
                "epigraph_author": theme.epigraph_author,
                "sensory_brief": theme.sensory_brief,
                "puzzle_range": f"{start_n:02d} — {end_n:02d}",
                "section_cover_pdf_cmyk_path": str(sec_pdf.resolve()),
                "section_cover_pdf_cmyk_rel": f"../pdf-cmyk/covers/section-{theme.index:02d}.pdf",
                "section_cover_svg_path": str(sec_svg.resolve()),
                "section_cover_svg_rel": f"../svg/covers/section-{theme.index:02d}.svg",
            }
        )

    # 2. Sopas individuales
    puzzles_sorted = sorted(bundle.puzzles, key=lambda p: p.global_index)
    puzzle_rows: list[dict] = []
    for puzzle in puzzles_sorted:
        idx_str = f"{puzzle.global_index:02d}"
        grid_svg = svg_grids / f"grid-{idx_str}.svg"
        page_svg = svg_pages / f"page-{idx_str}.svg"
        sol_svg = svg_solutions / f"solution-{idx_str}.svg"

        grid_pdf = pdf_grids / f"grid-{idx_str}.pdf"
        sol_pdf = pdf_solutions / f"solution-{idx_str}.pdf"

        grid_svg.write_text(
            render_grid_only_svg(puzzle, size_mm=grid_mm, show_solution=False),
            encoding="utf-8",
        )
        page_svg.write_text(
            render_full_puzzle_page_svg(puzzle, sized_issue, show_solution=False),
            encoding="utf-8",
        )
        sol_svg.write_text(
            render_grid_only_svg(puzzle, size_mm=sol_mm, show_solution=True),
            encoding="utf-8",
        )

        export_single_grid_cmyk_pdf(
            puzzle,
            grid_pdf,
            size_mm=grid_mm,
            show_solution=False,
            overprint_black=sized_issue.specs.overprint_black_text,
        )
        export_single_grid_cmyk_pdf(
            puzzle,
            sol_pdf,
            size_mm=sol_mm,
            show_solution=True,
            overprint_black=sized_issue.specs.overprint_black_text,
        )

        words = [p.display_word for p in puzzle.placements]
        per_col = math.ceil(len(words) / 3) if words else 5
        col1 = "\n".join(words[0:per_col])
        col2 = "\n".join(words[per_col : per_col * 2])
        col3 = "\n".join(words[per_col * 2 :])

        row = {
            "global_index": puzzle.global_index,
            "puzzle_number": idx_str,
            "theme_index": puzzle.theme_index,
            "theme_number": f"{puzzle.theme_index:02d}",
            "theme_title": puzzle.theme_title,
            "puzzle_title": puzzle.puzzle_title,
            "puzzle_subtitle": puzzle.puzzle_subtitle,
            "grid_pdf_cmyk_path": str(grid_pdf.resolve()),
            "grid_pdf_cmyk_rel": f"../pdf-cmyk/grids/grid-{idx_str}.pdf",
            "solution_pdf_cmyk_path": str(sol_pdf.resolve()),
            "solution_pdf_cmyk_rel": f"../pdf-cmyk/solutions/solution-{idx_str}.pdf",
            "grid_svg_path": str(grid_svg.resolve()),
            "grid_svg_rel": f"../svg/grids/grid-{idx_str}.svg",
            "full_page_svg_path": str(page_svg.resolve()),
            "full_page_svg_rel": f"../svg/pages/page-{idx_str}.svg",
            "solution_svg_path": str(sol_svg.resolve()),
            "solution_svg_rel": f"../svg/solutions/solution-{idx_str}.svg",
            "col1_words": col1,
            "col2_words": col2,
            "col3_words": col3,
            "words_inline": " · ".join(words),
            "seed": puzzle.seed,
            "difficulty": puzzle.difficulty,
            "intersections": puzzle.intersections,
            "decoys_prefix3": puzzle.decoy_stats.prefix3,
            "decoys_prefix4": puzzle.decoy_stats.prefix4,
            "decoys_near": puzzle.decoy_stats.near_matches,
        }
        for i in range(15):
            row[f"word_{i + 1:02d}"] = words[i] if i < len(words) else ""
        puzzle_rows.append(row)

    # 3. Soluciones 4-por-página
    solutions_4up_rows: list[dict] = []
    for page_idx, start in enumerate(range(0, len(puzzles_sorted), 4), start=1):
        chunk = puzzles_sorted[start : start + 4]
        row = {"page_index": page_idx}
        for slot in range(4):
            prefix = f"s{slot + 1}"
            if slot < len(chunk):
                p = chunk[slot]
                sol_svg = svg_solutions / f"solution-{p.global_index:02d}.svg"
                sol_pdf = pdf_solutions / f"solution-{p.global_index:02d}.pdf"
                row[f"{prefix}_number"] = f"{p.global_index:02d}"
                row[f"{prefix}_title"] = p.puzzle_title
                row[f"{prefix}_pdf_cmyk_path"] = str(sol_pdf.resolve())
                row[f"{prefix}_pdf_cmyk_rel"] = f"../pdf-cmyk/solutions/solution-{p.global_index:02d}.pdf"
                row[f"{prefix}_svg_path"] = str(sol_svg.resolve())
                row[f"{prefix}_svg_rel"] = f"../svg/solutions/solution-{p.global_index:02d}.svg"
            else:
                row[f"{prefix}_number"] = ""
                row[f"{prefix}_title"] = ""
                row[f"{prefix}_pdf_cmyk_path"] = ""
                row[f"{prefix}_pdf_cmyk_rel"] = ""
                row[f"{prefix}_svg_path"] = ""
                row[f"{prefix}_svg_rel"] = ""
        solutions_4up_rows.append(row)

    if puzzle_rows:
        _write_csv(
            affinity_dir / "puzzles-data-merge.csv",
            list(puzzle_rows[0].keys()),
            puzzle_rows,
        )
    if section_rows:
        _write_csv(
            affinity_dir / "sections-data-merge.csv",
            list(section_rows[0].keys()),
            section_rows,
        )
    if solutions_4up_rows:
        _write_csv(
            affinity_dir / "solutions-4up-data-merge.csv",
            list(solutions_4up_rows[0].keys()),
            solutions_4up_rows,
        )

    (affinity_dir / "issue-data-merge.json").write_text(
        json.dumps(
            {
                "issue": {
                    "id": sized_issue.id,
                    "number": sized_issue.number,
                    "title": sized_issue.title,
                    "subtitle": sized_issue.subtitle,
                    "edition_date": sized_issue.edition_date,
                    "format": preset,
                    "prepress": {
                        "color_mode": sized_issue.specs.color_mode,
                        "bleed_mm": sized_issue.specs.bleed_mm,
                        "safety_margin_mm": sized_issue.specs.safety_margin_mm,
                        "include_crop_marks": sized_issue.specs.include_crop_marks,
                        "target_dpi": sized_issue.specs.target_dpi,
                        "embed_icc_profile": sized_issue.specs.embed_icc_profile,
                        "overprint_black_text": sized_issue.specs.overprint_black_text,
                    },
                },
                "sections": section_rows,
                "puzzles": puzzle_rows,
                "solutions_4up": solutions_4up_rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    (output_dir / "COMO-IMPORTAR-EN-AFFINITY-PUBLISHER.md").write_text(
        _affinity_guide_markdown(sized_issue, preset), encoding="utf-8"
    )

    # 4. Anécdota (entre sopas y respuestas: 1 a 3 páginas + texto plano para Affinity)
    cta_line = SettingsStore().load().formatted_anecdote_cta()
    anecdote_svgs = render_anecdote_pages_svg(sized_issue, cta_line=cta_line)
    for idx_a, a_svg in enumerate(anecdote_svgs, start=1):
        (svg_anecdote / f"anecdote-page-{idx_a:02d}.svg").write_text(a_svg, encoding="utf-8")
    if anecdote_svgs:
        export_anecdote_cmyk_pdfs(sized_issue, pdf_anecdote, cta_line=cta_line)
        (affinity_dir / "anecdote.txt").write_text(
            f"{sized_issue.anecdote.title.strip() or 'Anécdota'}\n\n"
            f"{sized_issue.anecdote.body.strip()}\n\n"
            f"{cta_line}\n",
            encoding="utf-8",
        )

    # 5. PDF maestro DeviceCMYK sin ICC con rebase y guías de corte
    pdf_path = preview_dir / f"{sized_issue.id}-{slug}-preview.pdf"
    build_a5_preview_pdf(sized_issue, bundle, pdf_path, cta_line=cta_line)
    prepress_check = inspect_pdf_prepress(pdf_path)

    return {
        "format": preset["code"],
        "format_slug": slug,
        "format_label": preset["label"],
        "output_dir": str(output_dir.resolve()),
        "pdf_path": str(pdf_path.resolve()),
        "puzzles_exported": len(puzzles_sorted),
        "sections_exported": len(section_rows),
        "anecdote_pages": len(anecdote_svgs),
        "dotted_pages": sized_issue.specs.dotted_pages_count,
        "affinity_csv": str((affinity_dir / "puzzles-data-merge.csv").resolve()),
        "prepress": prepress_check,
    }


def export_issue_formats(
    issue: Issue,
    bundle: GeneratedIssueBundle,
    base_output_dir: Path,
    formats: Optional[list[str]] = None,
) -> dict:
    """Exporta uno o ambos tamaños físicos (`A5` y `MEDIA_CARTA`) en subcarpetas limpias."""
    requested = formats or ["MEDIA_CARTA", "A5"]
    exports: dict[str, dict] = {}
    for fmt in requested:
        preset = resolve_page_preset(fmt)
        sub_dir = base_output_dir / preset["slug"]
        exports[preset["slug"]] = export_issue_package(
            issue, bundle, sub_dir, page_format=preset["code"]
        )

    first = next(iter(exports.values()))
    return {
        "output_dir": str(base_output_dir.resolve()),
        "puzzles_exported": first["puzzles_exported"],
        "sections_exported": first["sections_exported"],
        "dotted_pages": first["dotted_pages"],
        "formats": exports,
    }
