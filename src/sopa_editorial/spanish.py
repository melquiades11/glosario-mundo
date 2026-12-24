"""Utilidades lingüísticas para sopas de letras en español.

Regla editorial:
- En la lista impresa se conserva la ortografía original (con tildes y diéresis).
- En la rejilla se eliminan tildes/diéresis, pero se conserva siempre la Ñ.
"""

from __future__ import annotations

import re
import unicodedata

SPANISH_ALPHABET = "ABCDEFGHIJKLMNÑOPQRSTUVWXYZ"

# Frecuencias aproximadas del español (en pesos relativos) para relleno natural
# Evita sobre-representar letras raras como K, W o X y mantiene una presencia natural de Ñ.
SPANISH_FILLER_WEIGHTS: list[tuple[str, float]] = [
    ("A", 12.5),
    ("B", 1.5),
    ("C", 4.5),
    ("D", 5.5),
    ("E", 13.5),
    ("F", 0.8),
    ("G", 1.2),
    ("H", 0.9),
    ("I", 6.2),
    ("J", 0.5),
    ("L", 5.0),
    ("M", 3.1),
    ("N", 6.7),
    ("Ñ", 0.6),
    ("O", 8.7),
    ("P", 2.5),
    ("Q", 0.8),
    ("R", 6.8),
    ("S", 7.9),
    ("T", 4.6),
    ("U", 3.9),
    ("V", 1.0),
    ("X", 0.2),
    ("Y", 0.9),
    ("Z", 0.5),
]

_VALID_GRID_RE = re.compile(r"^[A-ZÑ]+$")

_ACCENT_MAP = str.maketrans(
    {
        "á": "a",
        "à": "a",
        "ä": "a",
        "â": "a",
        "é": "e",
        "è": "e",
        "ë": "e",
        "ê": "e",
        "í": "i",
        "ì": "i",
        "ï": "i",
        "î": "i",
        "ó": "o",
        "ò": "o",
        "ö": "o",
        "ô": "o",
        "ú": "u",
        "ù": "u",
        "ü": "u",
        "û": "u",
        "Á": "A",
        "À": "A",
        "Ä": "A",
        "Â": "A",
        "É": "E",
        "È": "E",
        "Ë": "E",
        "Ê": "E",
        "Í": "I",
        "Ì": "I",
        "Ï": "I",
        "Î": "I",
        "Ó": "O",
        "Ò": "O",
        "Ö": "O",
        "Ô": "O",
        "Ú": "U",
        "Ù": "U",
        "Ü": "U",
        "Û": "U",
    }
)


def clean_display_word(word: str) -> str:
    """Normaliza espacios y forma Unicode NFC para mostrar en la lista impresa."""
    return unicodedata.normalize("NFC", word.strip())


def normalize_for_grid(word: str) -> str:
    """Convierte una palabra al formato de rejilla: mayúsculas, sin tildes, conservando Ñ."""
    cleaned = clean_display_word(word)
    translated = cleaned.translate(_ACCENT_MAP)
    return translated.upper()


def is_valid_grid_word(grid_word: str, min_len: int = 3, max_len: int = 15) -> bool:
    """Verifica que solo tenga letras españolas válidas (A-Z y Ñ) y longitud permitida."""
    if not (min_len <= len(grid_word) <= max_len):
        return False
    return bool(_VALID_GRID_RE.match(grid_word))


def slugify(text: str) -> str:
    """Crea un slug seguro para rutas de archivo y carpetas."""
    normalized = normalize_for_grid(text).replace("Ñ", "N").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    return slug or "sin-titulo"


def spanish_sort_key(word: str) -> tuple[str, str]:
    """Orden alfabético español amigable para listas impresas."""
    base = normalize_for_grid(word).replace("Ñ", "N~")
    return (base, clean_display_word(word).lower())
