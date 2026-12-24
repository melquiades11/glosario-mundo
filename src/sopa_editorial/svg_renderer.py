"""Generador de SVGs vectoriales A5 limpios y compatibles con Affinity Publisher.

Estética inspirada en elementary OS:
- Retícula precisa en milímetros (A5: 148 x 210 mm).
- Amplio espacio en blanco y jerarquía tipográfica silenciosa.
- Paleta casi monocroma pensada para impresión analógica sobre papel crema/ahuesado.
"""

from __future__ import annotations

import math
from xml.sax.saxutils import escape

from .models import GeneratedPuzzle, Issue, Theme

A5_W = 148.0
A5_H = 210.0

INK_PRIMARY = "#1D1D1F"
INK_SECONDARY = "#5C5C62"
INK_MUTED = "#8A8A91"
HAIRLINE = "#D8D8DC"
DOT_COLOR = "#BDBDC2"
SOLUTION_STROKE = "#6E737B"
SOLUTION_FILL = "#E5E7EB"

FONT_SANS = "Noto Sans, Inter, Liberation Sans, sans-serif"
FONT_SERIF = "Noto Serif, Liberation Serif, Georgia, serif"


def _wrap_text(text: str, max_chars: int) -> list[str]:
    words = text.strip().split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for w in words[1:]:
        if len(current) + 1 + len(w) <= max_chars:
            current += " " + w
        else:
            lines.append(current)
            current = w
    lines.append(current)
    return lines


def _render_grid_elements(
    puzzle: GeneratedPuzzle,
    origin_x: float,
    origin_y: float,
    grid_mm: float,
    show_solution: bool = False,
    font_size_mm: float = 4.3,
    show_border: bool = True,
) -> list[str]:
    size = puzzle.grid_size
    cell = grid_mm / size
    els: list[str] = []

    if show_border:
        els.append(
            f'<rect x="{origin_x:.2f}" y="{origin_y:.2f}" width="{grid_mm:.2f}" '
            f'height="{grid_mm:.2f}" rx="1.6" ry="1.6" fill="none" '
            f'stroke="{HAIRLINE}" stroke-width="0.35" />'
        )

    # Cápsulas de solución debajo de las letras para máxima legibilidad
    if show_solution:
        capsule_r = cell * 0.36
        els.append('<g id="solution-highlights">')
        for p in puzzle.placements:
            x1 = origin_x + (p.col + 0.5) * cell
            y1 = origin_y + (p.row + 0.5) * cell
            x2 = origin_x + (p.end_col + 0.5) * cell
            y2 = origin_y + (p.end_row + 0.5) * cell
            els.append(
                f'  <line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                f'stroke="{SOLUTION_FILL}" stroke-width="{capsule_r * 2:.2f}" '
                f'stroke-linecap="round" opacity="0.88" />'
            )
            els.append(
                f'  <line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                f'stroke="{SOLUTION_STROKE}" stroke-width="0.28" '
                f'stroke-linecap="round" opacity="0.45" />'
            )
        els.append("</g>")

    # Letras de la rejilla
    placed_coords: set[tuple[int, int]] = set()
    if show_solution:
        for p in puzzle.placements:
            for i in range(len(p.grid_word)):
                placed_coords.add((p.row + p.dr * i, p.col + p.dc * i))

    els.append('<g id="grid-letters">')
    for r in range(size):
        cy = origin_y + (r + 0.5) * cell + font_size_mm * 0.34
        for c in range(size):
            cx = origin_x + (c + 0.5) * cell
            ch = escape(puzzle.grid[r][c])
            if show_solution:
                fill = INK_PRIMARY if (r, c) in placed_coords else "#B0B0B6"
                weight = "600" if (r, c) in placed_coords else "400"
            else:
                fill = INK_PRIMARY
                weight = "500"
            els.append(
                f'  <text x="{cx:.2f}" y="{cy:.2f}" text-anchor="middle" '
                f'font-family="{FONT_SANS}" font-size="{font_size_mm:.2f}" '
                f'font-weight="{weight}" fill="{fill}">{ch}</text>'
            )
    els.append("</g>")
    return els


