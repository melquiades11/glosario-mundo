"""Flujo de curación en 3 niveles: prompts para modelo grande, modelo pequeño e importación."""

from __future__ import annotations

import json
from typing import Any

from .models import Issue, ListApprovalStatus, Theme
from .spanish import clean_display_word
from .validator import validate_issue


def build_large_model_prompt(issue: Issue, theme: Theme) -> str:
    """Nivel 3 (Modelo grande): curación literaria tipo 'Glosario del mundo'."""
    already_used = sorted(
        {
            clean_display_word(w).lower()
            for t in issue.themes
            if t.index != theme.index
            for wl in t.lists
            for w in wl.words
            if clean_display_word(w)
        }
    )
    avoid_snippet = ""
    if already_used:
        sample = ", ".join(already_used[:60])
        avoid_snippet = (
            f"\n- Evita repetir palabras ya usadas en otros temas del número (ejemplos: {sample})."
        )

    return f"""Eres el editor literario de una revista analógica de sopas de letras pensada para resolverse despacio mientras se toma café.

REFERENCIA CONCEPTUAL:
Cada lista de palabras debe funcionar como un pequeño «glosario del mundo» alrededor de una experiencia sensorial. Inspírate en la poesía, el ensayo, la observación cotidiana y las descripciones literarias precisas. Busca vocabulario evocador, táctil, sonoro, olfativo o luminoso — evita listas escolares obvias o enciclopédicas.

CONTEXTO DEL NÚMERO:
- Revista: {issue.title} (Nº {issue.number:02d})
- Tema {theme.index:02d} de {issue.specs.themes_count}: "{theme.title}"
- Intención sensorial: {theme.sensory_brief or "Explora 10 facetas sensoriales distintas de este tema."}

TAREA:
Genera exactamente {issue.specs.puzzles_per_theme} listas distintas para este tema, y exactamente {issue.specs.words_per_list} palabras por lista:
- Las primeras {issue.specs.words_per_puzzle} palabras deben ser las principales (más representativas y evocadoras).
- Las últimas {issue.specs.words_per_list - issue.specs.words_per_puzzle} palabras actúan como reserva de igual calidad estética por si el algoritmo de la rejilla 15×15 necesita sustituir alguna.

REGLAS ESTRICTAS DE FORMATO Y ESPAÑOL:
- Solo palabras simples (UNA sola palabra, sin espacios ni guiones).
- Longitud entre 4 y {issue.specs.grid_size} letras (idealmente entre 5 y 12 letras).
- Escribe cada palabra con su ortografía correcta en español (con tildes y ñ cuando corresponda; el motor retirará las tildes en la rejilla y conservará la ñ).
- No repitas palabras entre las {issue.specs.puzzles_per_theme} listas de este tema.
- Evita pares donde una palabra esté contenida literalmente dentro de otra en la misma lista (ej. "mar" y "marea").
- Títulos de sopa breves (máximo 32 caracteres) para que siempre ocupen una sola línea en Media Carta y A5.{avoid_snippet}

Incluye también un breve epígrafe original (1–2 frases con tono ensayístico/poético) para la portada de esta sección.

RESPONDE ÚNICAMENTE CON JSON VÁLIDO con esta estructura exacta:
{{
  "theme_index": {theme.index},
  "epigraph": "Breve epígrafe sensorial para la portada de sección.",
  "lists": [
    {{
      "index": 1,
      "title": "Título breve y evocador de la sopa",
      "subtitle": "Micro-nota sensorial opcional (máx. 8 palabras)",
      "words": ["palabra1", "palabra2", "... hasta 20 palabras"]
    }}
  ]
}}
"""


def build_small_model_prompt(issue: Issue, theme_index: int | None = None) -> str:
    """Nivel 2 (Modelo pequeño): limpieza, desduplicación y ajuste de restricciones."""
    report = validate_issue(issue)
    relevant_alerts = [
        a
        for a in report["alerts"]
        if theme_index is None or a.get("theme_index") == theme_index
    ]
    alerts_json = json.dumps(relevant_alerts[:60], ensure_ascii=False, indent=2)

    scope = (
        f"Tema {theme_index:02d}" if theme_index is not None else f"Número completo ({issue.id})"
    )
    return f"""Eres un corrector técnico de listas léxicas (Nivel 2 — limpieza y normalización).

ALCANCE: {scope}
REGLAS:
- Cada lista debe tener exactamente {issue.specs.words_per_list} palabras simples en español (sin espacios ni guiones).
- Longitud permitida: 4 a {issue.specs.grid_size} letras.
- Mantén tildes y ñ en la ortografía de salida.
- Sustituye únicamente las palabras señaladas en las alertas (duplicadas, demasiado largas, inválidas o subcadenas) por sinónimos o términos afines que conserven el tono poético/sensorial de la lista original.

ALERTAS DETECTADAS POR EL VALIDADOR:
{alerts_json}

Devuelve un JSON con las listas corregidas usando el formato:
{{
  "updates": [
    {{
      "theme_index": 1,
      "list_index": 1,
      "words": ["... 20 palabras limpias ..."]
    }}
  ]
}}
"""


def apply_imported_theme_json(issue: Issue, theme_index: int, payload: dict[str, Any]) -> int:
    """Importa JSON generado por un modelo grande en un tema específico."""
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if theme is None:
        raise ValueError(f"No existe el tema {theme_index} en {issue.id}.")

    if isinstance(payload.get("epigraph"), str) and payload["epigraph"].strip():
        theme.epigraph = payload["epigraph"].strip()

    incoming_lists = payload.get("lists", [])
    if not isinstance(incoming_lists, list) or not incoming_lists:
        raise ValueError("El JSON debe incluir una clave 'lists' con al menos una lista.")

    updated_count = 0
    for idx_pos, item in enumerate(incoming_lists):
        target_idx = int(item.get("index", idx_pos + 1))
        wl = next((l for l in theme.lists if l.index == target_idx), None)
        if wl is None:
            continue
        if isinstance(item.get("title"), str) and item["title"].strip():
            wl.title = item["title"].strip()
        if isinstance(item.get("subtitle"), str):
            wl.subtitle = item["subtitle"].strip()
        raw_words = item.get("words", [])
        if isinstance(raw_words, list):
            wl.words = [clean_display_word(str(w)) for w in raw_words if clean_display_word(str(w))]
            if wl.status == ListApprovalStatus.PENDIENTE and wl.words:
                wl.status = ListApprovalStatus.BORRADOR
            updated_count += 1

    return updated_count


def apply_small_model_updates(issue: Issue, payload: dict[str, Any]) -> int:
    """Aplica parches de limpieza del modelo pequeño (clave 'updates')."""
    updates = payload.get("updates", [])
    if not isinstance(updates, list):
        raise ValueError("El JSON debe incluir una clave 'updates'.")
    count = 0
    for upd in updates:
        t_idx = int(upd["theme_index"])
        l_idx = int(upd["list_index"])
        theme = next((t for t in issue.themes if t.index == t_idx), None)
        if not theme:
            continue
        wl = next((l for l in theme.lists if l.index == l_idx), None)
        if not wl:
            continue
        if isinstance(upd.get("words"), list):
            wl.words = [clean_display_word(str(w)) for w in upd["words"] if clean_display_word(str(w))]
            count += 1
    return count
