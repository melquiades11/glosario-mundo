"""Verificador de preprensa (CMYK, resolución >= 250/300 DPI, sin perfiles ICC)."""

from __future__ import annotations

import base64
import re
import zlib
from pathlib import Path

from PIL import Image


def check_image_prepress(image_path: Path, min_dpi: int = 250, ideal_dpi: int = 300) -> dict:
    """Audita una imagen raster según lineamientos de imprenta (CMYK, DPI, sin ICC)."""
    issues: list[dict] = []
    with Image.open(image_path) as img:
        mode = img.mode
        dpi = img.info.get("dpi")
        has_icc = "icc_profile" in img.info and bool(img.info.get("icc_profile"))

        if mode != "CMYK":
            issues.append(
                {
                    "level": "error",
                    "code": "not_cmyk",
                    "message": f"Modo de color '{mode}': debe ser CMYK (no RGB).",
                }
            )

        if dpi:
            dpi_x, dpi_y = float(dpi[0]), float(dpi[1])
            low_dpi = min(dpi_x, dpi_y)
            if low_dpi < min_dpi:
                issues.append(
                    {
                        "level": "error",
                        "code": "low_dpi",
                        "message": f"Resolución {low_dpi:.0f} DPI: el mínimo exigido es {min_dpi} DPI.",
                    }
                )
            elif low_dpi < ideal_dpi:
                issues.append(
                    {
                        "level": "warning",
                        "code": "suboptimal_dpi",
                        "message": f"Resolución {low_dpi:.0f} DPI: válida (>= {min_dpi}), ideal {ideal_dpi} DPI.",
                    }
                )
        else:
            issues.append(
                {
                    "level": "warning",
                    "code": "missing_dpi",
                    "message": "Metadato DPI ausente; confirmar resolución efectiva de 300 DPI en Affinity Publisher.",
                }
            )

        if has_icc:
            issues.append(
                {
                    "level": "error",
                    "code": "icc_profile_present",
                    "message": "Contiene perfil ICC incrustado; debe exportarse sin perfiles ICC.",
                }
            )

        return {
            "path": str(image_path),
            "mode": mode,
            "size_px": list(img.size),
            "dpi": list(dpi) if dpi else None,
            "has_icc_profile": has_icc,
            "ok": not any(i["level"] == "error" for i in issues),
            "issues": issues,
        }


def inspect_pdf_prepress(pdf_path: Path) -> dict:
    """Audita flujos PDF (descomprimiendo FlateDecode): DeviceCMYK, 0 RGB, sin ICC, TrimBox/BleedBox."""
    raw = pdf_path.read_bytes()
    has_icc = b"/ICCBased" in raw or b"/OutputIntents" in raw
    has_trimbox = b"/TrimBox" in raw
    has_bleedbox = b"/BleedBox" in raw

    # Extraer y descomprimir flujos de contenido (ASCII85+Flate o Flate directo)
    decoded_chunks: list[bytes] = [raw]
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", raw, flags=re.DOTALL):
        chunk = match.group(1).strip()
        decoded = None
        if chunk.endswith(b"~>"):
            try:
                decoded = zlib.decompress(base64.a85decode(chunk[:-2]))
            except Exception:
                decoded = None
        if decoded is None:
            try:
                decoded = zlib.decompress(chunk)
            except Exception:
                decoded = chunk
        decoded_chunks.append(decoded)

    combined = b"\n".join(decoded_chunks)
    has_cmyk = bool(
        re.search(rb"(?:^|\s)[0-9.]+\s+[0-9.]+\s+[0-9.]+\s+[0-9.]+\s+[kK](?:\s|$)", combined)
        or b"/DeviceCMYK" in combined
    )
    has_rgb = bool(
        re.search(rb"(?:^|\s)[0-9.]+\s+[0-9.]+\s+[0-9.]+\s+(?:rg|RG)(?:\s|$)", combined)
    )
    return {
        "path": str(pdf_path),
        "has_device_cmyk": has_cmyk,
        "has_rgb_operators": has_rgb,
        "has_icc_profile": has_icc,
        "has_trimbox": has_trimbox,
        "has_bleedbox": has_bleedbox,
        "ok": has_cmyk and not has_rgb and not has_icc,
    }
