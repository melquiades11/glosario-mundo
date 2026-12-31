"""Pruebas del motor editorial 15x15 en español, exportador Affinity y API web."""

from __future__ import annotations

import csv
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from sopa_editorial.exporter import export_issue_formats, export_issue_package
from sopa_editorial.models import ListApprovalStatus, create_empty_issue
from sopa_editorial.prepress import check_image_prepress, inspect_pdf_prepress
from sopa_editorial.solver import generate_issue_puzzles, generate_puzzle
from sopa_editorial.spanish import is_valid_grid_word, normalize_for_grid
from sopa_editorial.storage import IssueStore
from sopa_editorial.validator import validate_issue
from sopa_editorial.web import app

SAMPLE_WORDS_20 = [
    "otoño",
    "mañana",
    "cerámica",
    "espuma",
    "tostado",
    "molienda",
    "vapor",
    "taza",
    "aroma",
    "cucharilla",
    "amargor",
    "canela",
    "bruma",
    "ventana",
    "silencio",
    "madera",
    "cuaderno",
    "grafito",
    "cabaña",
    "penumbra",
]


def test_spanish_normalization_keeps_enie_and_strips_accents() -> None:
    assert normalize_for_grid("árbol") == "ARBOL"
    assert normalize_for_grid("otoño") == "OTOÑO"
    assert normalize_for_grid("pingüino") == "PINGUINO"
    assert normalize_for_grid("mañana") == "MAÑANA"
    assert is_valid_grid_word("OTOÑO")
    assert not is_valid_grid_word("CAFE CON LECHE")
    assert not is_valid_grid_word("SUPEREXTRALARGOX")


def test_solver_places_15_from_20_and_is_reproducible() -> None:
    issue = create_empty_issue("test-001", 1, "Prueba")
    theme = issue.themes[0]
    wl = theme.lists[0]
    wl.words = list(SAMPLE_WORDS_20)

    p1 = generate_puzzle(wl, theme, global_index=1, grid_size=15, words_per_puzzle=15, base_seed=42)
    p2 = generate_puzzle(wl, theme, global_index=1, grid_size=15, words_per_puzzle=15, base_seed=42)

    assert len(p1.grid) == 15
    assert all(len(row) == 15 for row in p1.grid)
    assert len(p1.placements) == 15
    assert len(p1.reserve_words) == 5
    assert p1.grid == p2.grid
    # Comprobar que cada palabra colocada coincide letra por letra con la rejilla
    for placement in p1.placements:
        extracted = "".join(
            p1.grid[placement.row + placement.dr * i][placement.col + placement.dc * i]
            for i in range(len(placement.grid_word))
        )
        assert extracted == placement.grid_word


def test_solver_handles_substring_conflicts_using_reserve() -> None:
    issue = create_empty_issue("test-sub", 1, "Subcadenas")
    theme = issue.themes[0]
    wl = theme.lists[0]
    wl.words = ["mar", "marea"] + SAMPLE_WORDS_20[:18]

    puzzle = generate_puzzle(wl, theme, global_index=1, grid_size=15, words_per_puzzle=15, base_seed=99)
    placed_gw = {p.grid_word for p in puzzle.placements}
    assert not ("MAR" in placed_gw and "MAREA" in placed_gw)
    assert len(puzzle.placements) == 15


