"""Generador de PDF vectorial DeviceCMYK (sin perfiles ICC) con rebase y guías de corte.

Cumple lineamientos de formación editorial para imprenta y Affinity Publisher:
- Espacio de color DeviceCMYK puro (0% RGB, texto en negro puro 0/0/0/100 K).
- Sin perfiles ICC incrustados.
- Rebase (bleed) configurable de 3 a 5 mm hacia afuera y zona de seguridad de >= 5 mm hacia adentro.
- Guías de corte en las 4 esquinas + /TrimBox y /BleedBox exactos en cada página.
- Control explícito de sobreimpresión (overprint=False en fondos, vectores y blancos;
  controlable para texto negro puro 100% K).
"""

from __future__ import annotations

import math
from pathlib import Path

from reportlab.lib.colors import CMYKColor
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .models import GeneratedIssueBundle, GeneratedPuzzle, Issue, Theme
from .svg_renderer import paginate_anecdote_text

# Paleta DeviceCMYK pura en canal K (evita registro borroso en 4 tintas y negro compuesto)
CMYK_BLACK = CMYKColor(0.0, 0.0, 0.0, 1.0)
CMYK_SECONDARY = CMYKColor(0.0, 0.0, 0.0, 0.72)
CMYK_MUTED = CMYKColor(0.0, 0.0, 0.0, 0.48)
CMYK_HAIRLINE = CMYKColor(0.0, 0.0, 0.0, 0.20)
CMYK_DOT = CMYKColor(0.0, 0.0, 0.0, 0.25)
CMYK_SOLUTION_FILL = CMYKColor(0.0, 0.0, 0.0, 0.12)
CMYK_SOLUTION_STROKE = CMYKColor(0.0, 0.0, 0.0, 0.42)
CMYK_FAINT_LETTER = CMYKColor(0.0, 0.0, 0.0, 0.34)
CMYK_WHITE = CMYKColor(0.0, 0.0, 0.0, 0.0)

_FONTS_REGISTERED = False
_FONT_SANS = "Helvetica"
_FONT_SANS_BOLD = "Helvetica-Bold"
_FONT_SERIF = "Times-Roman"
_FONT_SERIF_BOLD = "Times-Bold"
_FONT_SERIF_ITALIC = "Times-Italic"


