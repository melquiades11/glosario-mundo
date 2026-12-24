"""Motor determinístico de sopas de letras 15x15 en español (Nivel 1: Código).

Características clave:
- Alfabeto español con Ñ y sin tildes en la rejilla (conservando la ortografía en la lista).
- Recibe hasta 20 palabras curadas y elige las mejores 15 que encajen con buenos cruces,
  usando las 5 palabras restantes como margen/reserva inteligente.
- Evita colocar palabras que sean subcadenas exactas de otra palabra colocada.
- Rellena los huecos con frecuencias naturales del español y evita duplicados accidentales.
- 100% reproducible mediante semilla (`seed`).
"""

from __future__ import annotations

import random
from typing import Optional

from .models import (
    GeneratedIssueBundle,
    GeneratedPuzzle,
    Issue,
    ReserveWord,
    Theme,
    WordList,
    WordPlacement,
)
from .spanish import (
    SPANISH_FILLER_WEIGHTS,
    clean_display_word,
    is_valid_grid_word,
    normalize_for_grid,
    spanish_sort_key,
)

# 8 direcciones con nombres claros
DIRECTIONS_ALL: list[tuple[str, int, int]] = [
    ("E", 0, 1),
    ("SE", 1, 1),
    ("S", 1, 0),
    ("SW", 1, -1),
    ("W", 0, -1),
    ("NW", -1, -1),
    ("N", -1, 0),
    ("NE", -1, 1),
]

DIRECTIONS_FORWARD_ONLY: list[tuple[str, int, int]] = [
    ("E", 0, 1),
    ("SE", 1, 1),
    ("S", 1, 0),
    ("NE", -1, 1),
]


def _get_allowed_directions(
    allow_diagonals: bool = True, allow_backwards: bool = True
) -> list[tuple[str, int, int]]:
    base = DIRECTIONS_ALL if allow_backwards else DIRECTIONS_FORWARD_ONLY
    if not allow_diagonals:
        return [d for d in base if d[1] == 0 or d[2] == 0]
    return base


def _prepare_word_pool(
    words: list[str], grid_size: int
) -> tuple[list[tuple[str, str]], list[ReserveWord]]:
    """Separa palabras válidas únicas de las inválidas o repetidas."""
    valid: list[tuple[str, str]] = []
    rejected: list[ReserveWord] = []
    seen: set[str] = set()

    for raw in words:
        display = clean_display_word(raw)
        if not display:
            continue
        grid_word = normalize_for_grid(display)
        if not is_valid_grid_word(grid_word, min_len=3, max_len=grid_size):
            rejected.append(
                ReserveWord(display_word=display, grid_word=grid_word, reason="invalida")
            )
            continue
        if grid_word in seen:
            rejected.append(
                ReserveWord(display_word=display, grid_word=grid_word, reason="duplicada")
            )
            continue
        seen.add(grid_word)
        valid.append((display, grid_word))

    return valid, rejected


def _conflicts_with_substrings(
    candidate_gw: str, chosen: list[tuple[str, str]]
) -> bool:
    for _, existing_gw in chosen:
        if candidate_gw in existing_gw or existing_gw in candidate_gw:
            return True
    return False


def _find_best_placement(
    grid: list[list[str]],
    grid_word: str,
    directions: list[tuple[str, int, int]],
    direction_counts: dict[str, int],
    rng: random.Random,
) -> Optional[tuple[int, int, int, int, str, int]]:
    """Busca la mejor posición para `grid_word` priorizando cruces y balance direccional."""
    size = len(grid)
    wlen = len(grid_word)
    best_candidates: list[tuple[float, int, int, int, int, str, int]] = []

    for d_name, dr, dc in directions:
        r_start = 0 if dr >= 0 else wlen - 1
        r_end = size - wlen if dr > 0 else (size - 1 if dr == 0 else size - 1)
        if dr < 0:
            r_start = wlen - 1
            r_end = size - 1
        c_start = 0 if dc >= 0 else wlen - 1
        c_end = size - wlen if dc > 0 else (size - 1 if dc == 0 else size - 1)
        if dc < 0:
            c_start = wlen - 1
            c_end = size - 1

        dir_penalty = direction_counts.get(d_name, 0) * 1.4
        # Ligera preferencia por direcciones legibles hacia adelante para experiencia relajada
        readability_bonus = 0.6 if d_name in ("E", "S", "SE", "NE") else 0.0

        for r in range(r_start, r_end + 1):
            for c in range(c_start, c_end + 1):
                intersections = 0
                ok = True
                for i, ch in enumerate(grid_word):
                    nr = r + dr * i
                    nc = c + dc * i
                    cell = grid[nr][nc]
                    if cell != "" and cell != ch:
                        ok = False
                        break
                    if cell == ch:
                        intersections += 1
                if not ok:
                    continue

                # Evitar colocar una palabra 100% encima de letras ya existentes
                if intersections == wlen:
                    continue

                score = (
                    intersections * 4.5
                    - dir_penalty
                    + readability_bonus
                    + rng.uniform(0.0, 1.8)
                )
                best_candidates.append((score, r, c, dr, dc, d_name, intersections))

    if not best_candidates:
        return None

    best_candidates.sort(key=lambda item: item[0], reverse=True)
    # Elegir entre los 3 mejores para variedad orgánica sin perder calidad
    top_k = best_candidates[: min(3, len(best_candidates))]
    _, r, c, dr, dc, d_name, intersections = rng.choice(top_k)
    return (r, c, dr, dc, d_name, intersections)