def test_full_80_puzzle_generation_and_affinity_export(tmp_path: Path) -> None:
    issue = create_empty_issue("num-099-full", 99, "Edición Completa de Prueba")
    for theme in issue.themes:
        theme.epigraph = f"Epígrafe sensorial de {theme.title}."
        for wl in theme.lists:
            wl.words = list(SAMPLE_WORDS_20)
            wl.status = ListApprovalStatus.APROBADA

    report = validate_issue(issue)
    assert report["errors_count"] == 0
    assert report["approved_lists"] == 80

    bundle = generate_issue_puzzles(issue, only_approved=True)
    assert len(bundle.puzzles) == 80

    out_dir = tmp_path / "output"
    summary = export_issue_package(issue, bundle, out_dir)
    assert summary["puzzles_exported"] == 80
    assert summary["sections_exported"] == 8
    assert Path(summary["pdf_path"]).exists()
    assert Path(summary["pdf_path"]).stat().st_size > 10_000
    assert (out_dir / "svg" / "covers" / "cover-main.svg").exists()
    assert (out_dir / "svg" / "covers" / "section-08.svg").exists()
    assert (out_dir / "svg" / "covers" / "cover-solutions.svg").exists()
    assert (out_dir / "svg" / "notes" / "dotted-page.svg").exists()
    assert (out_dir / "svg" / "grids" / "grid-80.svg").exists()
    assert (out_dir / "svg" / "solutions" / "solution-80.svg").exists()
    assert (out_dir / "pdf-cmyk" / "grids" / "grid-80.pdf").exists()
    assert (out_dir / "pdf-cmyk" / "covers" / "cover-main.pdf").exists()
    assert (out_dir / "pdf-cmyk" / "notes" / "dotted-page.pdf").exists()

    # Verificar preprensa estricta en el PDF maestro A5: DeviceCMYK, sin RGB, sin ICC, con TrimBox y BleedBox
    prepress = inspect_pdf_prepress(Path(summary["pdf_path"]))
    assert prepress["ok"] is True
    assert prepress["has_device_cmyk"] is True
    assert prepress["has_rgb_operators"] is False
    assert prepress["has_icc_profile"] is False
    assert prepress["has_trimbox"] is True
    assert prepress["has_bleedbox"] is True

    # Verificar CSV de Data Merge para Affinity Publisher (UTF-8 con BOM + 80 filas + rutas CMYK)
    csv_path = Path(summary["affinity_csv"])
    with csv_path.open("r", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 80
    assert rows[0]["puzzle_number"] == "01"
    assert rows[79]["puzzle_number"] == "80"
    assert rows[0]["grid_pdf_cmyk_path"].endswith("grid-01.pdf")

    # Verificar exportación en Media Carta (139.7 x 215.9 mm) con preprensa CMYK sin ICC
    mc_out = tmp_path / "output-both"
    mc_summary = export_issue_formats(issue, bundle, mc_out, formats=["MEDIA_CARTA"])
    mc_info = mc_summary["formats"]["media-carta"]
    assert mc_info["prepress"]["ok"] is True
    assert mc_info["prepress"]["has_icc_profile"] is False
    assert mc_info["prepress"]["has_rgb_operators"] is False
    assert mc_info["prepress"]["has_trimbox"] is True
    assert mc_info["prepress"]["has_bleedbox"] is True
    cover_svg = (mc_out / "media-carta" / "svg" / "covers" / "cover-main.svg").read_text(encoding="utf-8")
    assert 'width="139.7mm" height="215.9mm"' in cover_svg


def test_prepress_image_audit(tmp_path: Path) -> None:
    good_img = tmp_path / "cover-cmyk-300.tif"
    Image.new("CMYK", (100, 100), (0, 0, 0, 0)).save(good_img, dpi=(300, 300))
    rep_good = check_image_prepress(good_img)
    assert rep_good["ok"] is True

    bad_img = tmp_path / "cover-rgb-72.png"
    Image.new("RGB", (100, 100), (255, 255, 255)).save(bad_img, dpi=(72, 72))
    rep_bad = check_image_prepress(bad_img)
    assert rep_bad["ok"] is False
    codes = {i["code"] for i in rep_bad["issues"]}
    assert "not_cmyk" in codes
    assert "low_dpi" in codes


def test_web_api_catalog_and_crud(tmp_path: Path, monkeypatch) -> None:
    from sopa_editorial import web

    test_store = IssueStore(tmp_path)
    monkeypatch.setattr(web, "store", test_store)
    client = TestClient(app)

    r = client.post(
        "/api/issues",
        json={
            "number": 1,
            "title": "Glosario de prueba",
            "themes": ["Café", "Lluvia"],
        },
    )
    assert r.status_code == 200
    issue_id = r.json()["id"]

    r_list = client.get("/api/issues")
    assert r_list.status_code == 200
    assert len(r_list.json()) == 1

    r_patch = client.patch(
        f"/api/issues/{issue_id}",
        json={
            "status": "en_formacion",
            "links": {
                "amazon": "https://amazon.com/dp/B000000000",
                "tiktok_shop": "https://shop.tiktok.com/view/product/123",
            },
        },
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["status"] == "en_formacion"
    assert r_patch.json()["links"]["amazon"] == "https://amazon.com/dp/B000000000"


def test_invitation_auth_and_rbac(tmp_path: Path, monkeypatch) -> None:
    from sopa_editorial import web
    from sopa_editorial.auth import AuthManager

    monkeypatch.setenv("AUTH_REQUIRED", "true")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@test.local")
    test_auth = AuthManager(tmp_path / "auth")
    test_store = IssueStore(tmp_path / "issues")
    monkeypatch.setattr(web, "auth", test_auth)
    monkeypatch.setattr(web, "store", test_store)
    client = TestClient(app)

    # Sin sesión -> 401
    assert client.get("/api/issues").status_code == 401

    # Admin configura contraseña e inicia sesión
    test_auth.set_password("admin@test.local", "supersecret123")
    r_login = client.post(
        "/api/auth/login",
        json={"email": "admin@test.local", "password": "supersecret123"},
    )
    assert r_login.status_code == 200
    assert r_login.json()["user"]["role"] == "admin"

    # Admin crea invitación para un revisor
    r_inv = client.post(
        "/api/admin/invitations",
        json={"email": "revisor@test.local", "name": "Ana Revisor", "role": "revisor"},
    )
    assert r_inv.status_code == 200
    token = r_inv.json()["token"]

    # Revisor acepta invitación en cliente separado
    rev_client = TestClient(app)
    assert rev_client.get(f"/api/auth/invite/{token}").status_code == 200
    r_acc = rev_client.post(
        "/api/auth/accept-invite",
        json={"token": token, "name": "Ana Revisor", "password": "mipassword99"},
    )
    assert r_acc.status_code == 200
    assert r_acc.json()["user"]["role"] == "revisor"

    # Revisor puede listar números, pero no crear números ni entrar a admin (403)
    assert rev_client.get("/api/issues").status_code == 200
    assert rev_client.post("/api/issues", json={"number": 2, "title": "X"}).status_code == 403
    assert rev_client.get("/api/admin/users").status_code == 403


def test_epigraph_six_options_and_author_on_section_cover(tmp_path: Path, monkeypatch) -> None:
    from sopa_editorial import web

    test_store = IssueStore(tmp_path / "issues")
    monkeypatch.setattr(web, "store", test_store)
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    client = TestClient(app)

    r = client.post(
        "/api/issues",
        json={"number": 1, "title": "Glosario", "themes": ["La orilla del mar"]},
    )
    issue_id = r.json()["id"]

    r_opts = client.get(f"/api/issues/{issue_id}/themes/1/epigraph-options?seed=0")
    assert r_opts.status_code == 200
    opts = r_opts.json()["options"]
    assert len(opts) == 6
    assert sum(1 for o in opts if o["kind"] == "literary") == 3
    assert sum(1 for o in opts if o["kind"] == "original") == 3

    chosen = opts[0]
    r_upd = client.patch(
        f"/api/issues/{issue_id}/themes/1",
        json={"epigraph": chosen["text"], "epigraph_author": chosen["author"]},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["epigraph_author"] == chosen["author"]

    svg = client.get(f"/api/issues/{issue_id}/svg/section/1").text
    assert f"— {chosen['author']}" in svg


def test_anecdote_pagination_contact_email_and_export(tmp_path: Path, monkeypatch) -> None:
    from sopa_editorial import web
    from sopa_editorial.settings import SettingsStore

    test_store = IssueStore(tmp_path / "issues")
    test_settings = SettingsStore(tmp_path / "issues")
    monkeypatch.setattr(web, "store", test_store)
    monkeypatch.setattr(web, "settings_store", test_settings)
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    client = TestClient(app)

    r_set = client.patch(
        "/api/admin/settings",
        json={"contact_email": "anecdotas@glosario.mx"},
    )
    assert r_set.status_code == 200
    assert "anecdotas@glosario.mx" in r_set.json()["formatted_anecdote_cta"]

    r = client.post(
        "/api/issues",
        json={"number": 1, "title": "Glosario", "themes": ["Café"]},
    )
    issue_id = r.json()["id"]

    long_para = (
        "Aquel martes de lluvia fina nos sentamos junto al ventanal de la panadería con dos tazas "
        "humeantes y un cuaderno abierto. Mientras el agua dibujaba líneas oblicuas sobre el vidrio, "
        "fuimos anotando las palabras que nadie escribe cuando tiene prisa. "
    )
    body = "\n\n".join([long_para * 3 for _ in range(4)])

    r_anec = client.patch(
        f"/api/issues/{issue_id}/anecdote",
        json={"enabled": True, "title": "El cuaderno de los martes", "body": body, "max_pages": 3},
    )
    assert r_anec.status_code == 200
    assert 2 <= r_anec.json()["pages_media_carta"] <= 3

    r_svg = client.get(f"/api/issues/{issue_id}/svg/anecdote?page_format=MEDIA_CARTA")
    assert r_svg.status_code == 200
    pages = r_svg.json()["pages"]
    assert 2 <= len(pages) <= 3
    assert "El cuaderno de los martes" in pages[0]
    assert "anecdotas@glosario.mx" in pages[-1]


def test_difficulty_levels_monotonic_and_no_duplicate_words() -> None:
    from sopa_editorial.solver import (
        DIRECTIONS_ALL,
        _count_occurrences_in_grid,
        resolve_effective_difficulty,
    )

    issue = create_empty_issue("test-diff", 1, "Dificultad")
    theme = issue.themes[0]
    wl = theme.lists[0]
    wl.words = list(SAMPLE_WORDS_20)

    results = {}
    for level in ("suave", "natural", "atenta", "laberinto"):
        puz = generate_puzzle(wl, theme, global_index=1, base_seed=777, difficulty=level)
        assert puz.difficulty == level
        for pl in puz.placements:
            assert _count_occurrences_in_grid(puz.grid, pl.grid_word, DIRECTIONS_ALL) == 1
        results[level] = puz.decoy_stats

    assert results["suave"].prefix3 <= results["natural"].prefix3
    assert results["natural"].prefix3 < results["atenta"].prefix3
    assert results["atenta"].prefix3 < results["laberinto"].prefix3
    assert results["suave"].near_matches <= results["atenta"].near_matches
    assert results["atenta"].near_matches < results["laberinto"].near_matches

    assert resolve_effective_difficulty("progresiva", 1) == "suave"
    assert resolve_effective_difficulty("progresiva", 4) == "natural"
    assert resolve_effective_difficulty("progresiva", 7) == "atenta"
    assert resolve_effective_difficulty("progresiva", 8) == "laberinto"


def test_cloudflare_tunnel_requires_session_and_allows_direct_invite(
    tmp_path: Path, monkeypatch
) -> None:
    from sopa_editorial import web
    from sopa_editorial.auth import AuthManager

    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setenv("CF_ACCESS_AUD", "")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@test.local")
    test_auth = AuthManager(tmp_path / "auth")
    test_store = IssueStore(tmp_path / "issues")
    monkeypatch.setattr(web, "auth", test_auth)
    monkeypatch.setattr(web, "store", test_store)

    # Admin local directo (sin encabezados Cloudflare) puede crear invitación sin login
    local_client = TestClient(app)
    r_inv = local_client.post(
        "/api/admin/invitations",
        json={"email": "colab@test.local", "name": "Luis Colaborador", "role": "editor"},
    )
    assert r_inv.status_code == 200
    token = r_inv.json()["token"]

    # Cliente externo llegando vía Cloudflare Tunnel (Cf-Connecting-Ip) sin cookie -> 401
    cf_headers = {"Cf-Connecting-Ip": "1.2.3.4", "X-Forwarded-Proto": "https"}
    ext_client = TestClient(app, base_url="https://glosario-mundo.nativodigital-oi.com")
    assert ext_client.get("/api/issues", headers=cf_headers).status_code == 401
    r_me_unauth = ext_client.get("/api/auth/me", headers=cf_headers)
    assert r_me_unauth.status_code == 200
    assert r_me_unauth.json()["authenticated"] is False
    assert r_me_unauth.json()["external_request"] is True

    # El enlace de invitación público devuelve 200 vía Cloudflare Tunnel sin cookie previa
    r_get_inv = ext_client.get(f"/api/auth/invite/{token}", headers=cf_headers)
    assert r_get_inv.status_code == 200
    assert r_get_inv.json()["email"] == "colab@test.local"

    # Aceptar la invitación crea contraseña, fija cookie de sesión y permite entrar de inmediato
    r_accept = ext_client.post(
        "/api/auth/accept-invite",
        json={"token": token, "name": "Luis Colaborador", "password": "clavemuysegura99"},
        headers=cf_headers,
    )
    assert r_accept.status_code == 200
    assert r_accept.json()["user"]["role"] == "editor"

    # Ya con la cookie de sesión firmada, GET /api/issues devuelve 200 incluso tras Cloudflare Tunnel
    assert ext_client.get("/api/issues", headers=cf_headers).status_code == 200
    r_me_auth = ext_client.get("/api/auth/me", headers=cf_headers)
    assert r_me_auth.status_code == 200
    assert r_me_auth.json()["authenticated"] is True
    assert r_me_auth.json()["has_session_cookie"] is True


def test_secret_word_from_reserve_and_manual_hidden_everywhere(
    tmp_path: Path, monkeypatch
) -> None:
    from sopa_editorial import web
    from sopa_editorial.solver import DIRECTIONS_ALL, _count_occurrences_in_grid
    from sopa_editorial.svg_renderer import render_full_puzzle_page_svg, render_grid_only_svg

    issue = create_empty_issue("test-secret", 1, "Glosario secreto")
    theme = issue.themes[0]
    wl = theme.lists[0]
    wl.words = list(SAMPLE_WORDS_20)

    # 1. Por defecto ninguna sopa tiene palabra secreta
    assert wl.secret_word == ""
    puz_default = generate_puzzle(wl, theme, global_index=1, base_seed=500)
    assert puz_default.secret_placement is None
    assert len(puz_default.placements) == 15

    # 2. Palabra secreta tomada de la reserva (índice 17 -> palabra R3)
    reserve_pick = SAMPLE_WORDS_20[17]
    wl.secret_word = reserve_pick
    puz_res = generate_puzzle(wl, theme, global_index=1, base_seed=500, difficulty="atenta")
    assert puz_res.secret_placement is not None
    sp = puz_res.secret_placement
    assert sp.display_word == reserve_pick
    assert len(puz_res.placements) == 15
    assert all(p.grid_word != sp.grid_word for p in puz_res.placements)
    # Aparece exactamente 1 vez en la rejilla en las coordenadas reportadas
    extracted = "".join(
        puz_res.grid[sp.row + sp.dr * i][sp.col + sp.dc * i]
        for i in range(len(sp.grid_word))
    )
    assert extracted == sp.grid_word
    assert _count_occurrences_in_grid(puz_res.grid, sp.grid_word, DIRECTIONS_ALL) == 1

    # No aparece en el banco de palabras ni en los resaltados de solución del SVG
    svg_page = render_full_puzzle_page_svg(puz_res, issue, show_solution=False)
    word_bank_section = svg_page.split('<g id="word-bank">')[1].split("</g>")[0]
    assert reserve_pick not in word_bank_section

    svg_sol = render_grid_only_svg(puz_res, size_mm=56.0, show_solution=True)
    highlights_block = svg_sol.split('<g id="solution-highlights">')[1].split("</g>")[0]
    # 15 palabras visibles * 2 líneas por cápsula = exactamente 30 líneas (0 para la secreta)
    assert highlights_block.count("<line ") == 30

    # 3. Palabra secreta manual con Ñ en los 4 niveles de dificultad
    wl.secret_word = "ensoñación"
    for level in ("suave", "natural", "atenta", "laberinto"):
        puz_m = generate_puzzle(wl, theme, global_index=1, base_seed=501, difficulty=level)
        assert puz_m.secret_placement is not None
        assert puz_m.secret_placement.grid_word == "ENSOÑACION"
        assert _count_occurrences_in_grid(puz_m.grid, "ENSOÑACION", DIRECTIONS_ALL) == 1
        assert all(p.grid_word != "ENSOÑACION" for p in puz_m.placements)

    # 4. Endpoint web dedicado + vista previa con metadatos
    test_store = IssueStore(tmp_path)
    monkeypatch.setattr(web, "store", test_store)
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    client = TestClient(app)

    r_new = client.post("/api/issues", json={"number": 1, "title": "Secreto API"})
    issue_id = r_new.json()["id"]
    client.patch(
        f"/api/issues/{issue_id}/themes/1/lists/1",
        json={"words": list(SAMPLE_WORDS_20)},
    )

    # Inválida -> 400
    r_bad = client.patch(
        f"/api/issues/{issue_id}/themes/1/lists/1/secret-word",
        json={"secret_word": "dos palabras"},
    )
    assert r_bad.status_code == 400

    # Válida -> 200 y aparece en secret_placement del preview pero no en placed_words
    r_ok = client.patch(
        f"/api/issues/{issue_id}/themes/1/lists/1/secret-word",
        json={"secret_word": "otoño"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["grid_word"] == "OTOÑO"

    r_pv = client.get(f"/api/issues/{issue_id}/preview-list/1/1?solution=true")
    assert r_pv.status_code == 200
    pv = r_pv.json()
    assert pv["secret_placement"]["grid_word"] == "OTOÑO"
    assert "otoño" not in pv["placed_words"]

    # Quitar palabra secreta vuelve al estado por defecto
    r_clear = client.patch(
        f"/api/issues/{issue_id}/themes/1/lists/1/secret-word",
        json={"secret_word": ""},
    )
    assert r_clear.status_code == 200
    assert r_clear.json()["secret_word"] == ""
