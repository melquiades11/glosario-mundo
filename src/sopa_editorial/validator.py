"""Validación determinística de listas y números completos (Nivel 1: Código)."""

from __future__ import annotations

from collections import defaultdict

from .models import Issue, ListApprovalStatus, ValidationAlert, WordList
from .spanish import clean_display_word, is_valid_grid_word, normalize_for_grid


MAX_TITLE_CHARS = 32


def validate_word_list(
    word_list: WordList,
    theme_index: int,
    grid_size: int = 15,
    words_per_list: int = 20,
    words_per_puzzle: int = 15,
) -> list[ValidationAlert]:
    alerts: list[ValidationAlert] = []
    if len(word_list.title.strip()) > MAX_TITLE_CHARS:
        alerts.append(
            ValidationAlert(
                level="warning",
                code="title_too_long",
                message=(
                    f"El título '{word_list.title}' tiene {len(word_list.title.strip())} caracteres "
                    f"(recomendado <= {MAX_TITLE_CHARS} para ocupar siempre una sola línea)."
                ),
                theme_index=theme_index,
                list_index=word_list.index,
            )
        )
    seen: dict[str, str] = {}
    valid_words: list[tuple[str, str]] = []

    for raw in word_list.words:
        display = clean_display_word(raw)
        if not display:
            continue
        grid_word = normalize_for_grid(display)
        if not is_valid_grid_word(grid_word, min_len=3, max_len=grid_size):
            reason = (
                f"excede {grid_size} letras"
                if len(grid_word) > grid_size
                else "contiene espacios, números o caracteres no permitidos (o menos de 3 letras)"
            )
            alerts.append(
                ValidationAlert(
                    level="error",
                    code="invalid_word",
                    message=f"'{display}' ({grid_word}): {reason}.",
                    theme_index=theme_index,
                    list_index=word_list.index,
                    word=display,
                )
            )
            continue

        if grid_word in seen:
            alerts.append(
                ValidationAlert(
                    level="warning",
                    code="duplicate_in_list",
                    message=f"'{display}' repite la misma forma en rejilla que '{seen[grid_word]}'.",
                    theme_index=theme_index,
                    list_index=word_list.index,
                    word=display,
                )
            )
            continue

        seen[grid_word] = display
        valid_words.append((display, grid_word))

    if len(valid_words) < words_per_puzzle:
        alerts.append(
            ValidationAlert(
                level="error",
                code="insufficient_words",
                message=(
                    f"Solo hay {len(valid_words)} palabras válidas; "
                    f"se necesitan al menos {words_per_puzzle} para armar la sopa."
                ),
                theme_index=theme_index,
                list_index=word_list.index,
            )
        )
    elif len(valid_words) < words_per_list:
        alerts.append(
            ValidationAlert(
                level="warning",
                code="low_reserve",
                message=(
                    f"Tiene {len(valid_words)}/{words_per_list} palabras válidas "
                    f"(margen de reserva reducido)."
                ),
                theme_index=theme_index,
                list_index=word_list.index,
            )
        )

    # Detectar subcadenas dentro de la misma lista (aviso suave, el motor las gestiona con la reserva)
    for idx_a, (disp_a, grid_a) in enumerate(valid_words):
        for idx_b, (disp_b, grid_b) in enumerate(valid_words):
            if idx_a != idx_b and grid_a in grid_b:
                alerts.append(
                    ValidationAlert(
                        level="warning",
                        code="substring_overlap",
                        message=(
                            f"'{disp_a}' está contenida dentro de '{disp_b}'; "
                            "el generador evitará colocar ambas simultáneamente."
                        ),
                        theme_index=theme_index,
                        list_index=word_list.index,
                        word=disp_a,
                    )
                )
                break

    # Validar palabra secreta (opcional; por defecto vacía)
    sw_disp = clean_display_word(word_list.secret_word) if word_list.secret_word else ""
    if sw_disp:
        sw_grid = normalize_for_grid(sw_disp)
        if not is_valid_grid_word(sw_grid, min_len=3, max_len=grid_size):
            alerts.append(
                ValidationAlert(
                    level="error",
                    code="invalid_secret_word",
                    message=(
                        f"Palabra secreta '{sw_disp}' ({sw_grid}) inválida: "
                        f"debe tener entre 3 y {grid_size} letras en español (sin espacios ni números)."
                    ),
                    theme_index=theme_index,
                    list_index=word_list.index,
                    word=sw_disp,
                )
            )
        else:
            visible_without_secret = [(d, g) for d, g in valid_words if g != sw_grid]
            if len(visible_without_secret) < words_per_puzzle:
                alerts.append(
                    ValidationAlert(
                        level="error",
                        code="insufficient_words_with_secret",
                        message=(
                            f"Al reservar '{sw_disp}' como palabra secreta quedan solo "
                            f"{len(visible_without_secret)} palabras visibles; se requieren {words_per_puzzle}."
                        ),
                        theme_index=theme_index,
                        list_index=word_list.index,
                        word=sw_disp,
                    )
                )
            for disp_w, grid_w in visible_without_secret:
                if sw_grid in grid_w or grid_w in sw_grid:
                    alerts.append(
                        ValidationAlert(
                            level="warning",
                            code="secret_substring_overlap",
                            message=(
                                f"La palabra secreta '{sw_disp}' coincide como subcadena con '{disp_w}'; "
                                "el motor evitará incluir esa palabra si hay reserva disponible."
                            ),
                            theme_index=theme_index,
                            list_index=word_list.index,
                            word=sw_disp,
                        )
                    )
                    break

    return alerts


def validate_issue(issue: Issue) -> dict:
    """Valida todas las listas del número y detecta repeticiones globales."""
    alerts: list[ValidationAlert] = []
    global_occurrences: dict[str, list[tuple[int, int, str]]] = defaultdict(list)

    total_lists = 0
    approved_lists = 0
    ready_lists = 0

    for theme in issue.themes:
        if len(theme.title.strip()) > MAX_TITLE_CHARS:
            alerts.append(
                ValidationAlert(
                    level="warning",
                    code="theme_title_too_long",
                    message=(
                        f"El título de sección '{theme.title}' tiene {len(theme.title.strip())} caracteres "
                        f"(recomendado <= {MAX_TITLE_CHARS} para no encimarse en el índice)."
                    ),
                    theme_index=theme.index,
                    list_index=None,
                )
            )
        for wl in theme.lists:
            total_lists += 1
            if wl.status == ListApprovalStatus.APROBADA:
                approved_lists += 1

            list_alerts = validate_word_list(
                wl,
                theme_index=theme.index,
                grid_size=issue.specs.grid_size,
                words_per_list=issue.specs.words_per_list,
                words_per_puzzle=issue.specs.words_per_puzzle,
            )
            alerts.extend(list_alerts)

            has_error = any(a.level == "error" for a in list_alerts)
            if not has_error:
                ready_lists += 1

            seen_here: set[str] = set()
            for raw in wl.words:
                disp = clean_display_word(raw)
                gw = normalize_for_grid(disp)
                if is_valid_grid_word(gw, max_len=issue.specs.grid_size) and gw not in seen_here:
                    seen_here.add(gw)
                    global_occurrences[gw].append((theme.index, wl.index, disp))

    # Alertas por duplicados entre listas del mismo tema o del número
    cross_duplicates = []
    for gw, occs in global_occurrences.items():
        if len(occs) > 1:
            same_theme = len({t for t, _, _ in occs}) < len(occs)
            locations = ", ".join(f"T{t}-L{l:02d}" for t, l, _ in occs)
            cross_duplicates.append(
                {
                    "grid_word": gw,
                    "display_word": occs[0][2],
                    "count": len(occs),
                    "same_theme": same_theme,
                    "locations": locations,
                }
            )
            alerts.append(
                ValidationAlert(
                    level="warning",
                    code="duplicate_in_theme" if same_theme else "duplicate_in_issue",
                    message=f"'{occs[0][2]}' aparece en {len(occs)} listas ({locations}).",
                    theme_index=occs[0][0],
                    list_index=occs[0][1],
                    word=occs[0][2],
                )
            )

    errors_count = sum(1 for a in alerts if a.level == "error")
    warnings_count = sum(1 for a in alerts if a.level == "warning")

    return {
        "total_lists": total_lists,
        "approved_lists": approved_lists,
        "ready_lists": ready_lists,
        "errors_count": errors_count,
        "warnings_count": warnings_count,
        "cross_duplicates": sorted(cross_duplicates, key=lambda d: (-d["count"], d["grid_word"])),
        "alerts": [a.model_dump() for a in alerts],
    }