def _count_occurrences_in_grid(
    grid: list[list[str]], grid_word: str, directions: list[tuple[str, int, int]]
) -> int:
    size = len(grid)
    wlen = len(grid_word)
    count = 0
    for _, dr, dc in directions:
        for r in range(size):
            end_r = r + dr * (wlen - 1)
            if not (0 <= end_r < size):
                continue
            for c in range(size):
                end_c = c + dc * (wlen - 1)
                if not (0 <= end_c < size):
                    continue
                if all(grid[r + dr * i][c + dc * i] == grid_word[i] for i in range(wlen)):
                    count += 1
    return count


def _fill_grid_and_clean_accidental_words(
    grid: list[list[str]],
    placed_mask: list[list[bool]],
    placements: list[WordPlacement],
    directions: list[tuple[str, int, int]],
    rng: random.Random,
) -> None:
    """Rellena celdas vacías con distribución española y corrige apariciones accidentales."""
    letters = [ch for ch, _ in SPANISH_FILLER_WEIGHTS]
    weights = [w for _, w in SPANISH_FILLER_WEIGHTS]
    size = len(grid)

    for r in range(size):
        for c in range(size):
            if grid[r][c] == "":
                grid[r][c] = rng.choices(letters, weights=weights, k=1)[0]

    # Verificar que ninguna palabra colocada aparezca accidentalmente una segunda vez
    placed_words = [p.grid_word for p in placements]
    for _ in range(12):
        fixed_any = False
        for gw in placed_words:
            if _count_occurrences_in_grid(grid, gw, directions) <= 1:
                continue
            # Localizar ocurrencias que toquen celdas de relleno y mutar una celda libre
            wlen = len(gw)
            for _, dr, dc in directions:
                for r in range(size):
                    end_r = r + dr * (wlen - 1)
                    if not (0 <= end_r < size):
                        continue
                    for c in range(size):
                        end_c = c + dc * (wlen - 1)
                        if not (0 <= end_c < size):
                            continue
                        if all(grid[r + dr * i][c + dc * i] == gw[i] for i in range(wlen)):
                            filler_cells = [
                                (r + dr * i, c + dc * i)
                                for i in range(wlen)
                                if not placed_mask[r + dr * i][c + dc * i]
                            ]
                            if filler_cells:
                                fr, fc = rng.choice(filler_cells)
                                old = grid[fr][fc]
                                new_ch = old
                                while new_ch == old:
                                    new_ch = rng.choices(letters, weights=weights, k=1)[0]
                                grid[fr][fc] = new_ch
                                fixed_any = True
        if not fixed_any:
            break


def generate_puzzle(
    word_list: WordList,
    theme: Theme,
    global_index: int,
    grid_size: int = 15,
    words_per_puzzle: int = 15,
    allow_diagonals: bool = True,
    allow_backwards: bool = True,
    base_seed: int = 1001,
    max_attempts: int = 25,
) -> GeneratedPuzzle:
    """Genera una sopa de letras 15x15 seleccionando 15 palabras del pool de 20."""
    seed = word_list.seed if word_list.seed is not None else (base_seed + global_index * 97)
    directions = _get_allowed_directions(allow_diagonals, allow_backwards)
    valid_pool, rejected = _prepare_word_pool(word_list.words, grid_size)

    if len(valid_pool) < words_per_puzzle:
        raise ValueError(
            f"Lista T{theme.index}-L{word_list.index:02d} ('{word_list.title}') "
            f"solo tiene {len(valid_pool)} palabras válidas; se requieren {words_per_puzzle}."
        )

    best_result: Optional[GeneratedPuzzle] = None
    best_score = -1.0

    for attempt in range(max_attempts):
        rng = random.Random(seed + attempt * 7919)

        # Seleccionar un orden de candidatos priorizando las primeras 15 palabras,
        # y dejando las 5 de reserva listas para sustituir si hay conflicto o falta espacio.
        if attempt == 0:
            ordered_pool = list(valid_pool)
        else:
            primary = list(valid_pool[:words_per_puzzle])
            reserve = list(valid_pool[words_per_puzzle:])
            rng.shuffle(primary)
            rng.shuffle(reserve)
            # En intentos posteriores permitir que algunas de reserva suban si destraban la rejilla
            if attempt >= 5 and reserve:
                combined = primary + reserve
                rng.shuffle(combined)
                ordered_pool = combined
            else:
                ordered_pool = primary + reserve

        # Pre-filtrar subcadenas eligiendo un subconjunto limpio de candidatos
        selected_candidates: list[tuple[str, str]] = []
        deferred_substrings: list[tuple[str, str]] = []
        for item in ordered_pool:
            if not _conflicts_with_substrings(item[1], selected_candidates):
                selected_candidates.append(item)
            else:
                deferred_substrings.append(item)

        # Priorizar colocación de palabras más largas dentro del grupo inicial
        # pero preservando la reserva al final para sustituciones
        first_batch = sorted(
            selected_candidates[:words_per_puzzle],
            key=lambda x: (-len(x[1]), x[1]),
        )
        backup_batch = selected_candidates[words_per_puzzle:]

        grid = [["" for _ in range(grid_size)] for _ in range(grid_size)]
        placed_mask = [[False for _ in range(grid_size)] for _ in range(grid_size)]
        direction_counts: dict[str, int] = {}
        placements: list[WordPlacement] = []
        failed_fit: list[tuple[str, str]] = []
        total_intersections = 0

        for display_word, grid_word in first_batch + backup_batch:
            if len(placements) >= words_per_puzzle:
                break
            pos = _find_best_placement(grid, grid_word, directions, direction_counts, rng)
            if pos is None:
                failed_fit.append((display_word, grid_word))
                continue
            r, c, dr, dc, d_name, inter = pos
            for i, ch in enumerate(grid_word):
                nr = r + dr * i
                nc = c + dc * i
                grid[nr][nc] = ch
                placed_mask[nr][nc] = True
            direction_counts[d_name] = direction_counts.get(d_name, 0) + 1
            total_intersections += inter
            placements.append(
                WordPlacement(
                    display_word=display_word,
                    grid_word=grid_word,
                    row=r,
                    col=c,
                    end_row=r + dr * (len(grid_word) - 1),
                    end_col=c + dc * (len(grid_word) - 1),
                    dr=dr,
                    dc=dc,
                    direction=d_name,
                )
            )

        if len(placements) < words_per_puzzle:
            continue

        _fill_grid_and_clean_accidental_words(
            grid, placed_mask, placements, directions, rng
        )

        # Construir reporte de palabras de reserva no usadas
        placed_set = {p.grid_word for p in placements}
        failed_set = {gw for _, gw in failed_fit}
        sub_set = {gw for _, gw in deferred_substrings}
        reserve_records: list[ReserveWord] = list(rejected)
        for disp, gw in valid_pool:
            if gw in placed_set:
                continue
            if gw in failed_set:
                reason = "no_encajo"
            elif gw in sub_set:
                reason = "subcadena"
            else:
                reason = "reserva"
            reserve_records.append(
                ReserveWord(display_word=disp, grid_word=gw, reason=reason)
            )

        placements_sorted = sorted(
            placements, key=lambda p: spanish_sort_key(p.display_word)
        )

        # Puntuación de calidad: cruces + variedad de direcciones + respeto al top 15 original
        top15_set = {gw for _, gw in valid_pool[:words_per_puzzle]}
        kept_primary = sum(1 for p in placements if p.grid_word in top15_set)
        quality_score = (
            total_intersections * 3.0
            + len(direction_counts) * 2.5
            + kept_primary * 0.5
        )

        candidate_puzzle = GeneratedPuzzle(
            global_index=global_index,
            theme_index=theme.index,
            list_index=word_list.index,
            theme_title=theme.title,
            puzzle_title=word_list.title,
            puzzle_subtitle=word_list.subtitle,
            grid_size=grid_size,
            seed=seed,
            grid=grid,
            placements=placements_sorted,
            reserve_words=reserve_records,
            intersections=total_intersections,
        )

        if quality_score > best_score:
            best_score = quality_score
            best_result = candidate_puzzle

        # Si logramos buena densidad de cruces y variedad direccional, terminamos rápido
        if total_intersections >= 8 and len(direction_counts) >= 5 and attempt >= 2:
            break

    if best_result is None:
        raise RuntimeError(
            f"No fue posible encajar {words_per_puzzle} palabras en {grid_size}x{grid_size} "
            f"para T{theme.index}-L{word_list.index:02d} ('{word_list.title}')."
        )

    return best_result


def generate_issue_puzzles(
    issue: Issue, only_approved: bool = False
) -> GeneratedIssueBundle:
    """Genera las sopas del número completo (o solo las aprobadas si se solicita)."""
    puzzles: list[GeneratedPuzzle] = []
    global_idx = 0

    for theme in issue.themes:
        for wl in theme.lists:
            global_idx += 1
            if only_approved and wl.status.value != "aprobada":
                continue
            puzzle = generate_puzzle(
                word_list=wl,
                theme=theme,
                global_index=global_idx,
                grid_size=issue.specs.grid_size,
                words_per_puzzle=issue.specs.words_per_puzzle,
                allow_diagonals=issue.specs.allow_diagonals,
                allow_backwards=issue.specs.allow_backwards,
                base_seed=issue.specs.seed,
            )
            puzzles.append(puzzle)

    return GeneratedIssueBundle(
        issue_id=issue.id,
        grid_size=issue.specs.grid_size,
        words_per_puzzle=issue.specs.words_per_puzzle,
        puzzles=puzzles,
    )