def render_grid_only_svg(
    puzzle: GeneratedPuzzle,
    size_mm: float = 112.0,
    show_solution: bool = False,
) -> str:
    """SVG cuadrado solo con la rejilla, ideal para Marcos de Imagen + Data Merge en Affinity Publisher."""
    pad = 1.5
    inner = size_mm - pad * 2
    font_size = inner / puzzle.grid_size * 0.58
    body = _render_grid_elements(
        puzzle,
        origin_x=pad,
        origin_y=pad,
        grid_mm=inner,
        show_solution=show_solution,
        font_size_mm=font_size,
        show_border=True,
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{size_mm:.1f}mm" height="{size_mm:.1f}mm" '
        f'viewBox="0 0 {size_mm:.1f} {size_mm:.1f}">\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


def render_full_puzzle_page_svg(
    puzzle: GeneratedPuzzle,
    issue: Issue,
    show_solution: bool = False,
) -> str:
    """Página A5 completa (148 x 210 mm) lista para vista previa o colocación directa."""
    margin_x = 18.0
    grid_mm = A5_W - margin_x * 2  # 112 mm
    grid_y = 40.0

    els: list[str] = [
        f'<rect x="0" y="0" width="{A5_W}" height="{A5_H}" fill="#FFFFFF" />',
        # Encabezado minimalista
        f'<text x="{margin_x:.1f}" y="17.5" font-family="{FONT_SANS}" font-size="2.7" '
        f'letter-spacing="0.4" fill="{INK_MUTED}">'
        f'{escape(f"SECCIÓN {puzzle.theme_index:02d}  ·  {puzzle.theme_title.upper()}")}</text>',
        f'<text x="{A5_W - margin_x:.1f}" y="17.5" text-anchor="end" font-family="{FONT_SANS}" '
        f'font-size="2.7" letter-spacing="0.3" fill="{INK_MUTED}">'
        f'Nº {puzzle.global_index:02d}</text>',
        f'<line x1="{margin_x:.1f}" y1="20.5" x2="{A5_W - margin_x:.1f}" y2="20.5" '
        f'stroke="{HAIRLINE}" stroke-width="0.3" />',
        # Título editorial
        f'<text x="{margin_x:.1f}" y="30.5" font-family="{FONT_SERIF}" font-size="6.0" '
        f'font-weight="600" fill="{INK_PRIMARY}">{escape(puzzle.puzzle_title)}</text>',
    ]
    if puzzle.puzzle_subtitle:
        els.append(
            f'<text x="{margin_x:.1f}" y="35.8" font-family="{FONT_SANS}" font-size="2.9" '
            f'fill="{INK_SECONDARY}">{escape(puzzle.puzzle_subtitle)}</text>'
        )

    # Rejilla 15x15
    els.extend(
        _render_grid_elements(
            puzzle,
            origin_x=margin_x,
            origin_y=grid_y,
            grid_mm=grid_mm,
            show_solution=show_solution,
            font_size_mm=4.25,
            show_border=True,
        )
    )

    # Banco de 15 palabras (3 columnas x 5 filas)
    bank_y = grid_y + grid_mm + 8.5
    els.append(
        f'<line x1="{margin_x:.1f}" y1="{bank_y - 4.0:.1f}" '
        f'x2="{A5_W - margin_x:.1f}" y2="{bank_y - 4.0:.1f}" '
        f'stroke="{HAIRLINE}" stroke-width="0.25" />'
    )
    cols = 3
    rows_per_col = math.ceil(len(puzzle.placements) / cols)
    col_w = grid_mm / cols
    row_h = 6.2

    els.append('<g id="word-bank">')
    for idx, placement in enumerate(puzzle.placements):
        col_i = idx // rows_per_col
        row_i = idx % rows_per_col
        wx = margin_x + col_i * col_w + 1.5
        wy = bank_y + row_i * row_h + 2.5
        # Pequeña casilla analógica para tachar con lápiz
        els.append(
            f'  <circle cx="{wx:.2f}" cy="{wy - 1.1:.2f}" r="0.85" '
            f'fill="none" stroke="{INK_MUTED}" stroke-width="0.22" />'
        )
        els.append(
            f'  <text x="{wx + 3.0:.2f}" y="{wy:.2f}" font-family="{FONT_SANS}" '
            f'font-size="3.15" fill="{INK_PRIMARY}">{escape(placement.display_word)}</text>'
        )
    els.append("</g>")

    # Pie discreto
    els.append(
        f'<text x="{A5_W / 2:.1f}" y="{A5_H - 9.5:.1f}" text-anchor="middle" '
        f'font-family="{FONT_SANS}" font-size="2.4" fill="{INK_MUTED}">'
        f'{escape(issue.title)}  ·  {puzzle.global_index:02d}</text>'
    )

    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{A5_W:.1f}mm" height="{A5_H:.1f}mm" '
        f'viewBox="0 0 {A5_W:.1f} {A5_H:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )


def render_main_cover_svg(issue: Issue) -> str:
    """Portada principal A5 minimalista, estilo elementary OS + revista literaria."""
    accent = issue.specs.accent_color or INK_PRIMARY
    title_lines = _wrap_text(issue.title, 18)
    subtitle_lines = _wrap_text(issue.subtitle, 36)

    els: list[str] = [
        f'<rect x="0" y="0" width="{A5_W}" height="{A5_H}" fill="#FFFFFF" />',
        # Marco fino interior
        f'<rect x="12" y="12" width="{A5_W - 24}" height="{A5_H - 24}" '
        f'rx="2.0" ry="2.0" fill="none" stroke="{HAIRLINE}" stroke-width="0.35" />',
        # Cabecera de edición
        f'<text x="22" y="27" font-family="{FONT_SANS}" font-size="3.1" '
        f'letter-spacing="0.7" fill="{INK_MUTED}">NÚMERO {issue.number:02d}</text>',
        f'<text x="{A5_W - 22}" y="27" text-anchor="end" font-family="{FONT_SANS}" '
        f'font-size="3.1" letter-spacing="0.5" fill="{INK_MUTED}">'
        f'{escape(issue.edition_date or "EDICIÓN ANALÓGICA")}</text>',
        f'<line x1="22" y1="32" x2="{A5_W - 22}" y2="32" stroke="{HAIRLINE}" stroke-width="0.3" />',
    ]

    # Motivo tipográfico mínimo: matriz 5x5 discreta evocando una sopa de letras serena
    motif_letters = [
        list("GLOSA"),
        list("RICAF"),
        list("EALMA"),
        list("PAUSA"),
        list("MUNDO"),
    ]
    mx0, my0, mstep = 22.0, 48.0, 7.2
    els.append('<g id="cover-motif">')
    for r in range(5):
        for c in range(5):
            cx = mx0 + c * mstep + 2.5
            cy = my0 + r * mstep + 2.5
            highlight = (r == 4)  # "MUNDO" resaltado sutilmente
            if highlight and c == 0:
                els.append(
                    f'  <line x1="{cx:.1f}" y1="{cy - 1.1:.1f}" '
                    f'x2="{mx0 + 4 * mstep + 2.5:.1f}" y2="{cy - 1.1:.1f}" '
                    f'stroke="{SOLUTION_FILL}" stroke-width="5.2" stroke-linecap="round" />'
                )
            fill = INK_PRIMARY if highlight else "#B5B5BC"
            weight = "600" if highlight else "400"
            els.append(
                f'  <text x="{cx:.1f}" y="{cy:.1f}" text-anchor="middle" '
                f'font-family="{FONT_SANS}" font-size="3.4" font-weight="{weight}" '
                f'fill="{fill}">{motif_letters[r][c]}</text>'
            )
    els.append("</g>")

    # Título principal en serif
    ty = 108.0
    for line in title_lines:
        els.append(
            f'<text x="22" y="{ty:.1f}" font-family="{FONT_SERIF}" font-size="11.0" '
            f'font-weight="600" fill="{INK_PRIMARY}">{escape(line)}</text>'
        )
        ty += 13.5

    els.append(
        f'<line x1="22" y1="{ty - 5.0:.1f}" x2="46" y2="{ty - 5.0:.1f}" '
        f'stroke="{accent}" stroke-width="0.7" />'
    )

    sy = ty + 4.0
    for line in subtitle_lines:
        els.append(
            f'<text x="22" y="{sy:.1f}" font-family="{FONT_SANS}" font-size="3.9" '
            f'fill="{INK_SECONDARY}">{escape(line)}</text>'
        )
        sy += 5.8

    # Colofón inferior
    els.append(
        f'<line x1="22" y1="{A5_H - 34}" x2="{A5_W - 22}" y2="{A5_H - 34}" '
        f'stroke="{HAIRLINE}" stroke-width="0.3" />'
    )
    els.append(
        f'<text x="22" y="{A5_H - 25}" font-family="{FONT_SANS}" font-size="3.0" '
        f'fill="{INK_SECONDARY}">{escape(issue.tagline)}</text>'
    )
    els.append(
        f'<text x="22" y="{A5_H - 19}" font-family="{FONT_SANS}" font-size="2.6" '
        f'letter-spacing="0.4" fill="{INK_MUTED}">'
        f'{issue.specs.themes_count} TEMAS  ·  {issue.specs.themes_count * issue.specs.puzzles_per_theme} SOPAS DE LETRAS  ·  NOTAS PUNTEADAS</text>'
    )

    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{A5_W:.1f}mm" height="{A5_H:.1f}mm" '
        f'viewBox="0 0 {A5_W:.1f} {A5_H:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )


def render_section_cover_svg(theme: Theme, issue: Issue) -> str:
    """Portada A5 de sección (para cada uno de los 8 temas)."""
    start_num = (theme.index - 1) * issue.specs.puzzles_per_theme + 1
    end_num = theme.index * issue.specs.puzzles_per_theme
    accent = theme.accent_color or issue.specs.accent_color or INK_PRIMARY

    title_lines = _wrap_text(theme.title, 20)
    epigraph_text = theme.epigraph or theme.sensory_brief
    epigraph_lines = _wrap_text(epigraph_text, 40)

    els: list[str] = [
        f'<rect x="0" y="0" width="{A5_W}" height="{A5_H}" fill="#FFFFFF" />',
        f'<text x="22" y="34" font-family="{FONT_SANS}" font-size="2.9" '
        f'letter-spacing="0.6" fill="{INK_MUTED}">SECCIÓN</text>',
        f'<text x="22" y="54" font-family="{FONT_SANS}" font-size="18.0" '
        f'font-weight="300" fill="{HAIRLINE}">{theme.index:02d}</text>',
        f'<line x1="22" y1="62" x2="48" y2="62" stroke="{accent}" stroke-width="0.6" />',
    ]

    ty = 80.0
    for line in title_lines:
        els.append(
            f'<text x="22" y="{ty:.1f}" font-family="{FONT_SERIF}" font-size="9.5" '
            f'font-weight="600" fill="{INK_PRIMARY}">{escape(line)}</text>'
        )
        ty += 11.8

    ey = ty + 8.0
    for line in epigraph_lines[:6]:
        els.append(
            f'<text x="22" y="{ey:.1f}" font-family="{FONT_SERIF}" font-style="italic" '
            f'font-size="3.8" fill="{INK_SECONDARY}">{escape(line)}</text>'
        )
        ey += 6.0

    els.append(
        f'<line x1="22" y1="{A5_H - 28}" x2="{A5_W - 22}" y2="{A5_H - 28}" '
        f'stroke="{HAIRLINE}" stroke-width="0.3" />'
    )
    els.append(
        f'<text x="22" y="{A5_H - 20}" font-family="{FONT_SANS}" font-size="2.8" '
        f'letter-spacing="0.4" fill="{INK_MUTED}">'
        f'SOPAS {start_num:02d} — {end_num:02d}</text>'
    )
    els.append(
        f'<text x="{A5_W - 22}" y="{A5_H - 20}" text-anchor="end" '
        f'font-family="{FONT_SANS}" font-size="2.8" fill="{INK_MUTED}">'
        f'{escape(issue.title)}</text>'
    )

    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{A5_W:.1f}mm" height="{A5_H:.1f}mm" '
        f'viewBox="0 0 {A5_W:.1f} {A5_H:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )


def render_solutions_cover_svg(issue: Issue) -> str:
    """Portada A5 de la sección de respuestas."""
    els: list[str] = [
        f'<rect x="0" y="0" width="{A5_W}" height="{A5_H}" fill="#FFFFFF" />',
        f'<text x="22" y="34" font-family="{FONT_SANS}" font-size="2.9" '
        f'letter-spacing="0.7" fill="{INK_MUTED}">APÉNDICE</text>',
        f'<line x1="22" y1="62" x2="48" y2="62" stroke="{INK_PRIMARY}" stroke-width="0.6" />',
        f'<text x="22" y="80" font-family="{FONT_SERIF}" font-size="10.0" '
        f'font-weight="600" fill="{INK_PRIMARY}">Respuestas</text>',
        f'<text x="22" y="92" font-family="{FONT_SANS}" font-size="3.7" '
        f'fill="{INK_SECONDARY}">Solucionario completo de las '
        f'{issue.specs.themes_count * issue.specs.puzzles_per_theme} sopas de letras.</text>',
        f'<line x1="22" y1="{A5_H - 28}" x2="{A5_W - 22}" y2="{A5_H - 28}" '
        f'stroke="{HAIRLINE}" stroke-width="0.3" />',
        f'<text x="22" y="{A5_H - 20}" font-family="{FONT_SANS}" font-size="2.8" '
        f'letter-spacing="0.4" fill="{INK_MUTED}">{escape(issue.title.upper())}</text>',
    ]
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{A5_W:.1f}mm" height="{A5_H:.1f}mm" '
        f'viewBox="0 0 {A5_W:.1f} {A5_H:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )


def render_dotted_notes_page_svg(
    spacing_mm: float = 5.0,
    margin_x: float = 16.0,
    margin_top: float = 24.0,
    margin_bottom: float = 18.0,
    header_label: str = "Notas",
) -> str:
    """Hoja A5 punteada (dot grid 5 mm) minimalista para anotaciones al final de la revista."""
    els: list[str] = [
        f'<rect x="0" y="0" width="{A5_W}" height="{A5_H}" fill="#FFFFFF" />',
        f'<text x="{margin_x:.1f}" y="15.0" font-family="{FONT_SANS}" font-size="2.8" '
        f'letter-spacing="0.5" fill="{INK_MUTED}">{escape(header_label.upper())}</text>',
        f'<line x1="{margin_x:.1f}" y1="18.0" x2="{A5_W - margin_x:.1f}" y2="18.0" '
        f'stroke="{HAIRLINE}" stroke-width="0.25" />',
    ]

    cols = int((A5_W - 2 * margin_x) // spacing_mm) + 1
    rows = int((A5_H - margin_top - margin_bottom) // spacing_mm) + 1
    start_x = (A5_W - (cols - 1) * spacing_mm) / 2.0

    els.append('<g id="dot-grid">')
    for r in range(rows):
        y = margin_top + r * spacing_mm
        for c in range(cols):
            x = start_x + c * spacing_mm
            els.append(f'  <circle cx="{x:.2f}" cy="{y:.2f}" r="0.38" fill="{DOT_COLOR}" />')
    els.append("</g>")

    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{A5_W:.1f}mm" height="{A5_H:.1f}mm" '
        f'viewBox="0 0 {A5_W:.1f} {A5_H:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )
