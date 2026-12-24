"""Generador del Kit de Marca de 'Glosario del mundo' (PNGs alta resolución, SVGs y favicons).

Basado en el motivo 5x5 de la portada (GLOSA / RICAF / EALMA / PAUSA / [MUNDO])
y la tipografía editorial Noto Serif + Noto Sans.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
BRAND_DIR = ROOT / "brand"
STATIC_BRAND_DIR = ROOT / "src" / "sopa_editorial" / "static" / "brand"

FONT_SANS_REG = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
FONT_SANS_BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
FONT_SERIF_BOLD = "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf"

MOTIF = [
    list("GLOSA"),
    list("RICAF"),
    list("EALMA"),
    list("PAUSA"),
    list("MUNDO"),
]

THEMES = {
    "claro": {
        "ink": "#1D1D1F",
        "muted": "#A6A6AE",
        "secondary": "#5C5C62",
        "pill": "#E5E7EB",
        "hairline": "#D8D8DC",
        "bg": None,
        "tile_bg": None,
        "border": None,
    },
    "oscuro": {
        "ink": "#F5F5F7",
        "muted": "#72727A",
        "secondary": "#B4B4BC",
        "pill": "#33363C",
        "hairline": "#3D4047",
        "bg": None,
        "tile_bg": None,
        "border": None,
    },
    "fondo-crema": {
        "ink": "#1D1D1F",
        "muted": "#A6A6AE",
        "secondary": "#5C5C62",
        "pill": "#E8E4DC",
        "hairline": "#DFDBD2",
        "bg": "#FAF8F4",
        "tile_bg": "#FAF8F4",
        "border": "#E4E0D8",
    },
    "mono-negro": {
        "ink": "#000000",
        "muted": "#000000",
        "secondary": "#000000",
        "pill": None,
        "pill_outline": "#000000",
        "hairline": "#000000",
        "bg": None,
        "tile_bg": None,
        "border": None,
    },
    "mono-blanco": {
        "ink": "#FFFFFF",
        "muted": "#FFFFFF",
        "secondary": "#FFFFFF",
        "pill": None,
        "pill_outline": "#FFFFFF",
        "hairline": "#FFFFFF",
        "bg": None,
        "tile_bg": None,
        "border": None,
    },
}


def _hex_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _draw_motif_pil(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    box_size: float,
    palette: dict,
) -> None:
    """Dibuja la matriz 5x5 con cápsula redondeada detrás de MUNDO."""
    cell = box_size / 5.0
    font_reg = ImageFont.truetype(FONT_SANS_REG, int(cell * 0.56))
    font_bold = ImageFont.truetype(FONT_SANS_BOLD, int(cell * 0.58))

    # Cápsula redondeada en la fila 5 (MUNDO)
    pill_y0 = y0 + 4 * cell + cell * 0.11
    pill_y1 = y0 + 5 * cell - cell * 0.11
    pill_x0 = x0 + cell * 0.04
    pill_x1 = x0 + 5 * cell - cell * 0.04
    radius = (pill_y1 - pill_y0) / 2.0

    if palette.get("pill"):
        draw.rounded_rectangle(
            [pill_x0, pill_y0, pill_x1, pill_y1],
            radius=radius,
            fill=_hex_rgba(palette["pill"]),
        )
    elif palette.get("pill_outline"):
        draw.rounded_rectangle(
            [pill_x0, pill_y0, pill_x1, pill_y1],
            radius=radius,
            outline=_hex_rgba(palette["pill_outline"]),
            width=max(3, int(cell * 0.065)),
        )

    for r in range(5):
        cy = y0 + (r + 0.5) * cell
        is_mundo = r == 4
        font = font_bold if is_mundo else font_reg
        color = _hex_rgba(palette["ink"] if is_mundo else palette["muted"])
        for c in range(5):
            cx = x0 + (c + 0.5) * cell
            ch = MOTIF[r][c]
            draw.text((cx, cy), ch, font=font, fill=color, anchor="mm")


def _svg_motif_elements(x0: float, y0: float, box_size: float, palette: dict) -> list[str]:
    cell = box_size / 5.0
    fs_reg = cell * 0.55
    fs_bold = cell * 0.57
    pill_y = y0 + 4 * cell + cell * 0.12
    pill_h = cell * 0.76
    pill_x = x0 + cell * 0.04
    pill_w = box_size - cell * 0.08
    rx = pill_h / 2.0

    els: list[str] = []
    if palette.get("pill"):
        els.append(
            f'<rect x="{pill_x:.2f}" y="{pill_y:.2f}" width="{pill_w:.2f}" height="{pill_h:.2f}" '
            f'rx="{rx:.2f}" ry="{rx:.2f}" fill="{palette["pill"]}" />'
        )
    elif palette.get("pill_outline"):
        sw = max(1.5, cell * 0.06)
        els.append(
            f'<rect x="{pill_x:.2f}" y="{pill_y:.2f}" width="{pill_w:.2f}" height="{pill_h:.2f}" '
            f'rx="{rx:.2f}" ry="{rx:.2f}" fill="none" stroke="{palette["pill_outline"]}" stroke-width="{sw:.2f}" />'
        )

    for r in range(5):
        is_mundo = r == 4
        fs = fs_bold if is_mundo else fs_reg
        cy = y0 + (r + 0.5) * cell + fs * 0.35
        fill = palette["ink"] if is_mundo else palette["muted"]
        weight = "700" if is_mundo else "400"
        for c in range(5):
            cx = x0 + (c + 0.5) * cell
            els.append(
                f'<text x="{cx:.2f}" y="{cy:.2f}" text-anchor="middle" '
                f'font-family="Noto Sans, Inter, sans-serif" font-size="{fs:.2f}" '
                f'font-weight="{weight}" fill="{fill}">{escape(MOTIF[r][c])}</text>'
            )
    return els


def render_isotipo(palette_name: str, out_png: Path, out_svg: Path | None = None, size: int = 1024) -> None:
    pal = THEMES[palette_name]
    bg_rgba = _hex_rgba(pal["bg"]) if pal["bg"] else (0, 0, 0, 0)
    img = Image.new("RGBA", (size, size), bg_rgba)
    draw = ImageDraw.Draw(img)

    if pal.get("border"):
        m = int(size * 0.05)
        draw.rounded_rectangle(
            [m, m, size - m, size - m],
            radius=int(size * 0.04),
            outline=_hex_rgba(pal["border"]),
            width=max(2, int(size * 0.004)),
        )

    pad = size * 0.14
    _draw_motif_pil(draw, pad, pad, size - 2 * pad, pal)
    img.save(out_png, "PNG")

    if out_svg:
        vb = 512.0
        spad = vb * 0.14
        els: list[str] = []
        if pal["bg"]:
            els.append(f'<rect x="0" y="0" width="{vb}" height="{vb}" fill="{pal["bg"]}" />')
        els.extend(_svg_motif_elements(spad, spad, vb - 2 * spad, pal))
        out_svg.write_text(
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb:.0f} {vb:.0f}">\n'
            + "\n".join(els)
            + "\n</svg>\n",
            encoding="utf-8",
        )


def render_horizontal(palette_name: str, out_png: Path, out_svg: Path | None = None) -> None:
    pal = THEMES[palette_name]
    w, h = 2400, 720
    bg_rgba = _hex_rgba(pal["bg"]) if pal["bg"] else (0, 0, 0, 0)
    img = Image.new("RGBA", (w, h), bg_rgba)
    draw = ImageDraw.Draw(img)

    motif_size = 470
    mx = 115
    my = (h - motif_size) / 2
    _draw_motif_pil(draw, mx, my, motif_size, pal)

    # Divisor vertical fino
    div_x = mx + motif_size + 78
    draw.line([(div_x, 155), (div_x, h - 155)], fill=_hex_rgba(pal["hairline"]), width=4)

    tx = div_x + 82
    font_title = ImageFont.truetype(FONT_SERIF_BOLD, 146)
    font_sub = ImageFont.truetype(FONT_SANS_REG, 40)

    draw.text((tx, 305), "Glosario del mundo", font=font_title, fill=_hex_rgba(pal["ink"]), anchor="lm")
    draw.text(
        (tx + 4, 435),
        "S O P A S   D E   L E T R A S   A N A L Ó G I C A S",
        font=font_sub,
        fill=_hex_rgba(pal["secondary"]),
        anchor="lm",
    )
    img.save(out_png, "PNG")

    if out_svg:
        els: list[str] = []
        if pal["bg"]:
            els.append(f'<rect x="0" y="0" width="{w}" height="{h}" fill="{pal["bg"]}" />')
        els.extend(_svg_motif_elements(mx, my, motif_size, pal))
        els.append(
            f'<line x1="{div_x}" y1="155" x2="{div_x}" y2="{h - 155}" '
            f'stroke="{pal["hairline"]}" stroke-width="4" />'
        )
        els.append(
            f'<text x="{tx}" y="352" font-family="Noto Serif, Georgia, serif" font-size="146" '
            f'font-weight="700" fill="{pal["ink"]}">Glosario del mundo</text>'
        )
        els.append(
            f'<text x="{tx + 4}" y="448" font-family="Noto Sans, Inter, sans-serif" font-size="38" '
            f'letter-spacing="10" fill="{pal["secondary"]}">SOPAS DE LETRAS ANALÓGICAS</text>'
        )
        out_svg.write_text(
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">\n'
            + "\n".join(els)
            + "\n</svg>\n",
            encoding="utf-8",
        )


def render_cuadrado(palette_name: str, out_png: Path, out_svg: Path | None = None) -> None:
    pal = THEMES[palette_name]
    size = 1200
    bg_rgba = _hex_rgba(pal["bg"]) if pal["bg"] else (0, 0, 0, 0)
    img = Image.new("RGBA", (size, size), bg_rgba)
    draw = ImageDraw.Draw(img)

    if pal.get("border"):
        m = 56
        draw.rounded_rectangle(
            [m, m, size - m, size - m],
            radius=32,
            outline=_hex_rgba(pal["border"]),
            width=4,
        )

    motif_size = 560
    mx = (size - motif_size) / 2
    my = 140
    _draw_motif_pil(draw, mx, my, motif_size, pal)

    draw.line([(size * 0.34, 765), (size * 0.66, 765)], fill=_hex_rgba(pal["hairline"]), width=3)

    font_title = ImageFont.truetype(FONT_SERIF_BOLD, 92)
    font_sub = ImageFont.truetype(FONT_SANS_REG, 27)
    draw.text((size / 2, 865), "Glosario del mundo", font=font_title, fill=_hex_rgba(pal["ink"]), anchor="mm")
    draw.text(
        (size / 2, 955),
        "S O P A S   D E   L E T R A S   A N A L Ó G I C A S",
        font=font_sub,
        fill=_hex_rgba(pal["secondary"]),
        anchor="mm",
    )
    img.save(out_png, "PNG")

    if out_svg:
        els: list[str] = []
        if pal["bg"]:
            els.append(f'<rect x="0" y="0" width="{size}" height="{size}" fill="{pal["bg"]}" />')
        els.extend(_svg_motif_elements(mx, my, motif_size, pal))
        els.append(
            f'<line x1="{size * 0.34:.0f}" y1="765" x2="{size * 0.66:.0f}" y2="765" '
            f'stroke="{pal["hairline"]}" stroke-width="3" />'
        )
        els.append(
            f'<text x="{size / 2:.0f}" y="896" text-anchor="middle" '
            f'font-family="Noto Serif, Georgia, serif" font-size="92" font-weight="700" '
            f'fill="{pal["ink"]}">Glosario del mundo</text>'
        )
        els.append(
            f'<text x="{size / 2:.0f}" y="965" text-anchor="middle" '
            f'font-family="Noto Sans, Inter, sans-serif" font-size="26" letter-spacing="7" '
            f'fill="{pal["secondary"]}">SOPAS DE LETRAS ANALÓGICAS</text>'
        )
        out_svg.write_text(
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">\n'
            + "\n".join(els)
            + "\n</svg>\n",
            encoding="utf-8",
        )


def render_logotipo_texto(palette_name: str, out_png: Path) -> None:
    pal = THEMES[palette_name]
    w, h = 2000, 520
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font_title = ImageFont.truetype(FONT_SERIF_BOLD, 168)
    font_sub = ImageFont.truetype(FONT_SANS_REG, 40)

    draw.text((w / 2, 215), "Glosario del mundo", font=font_title, fill=_hex_rgba(pal["ink"]), anchor="mm")
    if pal.get("pill"):
        draw.rounded_rectangle([w / 2 - 220, 326, w / 2 + 220, 344], radius=9, fill=_hex_rgba(pal["pill"]))
    draw.text(
        (w / 2, 412),
        "S O P A S   D E   L E T R A S   A N A L Ó G I C A S",
        font=font_sub,
        fill=_hex_rgba(pal["secondary"]),
        anchor="mm",
    )
    img.save(out_png, "PNG")


def render_favicons(out_dir: Path) -> None:
    """Favicon de alta legibilidad para pestañas de navegador y barra de navegación."""
    # Diseño de ícono compacto: tarjeta crema redondeada con rejilla 3x3 estilizada + cápsula "M"
    # y versión 5x5 fiel para tamaños >= 64 px.
    def make_tile_icon(px: int) -> Image.Image:
        img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        pad = max(1, int(px * 0.04))
        rad = max(4, int(px * 0.22))
        draw.rounded_rectangle(
            [pad, pad, px - pad - 1, px - pad - 1],
            radius=rad,
            fill=_hex_rgba("#FAF8F4"),
            outline=_hex_rgba("#D8D4CC"),
            width=max(1, int(px * 0.03)),
        )
        if px >= 120:
            inner_pad = px * 0.16
            _draw_motif_pil(draw, inner_pad, inner_pad, px - 2 * inner_pad, THEMES["fondo-crema"])
        else:
            # A tamaños pequeños (16–48 px), retícula minimalista 3x3 + barra inferior tipo MUNDO
            inner = px * 0.64
            x0 = (px - inner) / 2
            y0 = (px - inner) / 2
            step = inner / 3.0
            dot_r = max(1.2, step * 0.18)
            for r in range(2):
                for c in range(3):
                    cx = x0 + (c + 0.5) * step
                    cy = y0 + (r + 0.5) * step
                    draw.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=_hex_rgba("#A2A2AA"))
            # Cápsula inferior resaltada representando MUNDO
            py0 = y0 + 2 * step + step * 0.12
            py1 = y0 + 3 * step - step * 0.08
            draw.rounded_rectangle(
                [x0 + step * 0.06, py0, x0 + 3 * step - step * 0.06, py1],
                radius=(py1 - py0) / 2,
                fill=_hex_rgba("#1D1D1F"),
            )
        return img

    img_192 = make_tile_icon(192)
    img_180 = make_tile_icon(180)
    img_64 = make_tile_icon(64)
    img_32 = make_tile_icon(32)
    img_16 = make_tile_icon(16)

    img_192.save(out_dir / "favicon-192x192.png", "PNG")
    img_180.save(out_dir / "apple-touch-icon.png", "PNG")
    img_32.save(out_dir / "favicon-32x32.png", "PNG")
    img_64.save(
        out_dir / "favicon.ico",
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48)],
        append_images=[img_16, img_32],
    )

    # SVG nítido para <link rel="icon" type="image/svg+xml"> y barra de navegación
    favicon_svg = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect x="2" y="2" width="60" height="60" rx="14" ry="14" fill="#FAF8F4" stroke="#D8D4CC" stroke-width="2" />
  <g fill="#A2A2AA">
    <circle cx="19" cy="18" r="2.7" />
    <circle cx="32" cy="18" r="2.7" />
    <circle cx="45" cy="18" r="2.7" />
    <circle cx="19" cy="31" r="2.7" />
    <circle cx="32" cy="31" r="2.7" />
    <circle cx="45" cy="31" r="2.7" />
  </g>
  <rect x="12" y="40" width="40" height="11.5" rx="5.75" ry="5.75" fill="#E3DFD6" />
  <text x="32" y="48.4" text-anchor="middle" font-family="Noto Sans, Inter, sans-serif" font-size="8.2" font-weight="700" letter-spacing="1.2" fill="#1D1D1F">MUNDO</text>
</svg>
"""
    (out_dir / "favicon.svg").write_text(favicon_svg, encoding="utf-8")


def write_brand_readme() -> None:
    content = """# Kit de Marca — Glosario del mundo

Identidad visual inspirada en el minimalismo funcional (*elementary OS*) y la edición literaria analógica.

## Paleta de color

| Uso | Hex (Web/PNG) | CMYK (Imprenta sin ICC) |
|---|---|---|
| Tinta principal | `#1D1D1F` | `0 / 0 / 0 / 100` |
| Tinta secundaria | `#5C5C62` | `0 / 0 / 0 / 72` |
| Letras inactivas de rejilla | `#A6A6AE` | `0 / 0 / 0 / 35` |
| Cápsula resaltada (`MUNDO`) | `#E5E7EB` / `#E8E4DC` | `0 / 0 / 0 / 12` |
| Papel crema analógico | `#FAF8F4` | Papel ahuesado natural |

## Tipografía
- **Marca / Títulos:** `Noto Serif Bold`
- **Rejilla y subtítulos:** `Noto Sans Regular / Bold`

## Archivos incluidos en `brand/`

### Isotipo (solo símbolo 5×5)
- `isotipo-claro.png` / `.svg` — 1024×1024 transparente (para fondos claros)
- `isotipo-oscuro.png` / `.svg` — 1024×1024 transparente (para fondos oscuros)
- `isotipo-fondo-crema.png` — 1024×1024 sobre papel crema (avatares de Instagram, TikTok, Amazon Author)

### Imagotipo horizontal (símbolo + «Glosario del mundo»)
- `imagotipo-horizontal-claro.png` / `.svg` — 2400×720 transparente
- `imagotipo-horizontal-oscuro.png` / `.svg` — 2400×720 transparente
- `imagotipo-horizontal-fondo-crema.png` — 2400×720 sobre papel crema (portadas, banners, dossier)

### Imagotipo cuadrado / apilado
- `imagotipo-cuadrado-claro.png` / `.svg` — 1200×1200 transparente
- `imagotipo-cuadrado-oscuro.png` / `.svg` — 1200×1200 transparente
- `imagotipo-cuadrado-fondo-crema.png` — 1200×1200 sobre papel crema

### Logotipo (solo texto) y sellos monocromos
- `logotipo-texto-claro.png` / `logotipo-texto-oscuro.png` — 2000×520 transparente
- `monocromo-negro.png` / `monocromo-blanco.png` — 1200×1200 a 1 sola tinta (sellos, grabado, foil, serigrafía)

### Web y navegador
- `favicon.svg`, `favicon.ico`, `favicon-32x32.png`, `favicon-192x192.png`, `apple-touch-icon.png`
"""
    (BRAND_DIR / "README.md").write_text(content, encoding="utf-8")