def _register_fonts() -> None:
    global _FONTS_REGISTERED, _FONT_SANS, _FONT_SANS_BOLD
    global _FONT_SERIF, _FONT_SERIF_BOLD, _FONT_SERIF_ITALIC
    if _FONTS_REGISTERED:
        return

    candidates = [
        ("NotoSans", "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
        ("NotoSans-Bold", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        ("NotoSerif", "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf"),
        ("NotoSerif-Bold", "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf"),
        ("NotoSerif-Italic", "/usr/share/fonts/truetype/noto/NotoSerif-Italic.ttf"),
    ]
    registered: set[str] = set()
    for name, path in candidates:
        if Path(path).exists():
            pdfmetrics.registerFont(TTFont(name, path))
            registered.add(name)

    if "NotoSans" in registered:
        _FONT_SANS = "NotoSans"
    if "NotoSans-Bold" in registered:
        _FONT_SANS_BOLD = "NotoSans-Bold"
    if "NotoSerif" in registered:
        _FONT_SERIF = "NotoSerif"
    if "NotoSerif-Bold" in registered:
        _FONT_SERIF_BOLD = "NotoSerif-Bold"
    if "NotoSerif-Italic" in registered:
        _FONT_SERIF_ITALIC = "NotoSerif-Italic"

    _FONTS_REGISTERED = True


class PrepressPageContext:
    """Administra caja de corte (A5), rebase exterior (3–5 mm) y guías de corte."""

    def __init__(self, issue: Issue) -> None:
        self.trim_w = issue.specs.page_width_mm * mm
        self.trim_h = issue.specs.page_height_mm * mm
        self.bleed = max(3.0, min(10.0, issue.specs.bleed_mm)) * mm
        self.safety = max(3.0, issue.specs.safety_margin_mm) * mm
        self.crop_marks = issue.specs.include_crop_marks
        self.overprint_black = issue.specs.overprint_black_text
        # Banda exterior adicional para alojar guías de corte sin invadir el rebase
        self.slug = (8.0 * mm) if self.crop_marks else 0.0
        self.offset = self.bleed + self.slug
        self.media_w = self.trim_w + 2 * self.offset
        self.media_h = self.trim_h + 2 * self.offset

    def begin_page(self, c: canvas.Canvas) -> None:
        """Prepara fondo blanco sin sobreimpresión y traslada el origen a la esquina de corte A5."""
        c.setPageSize((self.media_w, self.media_h))
        # Asegurar sobreimpresión desactivada al inicio de cada página
        c.setFillOverprint(False)
        c.setStrokeOverprint(False)
        # Fondo papel blanco CMYK cubriendo hasta el borde de rebase (bleed)
        c.saveState()
        c.setFillColor(CMYK_WHITE)
        c.rect(
            self.slug,
            self.slug,
            self.trim_w + 2 * self.bleed,
            self.trim_h + 2 * self.bleed,
            stroke=0,
            fill=1,
        )
        c.restoreState()

        if self.crop_marks:
            self._draw_crop_marks(c)

        c.saveState()
        c.translate(self.offset, self.offset)

    def end_page(self, c: canvas.Canvas) -> None:
        """Cierra transformación, escribe TrimBox/BleedBox nativos en el PDF y emite la página."""
        c.restoreState()
        c.setFillOverprint(False)
        c.setStrokeOverprint(False)
        c.setTrimBox(
            (
                round(self.offset, 3),
                round(self.offset, 3),
                round(self.offset + self.trim_w, 3),
                round(self.offset + self.trim_h, 3),
            )
        )
        c.setBleedBox(
            (
                round(self.slug, 3),
                round(self.slug, 3),
                round(self.slug + self.trim_w + 2 * self.bleed, 3),
                round(self.slug + self.trim_h + 2 * self.bleed, 3),
            )
        )
        c.showPage()

    def _draw_crop_marks(self, c: canvas.Canvas) -> None:
        """Guías de corte finas (0.25 pt) en negro puro 100% K fuera del área de rebase."""
        mark_len = 5.0 * mm
        gap = self.bleed + 1.0 * mm
        x0 = self.offset
        y0 = self.offset
        x1 = self.offset + self.trim_w
        y1 = self.offset + self.trim_h

        c.saveState()
        c.setStrokeOverprint(False)
        c.setStrokeColor(CMYK_BLACK)
        c.setLineWidth(0.25)

        # Inferior izquierda
        c.line(x0 - gap - mark_len, y0, x0 - gap, y0)
        c.line(x0, y0 - gap - mark_len, x0, y0 - gap)
        # Inferior derecha
        c.line(x1 + gap, y0, x1 + gap + mark_len, y0)
        c.line(x1, y0 - gap - mark_len, x1, y0 - gap)
        # Superior izquierda
        c.line(x0 - gap - mark_len, y1, x0 - gap, y1)
        c.line(x0, y1 + gap, x0, y1 + gap + mark_len)
        # Superior derecha
        c.line(x1 + gap, y1, x1 + gap + mark_len, y1)
        c.line(x1, y1 + gap, x1, y1 + gap + mark_len)
        c.restoreState()


def _set_text_black(c: canvas.Canvas, overprint: bool) -> None:
    c.setFillColor(CMYK_BLACK)
    c.setFillOverprint(overprint)


def _reset_overprint(c: canvas.Canvas) -> None:
    c.setFillOverprint(False)
    c.setStrokeOverprint(False)


def _wrap_lines(
    c: canvas.Canvas, text: str, font_name: str, font_size: float, max_w: float
) -> list[str]:
    words = text.strip().split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        test = f"{cur} {w}"
        if c.stringWidth(test, font_name, font_size) <= max_w:
            cur = test
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _draw_grid(
    c: canvas.Canvas,
    puzzle: GeneratedPuzzle,
    x: float,
    y_bottom: float,
    size_pt: float,
    show_solution: bool = False,
    font_size: float = 11.5,
    overprint_black: bool = False,
) -> None:
    n = puzzle.grid_size
    cell = size_pt / n

    c.saveState()
    _reset_overprint(c)
    c.setStrokeColor(CMYK_HAIRLINE)
    c.setLineWidth(0.75)
    c.roundRect(x, y_bottom, size_pt, size_pt, 4.0, stroke=1, fill=0)

    if show_solution:
        c.setLineCap(1)
        for p in puzzle.placements:
            x1 = x + (p.col + 0.5) * cell
            y1 = y_bottom + (n - 1 - p.row + 0.5) * cell
            x2 = x + (p.end_col + 0.5) * cell
            y2 = y_bottom + (n - 1 - p.end_row + 0.5) * cell
            c.setStrokeColor(CMYK_SOLUTION_FILL)
            c.setLineWidth(cell * 0.72)
            c.line(x1, y1, x2, y2)
            c.setStrokeColor(CMYK_SOLUTION_STROKE)
            c.setLineWidth(0.55)
            c.line(x1, y1, x2, y2)

    placed_coords: set[tuple[int, int]] = set()
    if show_solution:
        for p in puzzle.placements:
            for i in range(len(p.grid_word)):
                placed_coords.add((p.row + p.dr * i, p.col + p.dc * i))

    for r in range(n):
        cy = y_bottom + (n - 1 - r + 0.5) * cell - font_size * 0.34
        for col in range(n):
            cx = x + (col + 0.5) * cell
            if show_solution:
                is_word = (r, col) in placed_coords
                c.setFont(_FONT_SANS_BOLD if is_word else _FONT_SANS, font_size)
                if is_word:
                    _set_text_black(c, overprint_black)
                else:
                    c.setFillOverprint(False)
                    c.setFillColor(CMYK_FAINT_LETTER)
            else:
                c.setFont(_FONT_SANS, font_size)
                _set_text_black(c, overprint_black)
            c.drawCentredString(cx, cy, puzzle.grid[r][col])

    _reset_overprint(c)
    c.restoreState()


def _draw_main_cover(c: canvas.Canvas, issue: Issue, ctx: PrepressPageContext) -> None:
    ctx.begin_page(c)
    w, h = ctx.trim_w, ctx.trim_h
    c.setStrokeColor(CMYK_HAIRLINE)
    c.setLineWidth(0.8)
    c.roundRect(12 * mm, 12 * mm, w - 24 * mm, h - 24 * mm, 5, stroke=1, fill=0)

    c.setFont(_FONT_SANS, 8.5)
    c.setFillColor(CMYK_MUTED)
    c.drawString(22 * mm, h - 27 * mm, f"NÚMERO {issue.number:02d}")
    c.drawRightString(w - 22 * mm, h - 27 * mm, issue.edition_date or "SOPAS DE LETRAS EN CALMA")
    c.setStrokeColor(CMYK_HAIRLINE)
    c.line(22 * mm, h - 32 * mm, w - 22 * mm, h - 32 * mm)

    motif = ["GLOSA", "ELRIO", "EALMA", "PAUSA", "MUNDO"]
    mx0 = 24.5 * mm
    my0 = h - 50 * mm
    step = 7.2 * mm
    c.setLineCap(1)
    c.setStrokeColor(CMYK_SOLUTION_FILL)
    c.setLineWidth(5.2 * mm)
    c.line(mx0, my0 - 4 * step + 1.0 * mm, mx0 + 4 * step, my0 - 4 * step + 1.0 * mm)
    for r, row_str in enumerate(motif):
        for col, ch in enumerate(row_str):
            c.setFont(_FONT_SANS_BOLD if r == 4 else _FONT_SANS, 9.5)
            if r == 4:
                _set_text_black(c, ctx.overprint_black)
            else:
                c.setFillOverprint(False)
                c.setFillColor(CMYK_FAINT_LETTER)
            c.drawCentredString(mx0 + col * step, my0 - r * step, ch)
    _reset_overprint(c)

    title_lines = _wrap_lines(c, issue.title, _FONT_SERIF_BOLD, 28, w - 44 * mm)
    y = h - 108 * mm
    c.setFont(_FONT_SERIF_BOLD, 28)
    _set_text_black(c, ctx.overprint_black)
    for line in title_lines:
        c.drawString(22 * mm, y, line)
        y -= 12.5 * mm
    _reset_overprint(c)

    c.setStrokeColor(CMYK_BLACK)
    c.setLineWidth(1.5)
    c.line(22 * mm, y + 4 * mm, 46 * mm, y + 4 * mm)

    sub_lines = _wrap_lines(c, issue.subtitle, _FONT_SANS, 10.5, w - 44 * mm)
    c.setFont(_FONT_SANS, 10.5)
    c.setFillColor(CMYK_SECONDARY)
    y -= 4 * mm
    for line in sub_lines:
        c.drawString(22 * mm, y, line)
        y -= 5.5 * mm

    c.setStrokeColor(CMYK_HAIRLINE)
    c.setLineWidth(0.75)
    c.line(22 * mm, 34 * mm, w - 22 * mm, 34 * mm)
    c.setFont(_FONT_SANS, 8.5)
    c.setFillColor(CMYK_SECONDARY)
    c.drawString(22 * mm, 25 * mm, issue.tagline)
    c.setFont(_FONT_SANS, 7.2)
    c.setFillColor(CMYK_MUTED)
    total = issue.specs.themes_count * issue.specs.puzzles_per_theme
    c.drawString(
        22 * mm,
        19 * mm,
        f"{issue.specs.themes_count} TEMAS  ·  {total} SOPAS DE LETRAS  ·  NOTAS PUNTEADAS",
    )
    ctx.end_page(c)


def _fit_font_size(
    c: canvas.Canvas,
    text: str,
    font_name: str,
    preferred_size: float,
    max_width: float,
    min_size: float = 8.5,
) -> float:
    """Ajusta suavemente el cuerpo tipográfico para garantizar una sola línea sin empalmes."""
    size = preferred_size
    while size > min_size and c.stringWidth(text, font_name, size) > max_width:
        size -= 0.4
    return round(max(size, min_size), 2)


def _draw_index_page(c: canvas.Canvas, issue: Issue, ctx: PrepressPageContext) -> None:
    ctx.begin_page(c)
    w, h = ctx.trim_w, ctx.trim_h
    margin = (18.0 if issue.specs.page_width_mm < 144.0 else 22.0) * mm
    title_x = margin + 9.0 * mm
    # Reserva generosa a la derecha para la paginación (ej. "71–80") + aire visual
    max_title_w = w - margin - title_x - 16.0 * mm

    c.setFont(_FONT_SANS, 8)
    c.setFillColor(CMYK_MUTED)
    c.drawString(margin, h - 26 * mm, "ÍNDICE DEL NÚMERO")
    c.setStrokeColor(CMYK_HAIRLINE)
    c.line(margin, h - 30 * mm, w - margin, h - 30 * mm)

    y = h - 46 * mm
    for theme in issue.themes:
        start_n = (theme.index - 1) * issue.specs.puzzles_per_theme + 1
        end_n = theme.index * issue.specs.puzzles_per_theme
        c.setFont(_FONT_SANS, 8.5)
        c.setFillColor(CMYK_MUTED)
        c.drawString(margin, y, f"{theme.index:02d}")
        title_size = _fit_font_size(c, theme.title, _FONT_SERIF_BOLD, 10.5, max_title_w, min_size=8.8)
        c.setFont(_FONT_SERIF_BOLD, title_size)
        _set_text_black(c, ctx.overprint_black)
        c.drawString(title_x, y, theme.title)
        _reset_overprint(c)
        c.setFont(_FONT_SANS, 8)
        c.setFillColor(CMYK_MUTED)
        c.drawRightString(w - margin, y, f"{start_n:02d}–{end_n:02d}")
        y -= 13.5 * mm

    c.setStrokeColor(CMYK_HAIRLINE)
    c.line(margin, 34 * mm, w - margin, 34 * mm)
    c.setFont(_FONT_SANS, 7.5)
    c.setFillColor(CMYK_MUTED)
    c.drawString(margin, 26 * mm, f"{issue.title}  ·  Número {issue.number:02d}")
    if issue.isbn:
        c.drawString(margin, 21 * mm, f"ISBN {issue.isbn}")
    ctx.end_page(c)


def _draw_section_cover(
    c: canvas.Canvas, theme: Theme, issue: Issue, ctx: PrepressPageContext
) -> None:
    ctx.begin_page(c)
    w, h = ctx.trim_w, ctx.trim_h
    c.setFont(_FONT_SANS, 8)
    c.setFillColor(CMYK_MUTED)
    c.drawString(22 * mm, h - 34 * mm, "SECCIÓN")
    c.setFont(_FONT_SANS, 44)
    c.setFillColor(CMYK_HAIRLINE)
    c.drawString(22 * mm, h - 54 * mm, f"{theme.index:02d}")
    c.setStrokeColor(CMYK_BLACK)
    c.setLineWidth(1.3)
    c.line(22 * mm, h - 62 * mm, 48 * mm, h - 62 * mm)

    title_lines = _wrap_lines(c, theme.title, _FONT_SERIF_BOLD, 24, w - 44 * mm)
    y = h - 80 * mm
    c.setFont(_FONT_SERIF_BOLD, 24)
    _set_text_black(c, ctx.overprint_black)
    for line in title_lines:
        c.drawString(22 * mm, y, line)
        y -= 11 * mm
    _reset_overprint(c)

    epigraph = theme.epigraph or theme.sensory_brief
    if epigraph:
        y -= 6 * mm
        c.setFont(_FONT_SERIF_ITALIC, 10.5)
        c.setFillColor(CMYK_SECONDARY)
        for line in _wrap_lines(c, epigraph, _FONT_SERIF_ITALIC, 10.5, w - 44 * mm)[:6]:
            c.drawString(22 * mm, y, line)
            y -= 5.8 * mm
        if theme.epigraph_author:
            y -= 2.5 * mm
            c.setFont(_FONT_SANS, 8.2)
            c.setFillColor(CMYK_MUTED)
            c.drawString(22 * mm, y, f"— {theme.epigraph_author}")

    start_n = (theme.index - 1) * issue.specs.puzzles_per_theme + 1
    end_n = theme.index * issue.specs.puzzles_per_theme
    c.setStrokeColor(CMYK_HAIRLINE)
    c.setLineWidth(0.7)
    c.line(22 * mm, 28 * mm, w - 22 * mm, 28 * mm)
    c.setFont(_FONT_SANS, 8)
    c.setFillColor(CMYK_MUTED)
    c.drawString(22 * mm, 20 * mm, f"SOPAS {start_n:02d} — {end_n:02d}")
    c.drawRightString(w - 22 * mm, 20 * mm, issue.title)
    ctx.end_page(c)


def _draw_puzzle_page(
    c: canvas.Canvas, puzzle: GeneratedPuzzle, issue: Issue, ctx: PrepressPageContext
) -> None:
    ctx.begin_page(c)
    w, h = ctx.trim_w, ctx.trim_h
    grid_mm = 108.0 if issue.specs.page_width_mm < 144.0 else 112.0
    grid_size_pt = grid_mm * mm
    margin_x = (w - grid_size_pt) / 2.0  # >= 15.85 mm, holgado sobre el margen seguro de 5 mm

    c.setFont(_FONT_SANS, 7.5)
    c.setFillColor(CMYK_MUTED)
    c.drawString(
        margin_x,
        h - 17.5 * mm,
        f"SECCIÓN {puzzle.theme_index:02d}  ·  {puzzle.theme_title.upper()}",
    )
    c.drawRightString(w - margin_x, h - 17.5 * mm, f"Nº {puzzle.global_index:02d}")
    c.setStrokeColor(CMYK_HAIRLINE)
    c.setLineWidth(0.7)
    c.line(margin_x, h - 20.5 * mm, w - margin_x, h - 20.5 * mm)

    preferred_title_pt = 16.0 if issue.specs.page_width_mm < 144.0 else 16.5
    fitted_title_pt = _fit_font_size(
        c, puzzle.puzzle_title, _FONT_SERIF_BOLD, preferred_title_pt, grid_size_pt, min_size=12.5
    )
    c.setFont(_FONT_SERIF_BOLD, fitted_title_pt)
    _set_text_black(c, ctx.overprint_black)
    c.drawString(margin_x, h - 30.5 * mm, puzzle.puzzle_title)
    _reset_overprint(c)
    if puzzle.puzzle_subtitle:
        c.setFont(_FONT_SANS, 8.2)
        c.setFillColor(CMYK_SECONDARY)
        c.drawString(margin_x, h - 35.8 * mm, puzzle.puzzle_subtitle)

    grid_bottom = h - 40 * mm - grid_size_pt
    _draw_grid(
        c,
        puzzle,
        margin_x,
        grid_bottom,
        grid_size_pt,
        show_solution=False,
        font_size=11.4 if grid_mm < 110.0 else 11.8,
        overprint_black=ctx.overprint_black,
    )

    bank_top = grid_bottom - 9.0 * mm
    c.setStrokeColor(CMYK_HAIRLINE)
    c.setLineWidth(0.6)
    c.line(margin_x, bank_top + 4 * mm, w - margin_x, bank_top + 4 * mm)

    cols = 3
    rows_per_col = math.ceil(len(puzzle.placements) / cols)
    col_w = grid_size_pt / cols
    row_h = (6.5 if issue.specs.page_height_mm >= 215.0 else 6.2) * mm

    for idx, p in enumerate(puzzle.placements):
        col_i = idx // rows_per_col
        row_i = idx % rows_per_col
        wx = margin_x + col_i * col_w + 1.5 * mm
        wy = bank_top - row_i * row_h - 2.2 * mm
        c.setStrokeColor(CMYK_MUTED)
        c.setLineWidth(0.5)
        c.circle(wx, wy + 1.0 * mm, 0.85 * mm, stroke=1, fill=0)
        c.setFont(_FONT_SANS, 8.8)
        _set_text_black(c, ctx.overprint_black)
        c.drawString(wx + 3.0 * mm, wy, p.display_word)
    _reset_overprint(c)

    c.setFont(_FONT_SANS, 7)
    c.setFillColor(CMYK_MUTED)
    c.drawCentredString(w / 2, 9.5 * mm, f"{issue.title}  ·  {puzzle.global_index:02d}")
    ctx.end_page(c)


def _draw_solutions_cover(c: canvas.Canvas, issue: Issue, ctx: PrepressPageContext) -> None:
    ctx.begin_page(c)
    w, h = ctx.trim_w, ctx.trim_h
    c.setFont(_FONT_SANS, 8)
    c.setFillColor(CMYK_MUTED)
    c.drawString(22 * mm, h - 34 * mm, "APÉNDICE")
    c.setStrokeColor(CMYK_BLACK)
    c.setLineWidth(1.3)
    c.line(22 * mm, h - 62 * mm, 48 * mm, h - 62 * mm)

    c.setFont(_FONT_SERIF_BOLD, 26)
    _set_text_black(c, ctx.overprint_black)
    c.drawString(22 * mm, h - 80 * mm, "Respuestas")
    _reset_overprint(c)
    total = issue.specs.themes_count * issue.specs.puzzles_per_theme
    c.setFont(_FONT_SANS, 10)
    c.setFillColor(CMYK_SECONDARY)
    c.drawString(22 * mm, h - 92 * mm, f"Solucionario completo de las {total} sopas de letras.")

    c.setStrokeColor(CMYK_HAIRLINE)
    c.setLineWidth(0.7)
    c.line(22 * mm, 28 * mm, w - 22 * mm, 28 * mm)
    c.setFont(_FONT_SANS, 8)
    c.setFillColor(CMYK_MUTED)
    c.drawString(22 * mm, 20 * mm, issue.title.upper())
    ctx.end_page(c)


def _draw_solutions_pages(
    c: canvas.Canvas,
    puzzles: list[GeneratedPuzzle],
    issue: Issue,
    ctx: PrepressPageContext,
) -> None:
    w, h = ctx.trim_w, ctx.trim_h
    margin_x = 14 * mm
    gap_x = 8 * mm
    card_w = (w - 2 * margin_x - gap_x) / 2
    grid_pt = card_w

    positions = [
        (margin_x, h - 32 * mm - grid_pt),
        (margin_x + card_w + gap_x, h - 32 * mm - grid_pt),
        (margin_x, h - 116 * mm - grid_pt),
        (margin_x + card_w + gap_x, h - 116 * mm - grid_pt),
    ]

    for page_start in range(0, len(puzzles), 4):
        ctx.begin_page(c)
        chunk = puzzles[page_start : page_start + 4]
        c.setFont(_FONT_SANS, 7.5)
        c.setFillColor(CMYK_MUTED)
        c.drawString(margin_x, h - 16 * mm, "RESPUESTAS")
        c.drawRightString(
            w - margin_x,
            h - 16 * mm,
            f"Nº {chunk[0].global_index:02d}–{chunk[-1].global_index:02d}",
        )
        c.setStrokeColor(CMYK_HAIRLINE)
        c.setLineWidth(0.6)
        c.line(margin_x, h - 19 * mm, w - margin_x, h - 19 * mm)

        for idx, puzzle in enumerate(chunk):
            px, py = positions[idx]
            c.setFont(_FONT_SANS_BOLD, 7.5)
            _set_text_black(c, ctx.overprint_black)
            label = f"{puzzle.global_index:02d}. {puzzle.puzzle_title}"
            if len(label) > 28:
                label = label[:27] + "…"
            c.drawString(px, py + grid_pt + 3.2 * mm, label)
            _reset_overprint(c)
            _draw_grid(
                c,
                puzzle,
                px,
                py,
                grid_pt,
                show_solution=True,
                font_size=5.6,
                overprint_black=ctx.overprint_black,
            )

        c.setFont(_FONT_SANS, 7)
        c.setFillColor(CMYK_MUTED)
        c.drawCentredString(w / 2, 9.5 * mm, issue.title)
        ctx.end_page(c)


def _draw_dotted_notes_page(c: canvas.Canvas, ctx: PrepressPageContext) -> None:
    ctx.begin_page(c)
    w, h = ctx.trim_w, ctx.trim_h
    margin_x = 16 * mm
    margin_top = 24 * mm
    margin_bottom = 18 * mm
    spacing = 5 * mm

    c.setFont(_FONT_SANS, 7.5)
    c.setFillColor(CMYK_MUTED)
    c.drawString(margin_x, h - 15 * mm, "NOTAS")
    c.setStrokeColor(CMYK_HAIRLINE)
    c.setLineWidth(0.6)
    c.line(margin_x, h - 18 * mm, w - margin_x, h - 18 * mm)

    cols = int((w - 2 * margin_x) // spacing) + 1
    rows = int((h - margin_top - margin_bottom) // spacing) + 1
    start_x = (w - (cols - 1) * spacing) / 2.0

    c.setFillColor(CMYK_DOT)
    c.setFillOverprint(False)
    for r in range(rows):
        y = h - margin_top - r * spacing
        for col in range(cols):
            x = start_x + col * spacing
            c.circle(x, y, 0.38 * mm, stroke=0, fill=1)

    ctx.end_page(c)


def _draw_anecdote_pages(
    c: canvas.Canvas,
    issue: Issue,
    ctx: PrepressPageContext,
    cta_line: str,
) -> int:
    """Dibuja de 1 a 3 páginas de anécdota en DeviceCMYK entre las sopas y las respuestas."""
    if not issue.anecdote.enabled or not issue.anecdote.body.strip():
        return 0

    w, h = ctx.trim_w, ctx.trim_h
    margin = (18.0 if issue.specs.page_width_mm < 144.0 else 20.0) * mm
    max_text_w = w - 2 * margin
    pages = paginate_anecdote_text(
        issue.anecdote.body,
        page_w=issue.specs.page_width_mm,
        page_h=issue.specs.page_height_mm,
        max_pages=issue.anecdote.max_pages,
    )
    if not pages:
        return 0

    title = issue.anecdote.title.strip() or "Anécdota"
    title_lines = _wrap_lines(c, title, _FONT_SERIF_BOLD, 19, max_text_w)

    for p_num, lines in enumerate(pages, start=1):
        ctx.begin_page(c)
        is_first = p_num == 1
        is_last = p_num == len(pages)

        c.setFont(_FONT_SANS, 7.5)
        c.setFillColor(CMYK_MUTED)
        c.drawString(margin, h - 17.5 * mm, "INTERLUDIO  ·  ANÉCDOTA")
        c.drawRightString(w - margin, h - 17.5 * mm, f"{p_num} / {len(pages)}")
        c.setStrokeColor(CMYK_HAIRLINE)
        c.setLineWidth(0.7)
        c.line(margin, h - 20.5 * mm, w - margin, h - 20.5 * mm)

        y = h - 34 * mm
        if is_first:
            c.setFont(_FONT_SERIF_BOLD, 19)
            _set_text_black(c, ctx.overprint_black)
            for tline in title_lines[:2]:
                c.drawString(margin, y, tline)
                y -= 9.0 * mm
            _reset_overprint(c)
            c.setStrokeColor(CMYK_BLACK)
            c.setLineWidth(1.2)
            c.line(margin, y + 2.5 * mm, margin + 22 * mm, y + 2.5 * mm)
            y -= 7.0 * mm
        else:
            y = h - 33 * mm

        c.setFont(_FONT_SERIF, 10.0)
        _set_text_black(c, ctx.overprint_black)
        for line in lines:
            if line == "":
                y -= 3.6 * mm
                continue
            c.drawString(margin, y, line)
            y -= 5.5 * mm
        _reset_overprint(c)

        if is_last and cta_line.strip():
            cta_y = 32 * mm
            c.setStrokeColor(CMYK_HAIRLINE)
            c.setLineWidth(0.6)
            c.line(margin, cta_y + 5.5 * mm, w - margin, cta_y + 5.5 * mm)
            c.setFont(_FONT_SERIF_ITALIC, 8.8)
            c.setFillColor(CMYK_SECONDARY)
            cy = cta_y
            for cline in _wrap_lines(c, cta_line.strip(), _FONT_SERIF_ITALIC, 8.8, max_text_w)[:2]:
                c.drawString(margin, cy, cline)
                cy -= 4.6 * mm

        c.setFont(_FONT_SANS, 7)
        c.setFillColor(CMYK_MUTED)
        c.drawCentredString(w / 2, 9.5 * mm, f"{issue.title}  ·  Anécdota")
        ctx.end_page(c)

    return len(pages)


def export_anecdote_cmyk_pdfs(
    issue: Issue,
    output_dir: Path,
    cta_line: str,
) -> list[Path]:
    """Exporta cada página de la anécdota (1 a 3) como PDF DeviceCMYK individual con rebase y guías."""
    if not issue.anecdote.enabled or not issue.anecdote.body.strip():
        return []
    _register_fonts()
    output_dir.mkdir(parents=True, exist_ok=True)
    ctx = PrepressPageContext(issue)
    pages = paginate_anecdote_text(
        issue.anecdote.body,
        page_w=issue.specs.page_width_mm,
        page_h=issue.specs.page_height_mm,
        max_pages=issue.anecdote.max_pages,
    )
    if not pages:
        return []

    written: list[Path] = []
    # Exportar un PDF multi-página limpio de la anécdota completa para colocar directo en Affinity Publisher
    full_path = output_dir / "anecdote-full.pdf"
    c = canvas.Canvas(str(full_path), pagesize=(ctx.media_w, ctx.media_h))
    _draw_anecdote_pages(c, issue, ctx, cta_line)
    c.save()
    written.append(full_path)
    return written


def build_a5_preview_pdf(
    issue: Issue,
    bundle: GeneratedIssueBundle,
    output_pdf: Path,
    cta_line: str = "",
) -> Path:
    """Genera el PDF vectorial completo en DeviceCMYK (sin ICC) con rebase y guías de corte."""
    _register_fonts()
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    ctx = PrepressPageContext(issue)
    c = canvas.Canvas(str(output_pdf), pagesize=(ctx.media_w, ctx.media_h))
    c.setTitle(f"{issue.title} — Nº {issue.number:02d}")
    c.setAuthor("Revista de Sopa de Letras")

    _draw_main_cover(c, issue, ctx)
    _draw_index_page(c, issue, ctx)

    puzzles_by_theme: dict[int, list[GeneratedPuzzle]] = {}
    for p in bundle.puzzles:
        puzzles_by_theme.setdefault(p.theme_index, []).append(p)

    for theme in issue.themes:
        _draw_section_cover(c, theme, issue, ctx)
        for puzzle in sorted(
            puzzles_by_theme.get(theme.index, []), key=lambda item: item.list_index
        ):
            _draw_puzzle_page(c, puzzle, issue, ctx)

    _draw_anecdote_pages(c, issue, ctx, cta_line)

    _draw_solutions_cover(c, issue, ctx)
    _draw_solutions_pages(
        c, sorted(bundle.puzzles, key=lambda item: item.global_index), issue, ctx
    )

    for _ in range(issue.specs.dotted_pages_count):
        _draw_dotted_notes_page(c, ctx)

    c.save()
    return output_pdf


def export_single_grid_cmyk_pdf(
    puzzle: GeneratedPuzzle,
    output_pdf: Path,
    size_mm: float = 112.0,
    show_solution: bool = False,
    overprint_black: bool = False,
) -> Path:
    """Exporta una rejilla individual como PDF vectorial DeviceCMYK (sin ICC) para Affinity Publisher."""
    _register_fonts()
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    size_pt = size_mm * mm
    pad = 1.5 * mm
    inner = size_pt - 2 * pad
    font_size = (inner / puzzle.grid_size) * 0.58

    c = canvas.Canvas(str(output_pdf), pagesize=(size_pt, size_pt))
    c.setFillOverprint(False)
    c.setStrokeOverprint(False)
    _draw_grid(
        c,
        puzzle,
        pad,
        pad,
        inner,
        show_solution=show_solution,
        font_size=font_size,
        overprint_black=overprint_black,
    )
    c.showPage()
    c.save()
    return output_pdf


def export_single_cover_cmyk_pdf(
    issue: Issue,
    output_pdf: Path,
    kind: str = "main",
    theme: Theme | None = None,
) -> Path:
    """Exporta una portada o hoja punteada individual A5 en DeviceCMYK con rebase y guías de corte."""
    _register_fonts()
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    ctx = PrepressPageContext(issue)
    c = canvas.Canvas(str(output_pdf), pagesize=(ctx.media_w, ctx.media_h))
    if kind == "main":
        _draw_main_cover(c, issue, ctx)
    elif kind == "solutions":
        _draw_solutions_cover(c, issue, ctx)
    elif kind == "dotted":
        _draw_dotted_notes_page(c, ctx)
    elif kind == "section" and theme is not None:
        _draw_section_cover(c, theme, issue, ctx)
    c.save()
    return output_pdf
