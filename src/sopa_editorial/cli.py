"""Interfaz de línea de comandos (`sopa`) para operar la revista desde terminal."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .curation import (
    apply_imported_theme_json,
    build_large_model_prompt,
    build_small_model_prompt,
)
from .exporter import export_issue_formats
from .llm_runners import run_large_model_via_agy, run_small_model_via_api
from .models import DifficultyLevel, IssueStatus, ListApprovalStatus, create_empty_issue
from .prepress import check_image_prepress, inspect_pdf_prepress
from .solver import generate_issue_puzzles
from .spanish import slugify
from .storage import IssueStore
from .validator import validate_issue


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    print(f"Abriendo estudio editorial en http://{args.host}:{args.port}")
    uvicorn.run(
        "sopa_editorial.web:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    store = IssueStore()
    issues = store.list_issues()
    if not issues:
        print("Aún no hay números en issues/. Crea uno con: sopa new --number 1 --title \"...\"")
        return 0
    for it in issues:
        links = [
            k
            for k, v in it["links"].items()
            if isinstance(v, str) and v.strip()
        ]
        links_str = f" | links: {', '.join(links)}" if links else ""
        print(
            f"Nº {it['number']:02d} [{it['id']}] {it['title']} — estado: {it['status']} "
            f"| aprobadas: {it['approved_lists']}/{it['total_lists']}{links_str}"
        )
    return 0


def _cmd_new(args: argparse.Namespace) -> int:
    store = IssueStore()
    issue_id = args.id or f"num-{args.number:03d}-{slugify(args.title)[:24]}"
    themes = [t.strip() for t in args.themes.split(",")] if args.themes else None
    issue = create_empty_issue(
        issue_id=issue_id,
        number=args.number,
        title=args.title,
        subtitle=args.subtitle,
        themes_titles=themes,
    )
    path = store.save_issue(issue)
    print(f"Número creado: {issue.id} -> {path}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    store = IssueStore()
    issue = store.load_issue(args.issue_id)
    report = validate_issue(issue)
    print(
        f"[{issue.id}] Listas listas: {report['ready_lists']}/{report['total_lists']} | "
        f"Aprobadas: {report['approved_lists']}/{report['total_lists']} | "
        f"Errores: {report['errors_count']} | Avisos: {report['warnings_count']}"
    )
    for alert in report["alerts"][:30]:
        loc = f"T{alert['theme_index']}-L{alert['list_index']:02d}" if alert["theme_index"] else "GLOBAL"
        print(f"  [{alert['level'].upper()}] {loc}: {alert['message']}")
    return 0 if report["errors_count"] == 0 else 1


def _cmd_generate(args: argparse.Namespace) -> int:
    store = IssueStore()
    issue = store.load_issue(args.issue_id)
    if args.difficulty:
        issue.specs.difficulty = DifficultyLevel(args.difficulty)
        store.save_issue(issue)
    bundle = generate_issue_puzzles(issue, only_approved=args.only_approved)
    store.save_puzzles(bundle)
    fmt_map = {
        "both": ["MEDIA_CARTA", "A5"],
        "media-carta": ["MEDIA_CARTA"],
        "a5": ["A5"],
    }
    result = export_issue_formats(
        issue, bundle, store.output_dir(issue.id), formats=fmt_map[args.format]
    )
    print(f"Sopas generadas: {result['puzzles_exported']}")
    for slug, info in result["formats"].items():
        print(f"  [{info['format_label']}] Affinity CSV: {info['affinity_csv']}")
        print(f"  [{info['format_label']}] PDF CMYK:     {info['pdf_path']}")
    return 0


def _cmd_prompt_large(args: argparse.Namespace) -> int:
    store = IssueStore()
    issue = store.load_issue(args.issue_id)
    theme = next((t for t in issue.themes if t.index == args.theme), None)
    if not theme:
        print(f"No existe el tema {args.theme}", file=sys.stderr)
        return 1
    print(build_large_model_prompt(issue, theme))
    return 0


def _cmd_prompt_small(args: argparse.Namespace) -> int:
    store = IssueStore()
    issue = store.load_issue(args.issue_id)
    print(build_small_model_prompt(issue, theme_index=args.theme))
    return 0


def _cmd_import_theme(args: argparse.Namespace) -> int:
    store = IssueStore()
    issue = store.load_issue(args.issue_id)
    payload = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    updated = apply_imported_theme_json(issue, args.theme, payload)
    store.save_issue(issue)
    print(f"Importadas {updated} listas en Tema {args.theme:02d} de {issue.id}.")
    return 0


def _cmd_curate_agy(args: argparse.Namespace) -> int:
    store = IssueStore()
    issue = store.load_issue(args.issue_id)
    themes = (
        [t for t in issue.themes if t.index == args.theme]
        if args.theme
        else list(issue.themes)
    )
    if not themes:
        print(f"No existe el tema {args.theme}", file=sys.stderr)
        return 1
    for theme in themes:
        print(f"Curando Tema {theme.index:02d} ('{theme.title}') con agy CLI...")
        res = run_large_model_via_agy(
            issue, theme, model=args.model, effort=args.effort
        )
        store.save_issue(issue)
        print(f"  ✓ {res['updated_lists']} listas importadas en Tema {theme.index:02d}.")
    return 0


def _cmd_clean_api(args: argparse.Namespace) -> int:
    store = IssueStore()
    issue = store.load_issue(args.issue_id)
    res = run_small_model_via_api(issue, theme_index=args.theme)
    store.save_issue(issue)
    print(
        f"Limpieza Nivel 2 ({res['provider']} / {res['model']}) completada: "
        f"{res['updated_lists']} listas actualizadas."
    )
    return 0


def _cmd_check_image(args: argparse.Namespace) -> int:
    report = check_image_prepress(Path(args.image_path))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def _cmd_check_pdf(args: argparse.Namespace) -> int:
    report = inspect_pdf_prepress(Path(args.pdf_path))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def _cmd_reset_status(args: argparse.Namespace) -> int:
    store = IssueStore()
    issue = store.load_issue(args.issue_id)
    target = ListApprovalStatus(args.to)
    changed = 0
    for theme in issue.themes:
        if args.theme is not None and theme.index != args.theme:
            continue
        for wl in theme.lists:
            wl.status = target
            changed += 1
    if args.theme is None and target != ListApprovalStatus.APROBADA:
        if issue.status == IssueStatus.EN_FORMACION:
            issue.status = IssueStatus.VISTO_BUENO
    store.save_issue(issue)
    print(f"[{issue.id}] {changed} listas cambiadas a estado '{target.value}'.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="sopa",
        description="Herramienta editorial para la revista de sopas de letras A5",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Inicia la interfaz web editorial local")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8123)
    p_serve.add_argument("--reload", action="store_true")
    p_serve.set_defaults(func=_cmd_serve)

    p_list = sub.add_parser("list", help="Lista todos los números en el catálogo")
    p_list.set_defaults(func=_cmd_list)

    p_new = sub.add_parser("new", help="Crea un nuevo número con 8 temas y 80 listas")
    p_new.add_argument("--number", type=int, required=True)
    p_new.add_argument("--title", required=True)
    p_new.add_argument("--subtitle", default="Ochenta sopas de letras para ir con calma")
    p_new.add_argument("--id", default=None)
    p_new.add_argument("--themes", default=None, help="8 temas separados por coma")
    p_new.set_defaults(func=_cmd_new)

    p_val = sub.add_parser("validate", help="Valida listas y detecta duplicados")
    p_val.add_argument("issue_id")
    p_val.set_defaults(func=_cmd_validate)

    p_gen = sub.add_parser("generate", help="Genera sopas 15x15 y exporta paquete Affinity Publisher + PDF CMYK")
    p_gen.add_argument("issue_id")
    p_gen.add_argument("--only-approved", action="store_true")
    p_gen.add_argument(
        "--format",
        choices=["both", "media-carta", "a5"],
        default="both",
        help="Formato físico a exportar: both (Media Carta + A5), media-carta o a5",
    )
    p_gen.add_argument(
        "--difficulty",
        choices=["suave", "natural", "atenta", "laberinto", "progresiva"],
        default=None,
        help="Opcional: fija la dificultad de señuelos del número antes de generar",
    )
    p_gen.set_defaults(func=_cmd_generate)

    p_pl = sub.add_parser("prompt-large", help="Genera el prompt de Nivel 3 (modelo grande) para un tema")
    p_pl.add_argument("issue_id")
    p_pl.add_argument("--theme", type=int, required=True)
    p_pl.set_defaults(func=_cmd_prompt_large)

    p_ps = sub.add_parser("prompt-small", help="Genera el prompt de Nivel 2 (modelo pequeño) de limpieza")
    p_ps.add_argument("issue_id")
    p_ps.add_argument("--theme", type=int, default=None)
    p_ps.set_defaults(func=_cmd_prompt_small)

    p_imp = sub.add_parser("import-theme", help="Importa un archivo JSON de 10 listas en un tema")
    p_imp.add_argument("issue_id")
    p_imp.add_argument("--theme", type=int, required=True)
    p_imp.add_argument("json_file")
    p_imp.set_defaults(func=_cmd_import_theme)

    p_agy = sub.add_parser("curate-agy", help="Nivel 3: cura uno o los 8 temas usando agy CLI local")
    p_agy.add_argument("issue_id")
    p_agy.add_argument("--theme", type=int, default=None, help="Número de tema (1..8); omite para los 8")
    p_agy.add_argument("--model", default=None)
    p_agy.add_argument("--effort", default=None)
    p_agy.set_defaults(func=_cmd_curate_agy)

    p_clean = sub.add_parser("clean-api", help="Nivel 2: limpia alertas usando el modelo pequeño vía API")
    p_clean.add_argument("issue_id")
    p_clean.add_argument("--theme", type=int, default=None)
    p_clean.set_defaults(func=_cmd_clean_api)

    p_img = sub.add_parser("check-image", help="Audita una imagen raster (CMYK, >=250/300 DPI, sin ICC)")
    p_img.add_argument("image_path")
    p_img.set_defaults(func=_cmd_check_image)

    p_pdf = sub.add_parser("check-pdf", help="Audita un PDF (DeviceCMYK, sin RGB, sin ICC, TrimBox/BleedBox)")
    p_pdf.add_argument("pdf_path")
    p_pdf.set_defaults(func=_cmd_check_pdf)

    p_rst = sub.add_parser("reset-status", help="Cambia el estado de visto bueno de las listas de un número")
    p_rst.add_argument("issue_id")
    p_rst.add_argument("--to", choices=["pendiente", "borrador", "revision", "aprobada"], default="borrador")
    p_rst.add_argument("--theme", type=int, default=None, help="Solo un tema específico (1..8)")
    p_rst.set_defaults(func=_cmd_reset_status)

    args = parser.parse_args()
    raise SystemExit(args.func(args))


if __name__ == "__main__":
    main()
