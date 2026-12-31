"""Motor determinístico de sopas de letras 15x15 en español (Nivel 1: Código).

Características clave:
- Alfabeto español con Ñ y sin tildes en la rejilla (conservando la ortografía en la lista).
- Recibe hasta 20 palabras curadas y elige las mejores 15 que encajen con buenos cruces,
  usando las 5 palabras restantes como margen/reserva inteligente.
- Evita colocar palabras que sean subcadenas exactas de otra palabra colocada.
- 4 niveles reales de dificultad basados en secuencias similares (señuelos / falsos inicios):
    * suave     — suprime activamente falsos inicios de >= 3 letras y casi-palabras
    * natural   — relleno español calibrado (6–10 falsos inicios de 3 letras)
    * atenta    — siembra prefijos/sufijos (3–4 letras) y casi-palabras (1 letra distinta)
    * laberinto — siembra fragmentos largos (N-1), casi-palabras y usa alfabeto local
    * progresiva — escala de Suave (T1-2) -> Natural (T3-5) -> Atenta (T6-7) -> Laberinto (T8)
- 100% reproducible mediante semilla (`seed`).
"""

from __future__ import annotations

from collections import Counter
import random
from typing import Optional

from .models import (
    DecoyStats,
    DifficultyLevel,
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


def resolve_effective_difficulty(difficulty: str | DifficultyLevel, theme_index: int) -> str:
    """Resuelve el nivel concreto (convierte 'progresiva' según el número de tema 1..8)."""
    val = difficulty.value if isinstance(difficulty, DifficultyLevel) else str(difficulty).lower()
    if val == DifficultyLevel.PROGRESIVA.value:
        if theme_index <= 2:
            return DifficultyLevel.SUAVE.value
        if theme_index <= 5:
            return DifficultyLevel.NATURAL.value
        if theme_index <= 7:
            return DifficultyLevel.ATENTA.value
        return DifficultyLevel.LABERINTO.value
    if val in (
        DifficultyLevel.SUAVE.value,
        DifficultyLevel.NATURAL.value,
        DifficultyLevel.ATENTA.value,
        DifficultyLevel.LABERINTO.value,
    ):
        return val
    return DifficultyLevel.NATURAL.value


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
        r_end = size - wlen if dr > 0 else size - 1
        c_start = 0 if dc >= 0 else wlen - 1
        c_end = size - wlen if dc > 0 else size - 1

        dir_penalty = direction_counts.get(d_name, 0) * 1.4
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
                if not ok or intersections == wlen:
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
    top_k = best_candidates[: min(3, len(best_candidates))]
    _, r, c, dr, dc, d_name, intersections = rng.choice(top_k)
    return (r, c, dr, dc, d_name, intersections)


def _count_occurrences_in_grid(
    grid: list[list[str]], seq: str, directions: list[tuple[str, int, int]]
) -> int:
    size = len(grid)
    wlen = len(seq)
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
                if all(grid[r + dr * i][c + dc * i] == seq[i] for i in range(wlen)):
                    count += 1
    return count


def measure_decoy_stats(
    grid: list[list[str]],
    placements: list[WordPlacement],
    directions: list[tuple[str, int, int]] = DIRECTIONS_ALL,
) -> DecoyStats:
    """Cuenta falsos inicios de 3 letras, 4 letras y casi-palabras (1 letra distinta)."""
    size = len(grid)
    prefix3 = 0
    prefix4 = 0
    near_matches = 0

    for pl in placements:
        w = pl.grid_word
        if len(w) >= 4:
            prefix3 += max(0, _count_occurrences_in_grid(grid, w[:3], directions) - 1)
        if len(w) >= 5:
            prefix4 += max(0, _count_occurrences_in_grid(grid, w[:4], directions) - 1)

        wlen = len(w)
        if wlen >= 4:
            for _, dr, dc in directions:
                for r in range(size):
                    er = r + dr * (wlen - 1)
                    if not (0 <= er < size):
                        continue
                    for c in range(size):
                        ec = c + dc * (wlen - 1)
                        if not (0 <= ec < size):
                            continue
                        diffs = 0
                        for i in range(wlen):
                            if grid[r + dr * i][c + dc * i] != w[i]:
                                diffs += 1
                                if diffs > 1:
                                    break
                        if diffs == 1:
                            near_matches += 1

    return DecoyStats(prefix3=prefix3, prefix4=prefix4, near_matches=near_matches)


def _try_plant_decoy(
    grid: list[list[str]],
    placed_mask: list[list[bool]],
    decoy_mask: list[list[bool]],
    decoy: str,
    placed_words: list[str],
    directions: list[tuple[str, int, int]],
    rng: random.Random,
) -> bool:
    """Intenta sembrar una secuencia señuelo en celdas libres sin crear duplicados reales."""
    size = len(grid)
    dlen = len(decoy)
    if dlen < 3 or dlen > size:
        return False

    candidates: list[tuple[int, int, int, int]] = []
    for _, dr, dc in directions:
        r_start = 0 if dr >= 0 else dlen - 1
        r_end = size - dlen if dr > 0 else size - 1
        c_start = 0 if dc >= 0 else dlen - 1
        c_end = size - dlen if dc > 0 else size - 1
        for r in range(r_start, r_end + 1):
            for c in range(c_start, c_end + 1):
                free_writes = 0
                ok = True
                for i, ch in enumerate(decoy):
                    nr = r + dr * i
                    nc = c + dc * i
                    cell = grid[nr][nc]
                    if cell != "" and cell != ch:
                        ok = False
                        break
                    if cell == "":
                        if decoy_mask[nr][nc]:
                            ok = False
                            break
                        free_writes += 1
                if ok and free_writes >= 2:
                    candidates.append((r, c, dr, dc))

    if not candidates:
        return False

    rng.shuffle(candidates)
    for r, c, dr, dc in candidates[:12]:
        changed: list[tuple[int, int, str]] = []
        for i, ch in enumerate(decoy):
            nr = r + dr * i
            nc = c + dc * i
            if grid[nr][nc] == "":
                changed.append((nr, nc, ""))
                grid[nr][nc] = ch

        # Verificar que no se haya completado accidentalmente ninguna palabra real
        collision = any(
            _count_occurrences_in_grid(grid, gw, directions) > 1 for gw in placed_words
        )
        if collision:
            for nr, nc, old in changed:
                grid[nr][nc] = old
            continue

        for nr, nc, _ in changed:
            decoy_mask[nr][nc] = True
        return True

    return False


def _make_near_match_word(
    word: str,
    placed_set: set[str],
    letters: list[str],
    weights: list[float],
    rng: random.Random,
) -> Optional[str]:
    """Genera una casi-palabra mutando 1 sola letra (preferentemente hacia el final o centro)."""
    if len(word) < 4:
        return None
    # Mutar preferentemente en la segunda mitad para que el lector lea casi toda la palabra
    idx_choices = list(range(max(2, len(word) // 2), len(word)))
    pos = rng.choice(idx_choices)
    orig = word[pos]
    for _ in range(10):
        cand_ch = rng.choices(letters, weights=weights, k=1)[0]
        if cand_ch == orig:
            continue
        mutated = word[:pos] + cand_ch + word[pos + 1 :]
        if mutated not in placed_set and not any(pw in mutated or mutated in pw for pw in placed_set):
            return mutated
    return None


def _suppress_accidental_decoys(
    grid: list[list[str]],
    placed_mask: list[list[bool]],
    placements: list[WordPlacement],
    directions: list[tuple[str, int, int]],
    letters: list[str],
    weights: list[float],
    rng: random.Random,
    max_prefix3: int = 1,
    suppress_near: bool = True,
    protected_words: Optional[list[str]] = None,
) -> None:
    """Suprime falsos inicios accidentales (>= 3 letras) y casi-palabras mutando celdas libres."""
    size = len(grid)
    real_starts = {(p.row, p.col, p.dr, p.dc, p.grid_word) for p in placements}
    check_words = protected_words if protected_words is not None else [p.grid_word for p in placements]

    for _ in range(6):
        stats = measure_decoy_stats(grid, placements, directions)
        if stats.prefix3 <= max_prefix3 and (not suppress_near or stats.near_matches == 0):
            break

        changed_any = False
        # 1. Romper falsos inicios de 3 letras
        if stats.prefix3 > max_prefix3:
            for pl in placements:
                w = pl.grid_word
                if len(w) < 4:
                    continue
                pref = w[:3]
                for _, dr, dc in directions:
                    for r in range(size):
                        er = r + dr * 2
                        if not (0 <= er < size):
                            continue
                        for c in range(size):
                            ec = c + dc * 2
                            if not (0 <= ec < size):
                                continue
                            if (r, c, dr, dc, w) in real_starts:
                                continue
                            if all(grid[r + dr * i][c + dc * i] == pref[i] for i in range(3)):
                                free = [
                                    (r + dr * i, c + dc * i)
                                    for i in range(3)
                                    if not placed_mask[r + dr * i][c + dc * i]
                                ]
                                if free:
                                    fr, fc = rng.choice(free)
                                    old = grid[fr][fc]
                                    for _ in range(8):
                                        cand = rng.choices(letters, weights=weights, k=1)[0]
                                        if cand != old:
                                            grid[fr][fc] = cand
                                            if not any(
                                                _count_occurrences_in_grid(grid, pw, directions) > 1
                                                for pw in check_words
                                            ):
                                                changed_any = True
                                                break
                                            grid[fr][fc] = old

        # 2. Romper casi-palabras (distancia de Hamming 1)
        if suppress_near:
            for pl in placements:
                w = pl.grid_word
                wlen = len(w)
                if wlen < 4:
                    continue
                for _, dr, dc in directions:
                    for r in range(size):
                        er = r + dr * (wlen - 1)
                        if not (0 <= er < size):
                            continue
                        for c in range(size):
                            ec = c + dc * (wlen - 1)
                            if not (0 <= ec < size):
                                continue
                            diffs = sum(
                                1 for i in range(wlen) if grid[r + dr * i][c + dc * i] != w[i]
                            )
                            if diffs == 1:
                                free = [
                                    (r + dr * i, c + dc * i)
                                    for i in range(wlen)
                                    if not placed_mask[r + dr * i][c + dc * i]
                                    and grid[r + dr * i][c + dc * i] == w[i]
                                ]
                                if free:
                                    fr, fc = rng.choice(free)
                                    old = grid[fr][fc]
                                    for _ in range(8):
                                        cand = rng.choices(letters, weights=weights, k=1)[0]
                                        if cand != old:
                                            grid[fr][fc] = cand
                                            if not any(
                                                _count_occurrences_in_grid(grid, pw, directions) > 1
                                                for pw in check_words
                                            ):
                                                changed_any = True
                                                break
                                            grid[fr][fc] = old

        if not changed_any:
            break


def _fill_grid_with_difficulty(
    grid: list[list[str]],
    placed_mask: list[list[bool]],
    placements: list[WordPlacement],
    directions: list[tuple[str, int, int]],
    difficulty: str,
    rng: random.Random,
    secret_placement: Optional[WordPlacement] = None,
) -> None:
    """Aplica la estrategia de relleno y señuelos según la dificultad y elimina duplicados reales."""
    size = len(grid)
    placed_words = [p.grid_word for p in placements]
    protected_words = (
        placed_words + [secret_placement.grid_word]
        if secret_placement is not None
        else placed_words
    )
    placed_set = set(protected_words)
    decoy_mask = [[False for _ in range(size)] for _ in range(size)]

    spanish_letters = [ch for ch, _ in SPANISH_FILLER_WEIGHTS]
    spanish_weights = [w for _, w in SPANISH_FILLER_WEIGHTS]

    # Para Laberinto: distribución de letras extraída de las 15 palabras visibles de esta sopa
    if difficulty == DifficultyLevel.LABERINTO.value:
        counts = Counter("".join(placed_words))
        fill_letters = list(counts.keys())
        fill_weights = [float(counts[ch]) for ch in fill_letters]
    else:
        fill_letters = spanish_letters
        fill_weights = spanish_weights

    # 1. Sembrado deliberado de señuelos en niveles Atenta y Laberinto (solo sobre palabras visibles)
    if difficulty == DifficultyLevel.ATENTA.value:
        words_pool = list(placed_words)
        rng.shuffle(words_pool)
        # 5 casi-palabras (1 letra distinta)
        planted_near = 0
        for w in words_pool:
            if planted_near >= 5:
                break
            if 4 <= len(w) <= 8:
                nm = _make_near_match_word(w, placed_set, spanish_letters, spanish_weights, rng)
                if nm and _try_plant_decoy(
                    grid, placed_mask, decoy_mask, nm, protected_words, directions, rng
                ):
                    planted_near += 1

        # 12 prefijos/sufijos de 3–4 letras
        planted_pref = 0
        for _ in range(2):
            rng.shuffle(words_pool)
            for w in words_pool:
                if planted_pref >= 12:
                    break
                frag = w[:4] if len(w) >= 5 else w[:3]
                if _try_plant_decoy(
                    grid, placed_mask, decoy_mask, frag, protected_words, directions, rng
                ):
                    planted_pref += 1

    elif difficulty == DifficultyLevel.LABERINTO.value:
        words_pool = list(placed_words)
        # 11 casi-palabras
        planted_near = 0
        for _ in range(2):
            rng.shuffle(words_pool)
            for w in words_pool:
                if planted_near >= 11:
                    break
                if 4 <= len(w) <= 9:
                    nm = _make_near_match_word(w, placed_set, fill_letters, fill_weights, rng)
                    if nm and _try_plant_decoy(
                        grid, placed_mask, decoy_mask, nm, protected_words, directions, rng
                    ):
                        planted_near += 1

        # 18 fragmentos largos (N-1 o 4-5 letras)
        planted_frag = 0
        for _ in range(3):
            rng.shuffle(words_pool)
            for w in words_pool:
                if planted_frag >= 18:
                    break
                frag_len = min(len(w) - 1, max(4, len(w) - 1)) if len(w) >= 5 else 3
                frag = w[:frag_len]
                if _try_plant_decoy(
                    grid, placed_mask, decoy_mask, frag, protected_words, directions, rng
                ):
                    planted_frag += 1

    # 2. Rellenar celdas restantes vacías
    for r in range(size):
        for c in range(size):
            if grid[r][c] == "":
                grid[r][c] = rng.choices(fill_letters, weights=fill_weights, k=1)[0]

    # 3. Calibración para niveles Suave y Natural
    if difficulty == DifficultyLevel.SUAVE.value:
        _suppress_accidental_decoys(
            grid,
            placed_mask,
            placements,
            directions,
            spanish_letters,
            spanish_weights,
            rng,
            max_prefix3=1,
            suppress_near=True,
            protected_words=protected_words,
        )
    elif difficulty == DifficultyLevel.NATURAL.value:
        # Acotar extremos aleatorios para mantener consistencia en 6–10 falsos inicios
        stats = measure_decoy_stats(grid, placements, directions)
        if stats.prefix3 > 10:
            _suppress_accidental_decoys(
                grid,
                placed_mask,
                placements,
                directions,
                spanish_letters,
                spanish_weights,
                rng,
                max_prefix3=9,
                suppress_near=False,
                protected_words=protected_words,
            )

    # 4. Garantía final: ninguna palabra real ni secreta aparece duplicada por accidente
    for _ in range(14):
        fixed_any = False
        for gw in protected_words:
            if _count_occurrences_in_grid(grid, gw, directions) <= 1:
                continue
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
                                    new_ch = rng.choices(
                                        spanish_letters, weights=spanish_weights, k=1
                                    )[0]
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
    difficulty: str | DifficultyLevel = DifficultyLevel.NATURAL,
    max_attempts: int = 25,
) -> GeneratedPuzzle:
    """Genera una sopa de letras 15x15 seleccionando 15 palabras del pool de 20."""
    seed = word_list.seed if word_list.seed is not None else (base_seed + global_index * 97)
    effective_diff = resolve_effective_difficulty(difficulty, theme.index)
    directions = _get_allowed_directions(allow_diagonals, allow_backwards)
    valid_pool, rejected = _prepare_word_pool(word_list.words, grid_size)

    secret_display = clean_display_word(word_list.secret_word) if word_list.secret_word else ""
    secret_grid = normalize_for_grid(secret_display) if secret_display else ""
    if secret_grid:
        if not is_valid_grid_word(secret_grid, min_len=3, max_len=grid_size):
            raise ValueError(
                f"Palabra secreta inválida '{secret_display}' en T{theme.index}-L{word_list.index:02d}: "
                f"debe tener entre 3 y {grid_size} letras en español (sin espacios ni números)."
            )
        # Si la palabra secreta salió de las palabras de reserva (o de la propia lista),
        # la excluimos del pool visible para que nunca aparezca en la lista a buscar.
        valid_pool = [(d, g) for d, g in valid_pool if g != secret_grid]

    if len(valid_pool) < words_per_puzzle:
        extra = f" (excluyendo la palabra secreta '{secret_display}')" if secret_grid else ""
        raise ValueError(
            f"Lista T{theme.index}-L{word_list.index:02d} ('{word_list.title}') "
            f"solo tiene {len(valid_pool)} palabras válidas{extra}; se requieren {words_per_puzzle}."
        )

    best_layout: Optional[tuple] = None
    best_score = -1.0

    for attempt in range(max_attempts):
        rng = random.Random(seed + attempt * 7919)

        if attempt == 0:
            ordered_pool = list(valid_pool)
        else:
            primary = list(valid_pool[:words_per_puzzle])
            reserve = list(valid_pool[words_per_puzzle:])
            rng.shuffle(primary)
            rng.shuffle(reserve)
            if attempt >= 5 and reserve:
                combined = primary + reserve
                rng.shuffle(combined)
                ordered_pool = combined
            else:
                ordered_pool = primary + reserve

        selected_candidates: list[tuple[str, str]] = []
        deferred_substrings: list[tuple[str, str]] = []
        for item in ordered_pool:
            secret_conflict = bool(
                secret_grid and (secret_grid in item[1] or item[1] in secret_grid)
            )
            if not secret_conflict and not _conflicts_with_substrings(item[1], selected_candidates):
                selected_candidates.append(item)
            else:
                deferred_substrings.append(item)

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

        secret_placement: Optional[WordPlacement] = None
        if secret_grid:
            s_pos = _find_best_placement(grid, secret_grid, directions, direction_counts, rng)
            if s_pos is None:
                continue
            sr, sc, sdr, sdc, sd_name, sinter = s_pos
            for i, ch in enumerate(secret_grid):
                nr = sr + sdr * i
                nc = sc + sdc * i
                grid[nr][nc] = ch
                placed_mask[nr][nc] = True
            secret_placement = WordPlacement(
                display_word=secret_display,
                grid_word=secret_grid,
                row=sr,
                col=sc,
                end_row=sr + sdr * (len(secret_grid) - 1),
                end_col=sc + sdc * (len(secret_grid) - 1),
                dr=sdr,
                dc=sdc,
                direction=sd_name,
            )
            # Evitar que la palabra secreta se cruce creando un duplicado fijo de otra palabra
            check_placed = [p.grid_word for p in placements] + [secret_grid]
            if any(_count_occurrences_in_grid(grid, gw, directions) != 1 for gw in check_placed):
                continue

        top15_set = {gw for _, gw in valid_pool[:words_per_puzzle]}
        kept_primary = sum(1 for p in placements if p.grid_word in top15_set)
        quality_score = (
            total_intersections * 3.0
            + len(direction_counts) * 2.5
            + kept_primary * 0.5
        )

        if quality_score > best_score:
            best_score = quality_score
            best_layout = (
                grid,
                placed_mask,
                placements,
                secret_placement,
                failed_fit,
                deferred_substrings,
                total_intersections,
            )

        if total_intersections >= 8 and len(direction_counts) >= 5 and attempt >= 2:
            break

    if best_layout is None:
        raise RuntimeError(
            f"No fue posible encajar {words_per_puzzle} palabras"
            + (f" + palabra secreta '{secret_display}'" if secret_grid else "")
            + f" en {grid_size}x{grid_size} para T{theme.index}-L{word_list.index:02d} ('{word_list.title}')."
        )

    (
        grid,
        placed_mask,
        placements,
        secret_placement,
        failed_fit,
        deferred_substrings,
        total_intersections,
    ) = best_layout
    fill_rng = random.Random(seed + 104729)
    _fill_grid_with_difficulty(
        grid,
        placed_mask,
        placements,
        directions,
        effective_diff,
        fill_rng,
        secret_placement=secret_placement,
    )
    decoy_stats = measure_decoy_stats(grid, placements, directions)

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

    return GeneratedPuzzle(
        global_index=global_index,
        theme_index=theme.index,
        list_index=word_list.index,
        theme_title=theme.title,
        puzzle_title=word_list.title,
        puzzle_subtitle=word_list.subtitle,
        grid_size=grid_size,
        seed=seed,
        difficulty=effective_diff,
        grid=grid,
        placements=placements_sorted,
        secret_placement=secret_placement,
        reserve_words=reserve_records,
        intersections=total_intersections,
        decoy_stats=decoy_stats,
    )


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
                difficulty=issue.specs.difficulty,
            )
            puzzles.append(puzzle)

    return GeneratedIssueBundle(
        issue_id=issue.id,
        grid_size=issue.specs.grid_size,
        words_per_puzzle=issue.specs.words_per_puzzle,
        puzzles=puzzles,
    )