def main() -> None:
    BRAND_DIR.mkdir(parents=True, exist_ok=True)
    STATIC_BRAND_DIR.mkdir(parents=True, exist_ok=True)

    # Isotipos
    render_isotipo("claro", BRAND_DIR / "isotipo-claro.png", BRAND_DIR / "isotipo-claro.svg")
    render_isotipo("oscuro", BRAND_DIR / "isotipo-oscuro.png", BRAND_DIR / "isotipo-oscuro.svg")
    render_isotipo("fondo-crema", BRAND_DIR / "isotipo-fondo-crema.png")

    # Imagotipos horizontales
    render_horizontal("claro", BRAND_DIR / "imagotipo-horizontal-claro.png", BRAND_DIR / "imagotipo-horizontal-claro.svg")
    render_horizontal("oscuro", BRAND_DIR / "imagotipo-horizontal-oscuro.png", BRAND_DIR / "imagotipo-horizontal-oscuro.svg")
    render_horizontal("fondo-crema", BRAND_DIR / "imagotipo-horizontal-fondo-crema.png")

    # Imagotipos cuadrados / apilados
    render_cuadrado("claro", BRAND_DIR / "imagotipo-cuadrado-claro.png", BRAND_DIR / "imagotipo-cuadrado-claro.svg")
    render_cuadrado("oscuro", BRAND_DIR / "imagotipo-cuadrado-oscuro.png", BRAND_DIR / "imagotipo-cuadrado-oscuro.svg")
    render_cuadrado("fondo-crema", BRAND_DIR / "imagotipo-cuadrado-fondo-crema.png")

    # Logotipos solo texto
    render_logotipo_texto("claro", BRAND_DIR / "logotipo-texto-claro.png")
    render_logotipo_texto("oscuro", BRAND_DIR / "logotipo-texto-oscuro.png")

    # Monocromos 1 tinta (sello / foil / serigrafía)
    render_cuadrado("mono-negro", BRAND_DIR / "monocromo-negro.png")
    render_cuadrado("mono-blanco", BRAND_DIR / "monocromo-blanco.png")

    # Favicons
    render_favicons(BRAND_DIR)
    write_brand_readme()

    # Copiar activos web a static/brand/
    for fname in (
        "favicon.svg",
        "favicon.ico",
        "favicon-32x32.png",
        "favicon-192x192.png",
        "apple-touch-icon.png",
        "isotipo-claro.svg",
        "imagotipo-horizontal-claro.svg",
    ):
        shutil.copy2(BRAND_DIR / fname, STATIC_BRAND_DIR / fname)

    print(f"Kit de marca generado en {BRAND_DIR} ({len(list(BRAND_DIR.iterdir()))} archivos).")


if __name__ == "__main__":
    main()
