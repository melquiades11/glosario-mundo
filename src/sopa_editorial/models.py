"""Modelos de datos para números (issues), temas, listas y sopas generadas."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class IssueStatus(str, Enum):
    BORRADOR = "borrador"
    CURACION = "curacion"
    VISTO_BUENO = "visto_bueno"
    EN_FORMACION = "en_formacion"
    PUBLICADO = "publicado"
    ARCHIVADO = "archivado"


class ListApprovalStatus(str, Enum):
    PENDIENTE = "pendiente"
    BORRADOR = "borrador"
    REVISION = "revision"
    APROBADA = "aprobada"


class DifficultyLevel(str, Enum):
    SUAVE = "suave"
    NATURAL = "natural"
    ATENTA = "atenta"
    LABERINTO = "laberinto"
    PROGRESIVA = "progresiva"


class IssueLinks(BaseModel):
    amazon: str = ""
    tiktok_shop: str = ""
    website: str = ""
    other: str = ""


# Presets oficiales de formato físico (en mm):
# - A5: 148.0 x 210.0 mm (estándar internacional)
# - MEDIA_CARTA: 139.7 x 215.9 mm (5.5 x 8.5 in, estándar en México)
PAGE_SIZE_PRESETS: dict[str, dict] = {
    "A5": {
        "code": "A5",
        "slug": "a5",
        "label": "A5 (148 × 210 mm)",
        "width_mm": 148.0,
        "height_mm": 210.0,
        "grid_mm": 112.0,
        "solution_mm": 56.0,
    },
    "MEDIA_CARTA": {
        "code": "MEDIA_CARTA",
        "slug": "media-carta",
        "label": "Media Carta (139.7 × 215.9 mm)",
        "width_mm": 139.7,
        "height_mm": 215.9,
        "grid_mm": 108.0,
        "solution_mm": 52.0,
    },
}


def resolve_page_preset(format_key: str) -> dict:
    norm = format_key.strip().upper().replace("-", "_").replace(" ", "_")
    if norm in ("A5",):
        return PAGE_SIZE_PRESETS["A5"]
    if norm in ("MEDIA_CARTA", "MEDIACARTA", "HALF_LETTER", "HALFLETTER"):
        return PAGE_SIZE_PRESETS["MEDIA_CARTA"]
    raise ValueError(f"Formato no soportado: '{format_key}'. Usa 'A5' o 'MEDIA_CARTA'.")


def issue_with_page_format(issue: "Issue", format_key: str) -> "Issue":
    """Devuelve una copia del número ajustada al formato físico indicado sin mutar el original."""
    preset = resolve_page_preset(format_key)
    copy = issue.model_copy(deep=True)
    copy.specs.page_size = preset["code"]
    copy.specs.page_width_mm = preset["width_mm"]
    copy.specs.page_height_mm = preset["height_mm"]
    return copy


class IssueSpecs(BaseModel):
    page_size: str = "A5"
    page_width_mm: float = 148.0
    page_height_mm: float = 210.0
    bleed_mm: float = 3.0            # Rebase exterior (3 a 5 mm)
    safety_margin_mm: float = 5.0    # Margen de seguridad interno mínimo (3 a 5 mm)
    include_crop_marks: bool = True  # Guías de corte en PDF de impresión
    color_mode: str = "CMYK"         # DeviceCMYK puro (no RGB)
    target_dpi: int = 300            # Mínimo 250 DPI, ideal 300 DPI para imágenes
    embed_icc_profile: bool = False  # Sin perfiles ICC
    overprint_black_text: bool = False  # Control explícito de sobreimpresión (overprint)
    grid_size: int = 15
    words_per_list: int = 20
    words_per_puzzle: int = 15
    themes_count: int = 8
    puzzles_per_theme: int = 10
    dotted_pages_count: int = 9
    difficulty: DifficultyLevel = DifficultyLevel.NATURAL
    allow_diagonals: bool = True
    allow_backwards: bool = True
    seed: int = 1001
    accent_color: str = "#333333"


class WordList(BaseModel):
    index: int = Field(..., ge=1, le=20)
    title: str = ""
    subtitle: str = ""
    words: list[str] = Field(default_factory=list)
    secret_word: str = ""
    status: ListApprovalStatus = ListApprovalStatus.PENDIENTE
    reviewer_note: str = ""
    seed: Optional[int] = None


class Theme(BaseModel):
    index: int = Field(..., ge=1, le=20)
    title: str = ""
    sensory_brief: str = ""
    epigraph: str = ""
    epigraph_author: str = ""
    accent_color: str = ""
    lists: list[WordList] = Field(default_factory=list)


class IssueAnecdote(BaseModel):
    enabled: bool = True
    title: str = ""
    body: str = ""
    max_pages: int = Field(default=3, ge=1, le=3)


class Issue(BaseModel):
    id: str
    number: int = 1
    title: str
    subtitle: str = "Ochenta sopas de letras para ir con calma"
    tagline: str = "Para resolverse despacio, con lápiz y café."
    status: IssueStatus = IssueStatus.BORRADOR
    edition_date: str = ""
    isbn: str = ""
    sku: str = ""
    price: str = ""
    links: IssueLinks = Field(default_factory=IssueLinks)
    notes: str = ""
    specs: IssueSpecs = Field(default_factory=IssueSpecs)
    anecdote: IssueAnecdote = Field(default_factory=IssueAnecdote)
    themes: list[Theme] = Field(default_factory=list)
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def touch(self) -> None:
        self.updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")


class WordPlacement(BaseModel):
    display_word: str
    grid_word: str
    row: int
    col: int
    end_row: int
    end_col: int
    dr: int
    dc: int
    direction: str


class ReserveWord(BaseModel):
    display_word: str
    grid_word: str
    reason: str = "reserva"


class DecoyStats(BaseModel):
    prefix3: int = 0
    prefix4: int = 0
    near_matches: int = 0


class GeneratedPuzzle(BaseModel):
    global_index: int
    theme_index: int
    list_index: int
    theme_title: str
    puzzle_title: str
    puzzle_subtitle: str = ""
    grid_size: int
    seed: int
    difficulty: str = "natural"
    grid: list[list[str]]
    placements: list[WordPlacement]
    secret_placement: Optional[WordPlacement] = None
    reserve_words: list[ReserveWord] = Field(default_factory=list)
    intersections: int = 0
    decoy_stats: DecoyStats = Field(default_factory=DecoyStats)


class GeneratedIssueBundle(BaseModel):
    issue_id: str
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    grid_size: int = 15
    words_per_puzzle: int = 15
    puzzles: list[GeneratedPuzzle] = Field(default_factory=list)


class ValidationAlert(BaseModel):
    level: str  # "error" | "warning"
    code: str
    message: str
    theme_index: Optional[int] = None
    list_index: Optional[int] = None
    word: Optional[str] = None


def create_empty_issue(
    issue_id: str,
    number: int,
    title: str,
    subtitle: str = "Ochenta sopas de letras para ir con calma",
    themes_titles: Optional[list[str]] = None,
) -> Issue:
    """Crea un número nuevo pre-estructurado con 8 temas y 10 listas por tema."""
    specs = IssueSpecs(seed=number * 1000 + 1)
    themes: list[Theme] = []
    for t_idx in range(1, specs.themes_count + 1):
        t_title = (
            themes_titles[t_idx - 1]
            if themes_titles and t_idx - 1 < len(themes_titles)
            else f"Tema {t_idx}"
        )
        word_lists = [
            WordList(index=l_idx, title=f"{t_title} — Lista {l_idx:02d}")
            for l_idx in range(1, specs.puzzles_per_theme + 1)
        ]
        themes.append(Theme(index=t_idx, title=t_title, lists=word_lists))
    return Issue(
        id=issue_id,
        number=number,
        title=title,
        subtitle=subtitle,
        specs=specs,
        themes=themes,
    )
