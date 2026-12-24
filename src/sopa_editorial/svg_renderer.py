"""Generador de SVGs vectoriales (A5 y Media Carta) compatibles con Affinity Publisher.

Estética inspirada en elementary OS:
- Retícula precisa en milímetros (A5: 148 × 210 mm | Media Carta: 139.7 × 215.9 mm).
- Amplio espacio en blanco y jerarquía tipográfica silenciosa.
- Paleta casi monocroma pensada para impresión analógica sobre papel crema/ahuesado.
"""

from __future__ import annotations

import math
from xml.sax.saxutils import escape

from .models import GeneratedPuzzle, Issue, Theme

INK_PRIMARY = "#1D1D1F"
INK_SECONDARY = "#5C5C62"
INK_MUTED = "#8A8A91"
HAIRLINE = "#D8D8DC"
DOT_COLOR = "#BDBDC2"
SOLUTION_STROKE = "#6E737B"
SOLUTION_FILL = "#E5E7EB"

FONT_SANS = "Noto Sans, Inter, Liberation Sans, sans-serif"
FONT_SERIF = "Noto Serif, Liberation Serif, Georgia, serif"

COVER_MOTIF = [
    list("GLOSA"),
    list("ELRIO"),
    list("EALMA"),
    list("PAUSA"),
    list("MUNDO"),
]


def _page_dims(issue: Issue) -> tuple[float, float]:
    return (float(issue.specs.page_width_mm), float(issue.specs.page_height_mm))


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
    """Página completa (A5 o Media Carta) lista para vista previa o colocación directa."""
    page_w, page_h = _page_dims(issue)
    grid_mm = 108.0 if page_w < 144.0 else 112.0
    margin_x = (page_w - grid_mm) / 2.0
    grid_y = 40.0

    els: list[str] = [
        f'<rect x="0" y="0" width="{page_w:.1f}" height="{page_h:.1f}" fill="#FFFFFF" />',
        f'<text x="{margin_x:.2f}" y="17.5" font-family="{FONT_SANS}" font-size="2.7" '
        f'letter-spacing="0.4" fill="{INK_MUTED}">'
        f'{escape(f"SECCIÓN {puzzle.theme_index:02d}  ·  {puzzle.theme_title.upper()}")}</text>',
        f'<text x="{page_w - margin_x:.2f}" y="17.5" text-anchor="end" font-family="{FONT_SANS}" '
        f'font-size="2.7" letter-spacing="0.3" fill="{INK_MUTED}">'
        f'Nº {puzzle.global_index:02d}</text>',
        f'<line x1="{margin_x:.2f}" y1="20.5" x2="{page_w - margin_x:.2f}" y2="20.5" '
        f'stroke="{HAIRLINE}" stroke-width="0.3" />',
        f'<text x="{margin_x:.2f}" y="30.5" font-family="{FONT_SERIF}" font-size="5.8" '
        f'font-weight="600" fill="{INK_PRIMARY}">{escape(puzzle.puzzle_title)}</text>',
    ]
    if puzzle.puzzle_subtitle:
        els.append(
            f'<text x="{margin_x:.2f}" y="35.8" font-family="{FONT_SANS}" font-size="2.85" '
            f'fill="{INK_SECONDARY}">{escape(puzzle.puzzle_subtitle)}</text>'
        )

    els.extend(
        _render_grid_elements(
            puzzle,
            origin_x=margin_x,
            origin_y=grid_y,
            grid_mm=grid_mm,
            show_solution=show_solution,
            font_size_mm=grid_mm / puzzle.grid_size * 0.57,
            show_border=True,
        )
    )

    bank_y = grid_y + grid_mm + 9.0
    els.append(
        f'<line x1="{margin_x:.2f}" y1="{bank_y - 4.0:.1f}" '
        f'x2="{page_w - margin_x:.2f}" y2="{bank_y - 4.0:.1f}" '
        f'stroke="{HAIRLINE}" stroke-width="0.25" />'
    )
    cols = 3
    rows_per_col = math.ceil(len(puzzle.placements) / cols)
    col_w = grid_mm / cols
    row_h = 6.4 if page_h >= 215.0 else 6.2

    els.append('<g id="word-bank">')
    for idx, placement in enumerate(puzzle.placements):
        col_i = idx // rows_per_col
        row_i = idx % rows_per_col
        wx = margin_x + col_i * col_w + 1.5
        wy = bank_y + row_i * row_h + 2.5
        els.append(
            f'  <circle cx="{wx:.2f}" cy="{wy - 1.1:.2f}" r="0.85" '
            f'fill="none" stroke="{INK_MUTED}" stroke-width="0.22" />'
        )
        els.append(
            f'  <text x="{wx + 3.0:.2f}" y="{wy:.2f}" font-family="{FONT_SANS}" '
            f'font-size="3.1" fill="{INK_PRIMARY}">{escape(placement.display_word)}</text>'
        )
    els.append("</g>")

    els.append(
        f'<text x="{page_w / 2:.2f}" y="{page_h - 9.5:.1f}" text-anchor="middle" '
        f'font-family="{FONT_SANS}" font-size="2.4" fill="{INK_MUTED}">'
        f'{escape(issue.title)}  ·  {puzzle.global_index:02d}</text>'
    )

    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{page_w:.1f}mm" height="{page_h:.1f}mm" '
        f'viewBox="0 0 {page_w:.1f} {page_h:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )


def render_main_cover_svg(issue: Issue) -> str:
    """Portada principal (A5 o Media Carta) minimalista, estilo elementary OS + revista literaria."""
    page_w, page_h = _page_dims(issue)
    accent = issue.specs.accent_color or INK_PRIMARY
    margin = 20.0 if page_w < 144.0 else 22.0
    title_lines = _wrap_text(issue.title, 17 if page_w < 144.0 else 18)
    subtitle_lines = _wrap_text(issue.subtitle, 34 if page_w < 144.0 else 36)

    els: list[str] = [
        f'<rect x="0" y="0" width="{page_w:.1f}" height="{page_h:.1f}" fill="#FFFFFF" />',
        f'<rect x="11" y="11" width="{page_w - 22:.1f}" height="{page_h - 22:.1f}" '
        f'rx="2.0" ry="2.0" fill="none" stroke="{HAIRLINE}" stroke-width="0.35" />',
        f'<text x="{margin:.1f}" y="27" font-family="{FONT_SANS}" font-size="3.1" '
        f'letter-spacing="0.7" fill="{INK_MUTED}">NÚMERO {issue.number:02d}</text>',
        f'<text x="{page_w - margin:.1f}" y="27" text-anchor="end" font-family="{FONT_SANS}" '
        f'font-size="3.1" letter-spacing="0.5" fill="{INK_MUTED}">'
        f'{escape(issue.edition_date or "SOPAS DE LETRAS EN CALMA")}</text>',
        f'<line x1="{margin:.1f}" y1="32" x2="{page_w - margin:.1f}" y2="32" stroke="{HAIRLINE}" stroke-width="0.3" />',
    ]

    mx0, my0, mstep = margin, 48.0, 7.2
    els.append('<g id="cover-motif">')
    for r in range(5):
        for c in range(5):
            cx = mx0 + c * mstep + 2.5
            cy = my0 + r * mstep + 2.5
            highlight = r == 4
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
                f'fill="{fill}">{COVER_MOTIF[r][c]}</text>'
            )
    els.append("</g>")

    ty = 108.0
    for line in title_lines:
        els.append(
            f'<text x="{margin:.1f}" y="{ty:.1f}" font-family="{FONT_SERIF}" font-size="10.6" '
            f'font-weight="600" fill="{INK_PRIMARY}">{escape(line)}</text>'
        )
        ty += 13.2

    els.append(
        f'<line x1="{margin:.1f}" y1="{ty - 5.0:.1f}" x2="{margin + 24:.1f}" y2="{ty - 5.0:.1f}" '
        f'stroke="{accent}" stroke-width="0.7" />'
    )

    sy = ty + 4.0
    for line in subtitle_lines:
        els.append(
            f'<text x="{margin:.1f}" y="{sy:.1f}" font-family="{FONT_SANS}" font-size="3.8" '
            f'fill="{INK_SECONDARY}">{escape(line)}</text>'
        )
        sy += 5.8

    els.append(
        f'<line x1="{margin:.1f}" y1="{page_h - 34:.1f}" x2="{page_w - margin:.1f}" y2="{page_h - 34:.1f}" '
        f'stroke="{HAIRLINE}" stroke-width="0.3" />'
    )
    els.append(
        f'<text x="{margin:.1f}" y="{page_h - 25:.1f}" font-family="{FONT_SANS}" font-size="3.0" '
        f'fill="{INK_SECONDARY}">{escape(issue.tagline)}</text>'
    )
    els.append(
        f'<text x="{margin:.1f}" y="{page_h - 19:.1f}" font-family="{FONT_SANS}" font-size="2.5" '
        f'letter-spacing="0.4" fill="{INK_MUTED}">'
        f'{issue.specs.themes_count} TEMAS  ·  {issue.specs.themes_count * issue.specs.puzzles_per_theme} SOPAS DE LETRAS  ·  NOTAS PUNTEADAS</text>'
    )

    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{page_w:.1f}mm" height="{page_h:.1f}mm" '
        f'viewBox="0 0 {page_w:.1f} {page_h:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )


def render_section_cover_svg(theme: Theme, issue: Issue) -> str:
    """Portada de sección (A5 o Media Carta) para cada uno de los 8 temas."""
    page_w, page_h = _page_dims(issue)
    margin = 20.0 if page_w < 144.0 else 22.0
    start_num = (theme.index - 1) * issue.specs.puzzles_per_theme + 1
    end_num = theme.index * issue.specs.puzzles_per_theme
    accent = theme.accent_color or issue.specs.accent_color or INK_PRIMARY

    title_lines = _wrap_text(theme.title, 18 if page_w < 144.0 else 20)
    epigraph_text = theme.epigraph or theme.sensory_brief
    epigraph_lines = _wrap_text(epigraph_text, 37 if page_w < 144.0 else 40)

    els: list[str] = [
        f'<rect x="0" y="0" width="{page_w:.1f}" height="{page_h:.1f}" fill="#FFFFFF" />',
        f'<text x="{margin:.1f}" y="34" font-family="{FONT_SANS}" font-size="2.9" '
        f'letter-spacing="0.6" fill="{INK_MUTED}">SECCIÓN</text>',
        f'<text x="{margin:.1f}" y="54" font-family="{FONT_SANS}" font-size="18.0" '
        f'font-weight="300" fill="{HAIRLINE}">{theme.index:02d}</text>',
        f'<line x1="{margin:.1f}" y1="62" x2="{margin + 26:.1f}" y2="62" stroke="{accent}" stroke-width="0.6" />',
    ]

    ty = 80.0
    for line in title_lines:
        els.append(
            f'<text x="{margin:.1f}" y="{ty:.1f}" font-family="{FONT_SERIF}" font-size="9.2" '
            f'font-weight="600" fill="{INK_PRIMARY}">{escape(line)}</text>'
        )
        ty += 11.5

    ey = ty + 8.0
    for line in epigraph_lines[:6]:
        els.append(
            f'<text x="{margin:.1f}" y="{ey:.1f}" font-family="{FONT_SERIF}" font-style="italic" '
            f'font-size="3.7" fill="{INK_SECONDARY}">{escape(line)}</text>'
        )
        ey += 6.0

    if theme.epigraph_author:
        els.append(
            f'<text x="{margin:.1f}" y="{ey + 3.0:.1f}" font-family="{FONT_SANS}" '
            f'font-size="2.9" letter-spacing="0.2" fill="{INK_MUTED}">'
            f'— {escape(theme.epigraph_author)}</text>'
        )

    els.append(
        f'<line x1="{margin:.1f}" y1="{page_h - 28:.1f}" x2="{page_w - margin:.1f}" y2="{page_h - 28:.1f}" '
        f'stroke="{HAIRLINE}" stroke-width="0.3" />'
    )
    els.append(
        f'<text x="{margin:.1f}" y="{page_h - 20:.1f}" font-family="{FONT_SANS}" font-size="2.8" '
        f'letter-spacing="0.4" fill="{INK_MUTED}">'
        f'SOPAS {start_num:02d} — {end_num:02d}</text>'
    )
    els.append(
        f'<text x="{page_w - margin:.1f}" y="{page_h - 20:.1f}" text-anchor="end" '
        f'font-family="{FONT_SANS}" font-size="2.8" fill="{INK_MUTED}">'
        f'{escape(issue.title)}</text>'
    )

    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{page_w:.1f}mm" height="{page_h:.1f}mm" '
        f'viewBox="0 0 {page_w:.1f} {page_h:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )


def render_solutions_cover_svg(issue: Issue) -> str:
    """Portada de la sección de respuestas (A5 o Media Carta)."""
    page_w, page_h = _page_dims(issue)
    margin = 20.0 if page_w < 144.0 else 22.0
    els: list[str] = [
        f'<rect x="0" y="0" width="{page_w:.1f}" height="{page_h:.1f}" fill="#FFFFFF" />',
        f'<text x="{margin:.1f}" y="34" font-family="{FONT_SANS}" font-size="2.9" '
        f'letter-spacing="0.7" fill="{INK_MUTED}">APÉNDICE</text>',
        f'<line x1="{margin:.1f}" y1="62" x2="{margin + 26:.1f}" y2="62" stroke="{INK_PRIMARY}" stroke-width="0.6" />',
        f'<text x="{margin:.1f}" y="80" font-family="{FONT_SERIF}" font-size="10.0" '
        f'font-weight="600" fill="{INK_PRIMARY}">Respuestas</text>',
        f'<text x="{margin:.1f}" y="92" font-family="{FONT_SANS}" font-size="3.6" '
        f'fill="{INK_SECONDARY}">Solucionario completo de las '
        f'{issue.specs.themes_count * issue.specs.puzzles_per_theme} sopas de letras.</text>',
        f'<line x1="{margin:.1f}" y1="{page_h - 28:.1f}" x2="{page_w - margin:.1f}" y2="{page_h - 28:.1f}" '
        f'stroke="{HAIRLINE}" stroke-width="0.3" />',
        f'<text x="{margin:.1f}" y="{page_h - 20:.1f}" font-family="{FONT_SANS}" font-size="2.8" '
        f'letter-spacing="0.4" fill="{INK_MUTED}">{escape(issue.title.upper())}</text>',
    ]
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{page_w:.1f}mm" height="{page_h:.1f}mm" '
        f'viewBox="0 0 {page_w:.1f} {page_h:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )


def render_dotted_notes_page_svg(
    page_w: float = 148.0,
    page_h: float = 210.0,
    spacing_mm: float = 5.0,
    margin_x: float = 15.0,
    margin_top: float = 24.0,
    margin_bottom: float = 18.0,
    header_label: str = "Notas",
) -> str:
    """Hoja punteada (dot grid 5 mm) minimalista para anotaciones al final de la revista."""
    els: list[str] = [
        f'<rect x="0" y="0" width="{page_w:.1f}" height="{page_h:.1f}" fill="#FFFFFF" />',
        f'<text x="{margin_x:.1f}" y="15.0" font-family="{FONT_SANS}" font-size="2.8" '
        f'letter-spacing="0.5" fill="{INK_MUTED}">{escape(header_label.upper())}</text>',
        f'<line x1="{margin_x:.1f}" y1="18.0" x2="{page_w - margin_x:.1f}" y2="18.0" '
        f'stroke="{HAIRLINE}" stroke-width="0.25" />',
    ]

    cols = int((page_w - 2 * margin_x) // spacing_mm) + 1
    rows = int((page_h - margin_top - margin_bottom) // spacing_mm) + 1
    start_x = (page_w - (cols - 1) * spacing_mm) / 2.0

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
        f'width="{page_w:.1f}mm" height="{page_h:.1f}mm" '
        f'viewBox="0 0 {page_w:.1f} {page_h:.1f}">\n'
        + "\n".join(els)
        + "\n</svg>\n"
    )


def paginate_anecdote_text(
    body: str,
    page_w: float = 139.7,
    page_h: float = 215.9,
    max_pages: int = 3,
) -> list[list[str]]:
    """Divide el texto de la anécdota en 1 a 3 páginas con líneas equilibradas para impresión."""
    paragraphs = [p.strip() for p in body.strip().split("\n\n") if p.strip()]
    if not paragraphs:
        return []

    max_chars = 46 if page_w < 144.0 else 50
    stream: list[str] = []
    for p_idx, para in enumerate(paragraphs):
        single = " ".join(line.strip() for line in para.splitlines() if line.strip())
        stream.extend(_wrap_text(single, max_chars))
        if p_idx < len(paragraphs) - 1:
            stream.append("")

    cap_first = 21 if page_h >= 215.0 else 20
    cap_other = 27 if page_h >= 215.0 else 25

    pages: list[list[str]] = []
    idx = 0
    while idx < len(stream) and len(pages) < max_pages:
        cap = cap_first if not pages else cap_other
        if len(pages) == max_pages - 1:
            cap = max(10, cap - 3)
        chunk = stream[idx : idx + cap]
        while chunk and chunk[0] == "":
            chunk.pop(0)
        while chunk and chunk[-1] == "":
            chunk.pop()
        if chunk:
            pages.append(chunk)
        idx += cap

    if len(pages) == 1 and len(pages[0]) > cap_first - 4 and max_pages >= 2:
        split_at = cap_first - 4
        pages = [pages[0][:split_at], pages[0][split_at:]]

    return pages


def render_anecdote_pages_svg(
    issue: Issue,
    cta_line: str,
) -> list[str]:
    """Renderiza las páginas (1 a 3) de la anécdota en SVG (Media Carta o A5)."""
    if not issue.anecdote.enabled or not issue.anecdote.body.strip():
        return []

    page_w, page_h = _page_dims(issue)
    margin = 18.0 if page_w < 144.0 else 20.0
    pages = paginate_anecdote_text(
        issue.anecdote.body,
        page_w=page_w,
        page_h=page_h,
        max_pages=issue.anecdote.max_pages,
    )
    if not pages:
        return []

    title = issue.anecdote.title.strip() or "Anécdota"
    title_lines = _wrap_text(title, 26 if page_w < 144.0 else 28)
    svgs: list[str] = []

    for p_num, lines in enumerate(pages, start=1):
        is_first = p_num == 1
        is_last = p_num == len(pages)

        els: list[str] = [
            f'<rect x="0" y="0" width="{page_w:.1f}" height="{page_h:.1f}" fill="#FFFFFF" />',
            f'<text x="{margin:.1f}" y="17.5" font-family="{FONT_SANS}" font-size="2.7" '
            f'letter-spacing="0.5" fill="{INK_MUTED}">INTERLUDIO  ·  ANÉCDOTA</text>',
            f'<text x="{page_w - margin:.1f}" y="17.5" text-anchor="end" font-family="{FONT_SANS}" '
            f'font-size="2.7" fill="{INK_MUTED}">{p_num} / {len(pages)}</text>',
            f'<line x1="{margin:.1f}" y1="20.5" x2="{page_w - margin:.1f}" y2="20.5" '
            f'stroke="{HAIRLINE}" stroke-width="0.3" />',
        ]

        y = 34.0
        if is_first:
            for tline in title_lines[:2]:
                els.append(
                    f'<text x="{margin:.1f}" y="{y:.1f}" font-family="{FONT_SERIF}" font-size="7.4" '
                    f'font-weight="600" fill="{INK_PRIMARY}">{escape(tline)}</text>'
                )
                y += 9.0
            els.append(
                f'<line x1="{margin:.1f}" y1="{y - 2.0:.1f}" x2="{margin + 22:.1f}" y2="{y - 2.0:.1f}" '
                f'stroke="{INK_PRIMARY}" stroke-width="0.55" />'
            )
            y += 7.5
        else:
            y = 33.0

        for line in lines:
            if line == "":
                y += 3.6
                continue
            els.append(
                f'<text x="{margin:.1f}" y="{y:.1f}" font-family="{FONT_SERIF}" font-size="3.65" '
                f'fill="{INK_PRIMARY}">{escape(line)}</text>'
            )
            y += 5.5

        if is_last and cta_line.strip():
            cta_y = page_h - 32.0
            cta_wrapped = _wrap_text(cta_line.strip(), 42 if page_w < 144.0 else 46)
            els.append(
                f'<line x1="{margin:.1f}" y1="{cta_y - 5.5:.1f}" x2="{page_w - margin:.1f}" y2="{cta_y - 5.5:.1f}" '
                f'stroke="{HAIRLINE}" stroke-width="0.3" />'
            )
            cy = cta_y + 0.5
            for cline in cta_wrapped[:2]:
                els.append(
                    f'<text x="{margin:.1f}" y="{cy:.1f}" font-family="{FONT_SANS}" font-style="italic" '
                    f'font-size="3.0" fill="{INK_SECONDARY}">{escape(cline)}</text>'
                )
                cy += 4.6

        els.append(
            f'<text x="{page_w / 2:.2f}" y="{page_h - 9.5:.1f}" text-anchor="middle" '
            f'font-family="{FONT_SANS}" font-size="2.4" fill="{INK_MUTED}">'
            f'{escape(issue.title)}  ·  Anécdota</text>'
        )

        svgs.append(
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{page_w:.1f}mm" height="{page_h:.1f}mm" '
            f'viewBox="0 0 {page_w:.1f} {page_h:.1f}">\n'
            + "\n".join(els)
            + "\n</svg>\n"
        )

    return svgs
