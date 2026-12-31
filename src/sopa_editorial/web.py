"""Servidor web local y colaborativo (FastAPI) con acceso por invitación, RBAC y Cloudflare Access."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    AuthManager,
    UserRecord,
    UserRole,
    UserStatus,
)
from .curation import (
    apply_imported_theme_json,
    apply_small_model_updates,
    build_large_model_prompt,
    build_small_model_prompt,
)
from .epigraphs import generate_ai_epigraphs_via_agy, get_epigraph_options
from .exporter import export_issue_formats, export_issue_package
from .llm_runners import run_large_model_via_agy, run_small_model_via_api
from .models import (
    Issue,
    IssueAnecdote,
    IssueLinks,
    IssueSpecs,
    IssueStatus,
    ListApprovalStatus,
    create_empty_issue,
    issue_with_page_format,
    resolve_page_preset,
)
from .settings import EditorialSettings, SettingsStore
from .solver import generate_issue_puzzles, generate_puzzle
from .spanish import clean_display_word, is_valid_grid_word, normalize_for_grid, slugify
from .storage import IssueStore
from .svg_renderer import (
    paginate_anecdote_text,
    render_anecdote_pages_svg,
    render_dotted_notes_page_svg,
    render_full_puzzle_page_svg,
    render_grid_only_svg,
    render_main_cover_svg,
    render_section_cover_svg,
    render_solutions_cover_svg,
)
from .validator import validate_issue, validate_word_list

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Glosario del mundo — Estudio Editorial")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def _no_stale_static_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/") and request.url.path.endswith((".css", ".js")):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response

store = IssueStore()
auth = AuthManager()
settings_store = SettingsStore()


class CreateIssueRequest(BaseModel):
    number: int
    title: str
    subtitle: str = "Ochenta sopas de letras para ir con calma"
    edition_date: str = ""
    themes: list[str] = []


class UpdateIssueMetaRequest(BaseModel):
    number: Optional[int] = None
    title: Optional[str] = None
    subtitle: Optional[str] = None
    tagline: Optional[str] = None
    status: Optional[IssueStatus] = None
    edition_date: Optional[str] = None
    isbn: Optional[str] = None
    sku: Optional[str] = None
    price: Optional[str] = None
    links: Optional[IssueLinks] = None
    notes: Optional[str] = None
    specs: Optional[IssueSpecs] = None


class UpdateThemeRequest(BaseModel):
    title: Optional[str] = None
    sensory_brief: Optional[str] = None
    epigraph: Optional[str] = None
    epigraph_author: Optional[str] = None
    accent_color: Optional[str] = None


class UpdateListRequest(BaseModel):
    title: Optional[str] = None
    subtitle: Optional[str] = None
    words: Optional[list[str]] = None
    secret_word: Optional[str] = None
    status: Optional[ListApprovalStatus] = None
    reviewer_note: Optional[str] = None
    seed: Optional[int] = None


class UpdateSecretWordRequest(BaseModel):
    secret_word: str = ""


class ImportJsonRequest(BaseModel):
    raw_json: str


class GenerateRequest(BaseModel):
    only_approved: bool = False
    formats: list[str] = ["MEDIA_CARTA", "A5"]


class ResetListsStatusRequest(BaseModel):
    status: ListApprovalStatus = ListApprovalStatus.BORRADOR
    theme_index: Optional[int] = None


class LoginRequest(BaseModel):
    email: str
    password: str


class AcceptInviteRequest(BaseModel):
    token: str
    name: str
    password: str


class SetPasswordRequest(BaseModel):
    password: str


class CreateInviteRequest(BaseModel):
    email: str
    name: str = ""
    role: UserRole = UserRole.REVISOR
    valid_days: int = 7


class UpdateUserRequest(BaseModel):
    role: Optional[UserRole] = None
    status: Optional[UserStatus] = None
    name: Optional[str] = None


class UpdateSettingsRequest(BaseModel):
    contact_email: Optional[str] = None
    anecdote_cta_text: Optional[str] = None


class UpdateAnecdoteRequest(BaseModel):
    enabled: Optional[bool] = None
    title: Optional[str] = None
    body: Optional[str] = None
    max_pages: Optional[int] = None


def _is_https_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return proto.lower() == "https"


def _resolve_optional_user(request: Request) -> Optional[UserRecord]:
    # 1. Verificación criptográfica de Cloudflare Access JWT si viene presente
    cf_jwt = request.headers.get("cf-access-jwt-assertion", "").strip()
    if cf_jwt:
        cf_user = auth.resolve_cloudflare_user(cf_jwt)
        if cf_user:
            return cf_user

    # 2. Sesión firmada propia (cookie HttpOnly)
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME, "")
    if cookie_token:
        cookie_user = auth.verify_session_token(cookie_token)
        if cookie_user:
            return cookie_user

    # 3. Modo local sin login: únicamente localhost directo SIN encabezados de proxy Cloudflare
    via_cloudflare = bool(request.headers.get("cf-connecting-ip") or request.headers.get("cf-ray"))
    client_host = request.client.host if request.client else ""
    is_local_direct = (client_host in ("127.0.0.1", "::1", "testclient")) and not via_cloudflare
    if is_local_direct and not auth.auth_required():
        return auth.get_user(auth.admin_email())

    return None


def require_user(request: Request) -> UserRecord:
    user = _resolve_optional_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Inicia sesión o acepta una invitación para acceder.")
    return user


def require_editor(user: UserRecord = Depends(require_user)) -> UserRecord:
    if user.role not in (UserRole.ADMIN, UserRole.EDITOR):
        raise HTTPException(
            status_code=403,
            detail="Tu rol de revisor solo permite revisar y aprobar listas.",
        )
    return user


def require_admin(user: UserRecord = Depends(require_user)) -> UserRecord:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Solo un administrador puede realizar esta acción.")
    return user


def _load_or_404(issue_id: str) -> Issue:
    try:
        return store.load_issue(issue_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _public_user_dict(user: UserRecord) -> dict:
    return {
        "email": user.email,
        "name": user.name,
        "role": user.role.value,
        "status": user.status.value,
        "has_password": bool(user.password_hash),
    }


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
@app.api_route("/login", methods=["GET", "HEAD"], response_class=HTMLResponse)
@app.api_route("/invite/{token}", methods=["GET", "HEAD"], response_class=HTMLResponse)
def index_page(token: str = "") -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/favicon.ico")
def favicon_ico() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "brand" / "favicon.ico"), media_type="image/x-icon")


@app.get("/api/health")
def api_health() -> dict:
    return {"ok": True}


# ==================== AUTH & ADMIN ====================


@app.get("/api/auth/me")
def api_auth_me(request: Request) -> dict:
    user = _resolve_optional_user(request)
    cf_jwt_present = bool(request.headers.get("cf-access-jwt-assertion"))
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME, "")
    has_session_cookie = bool(cookie_token and auth.verify_session_token(cookie_token))
    via_cloudflare = bool(request.headers.get("cf-connecting-ip") or request.headers.get("cf-ray"))
    return {
        "authenticated": user is not None,
        "user": _public_user_dict(user) if user else None,
        "auth_required": auth.auth_required(),
        "cf_access_enabled": bool(auth.cf_team_domain() and auth.cf_access_aud()),
        "cf_jwt_present": cf_jwt_present,
        "has_session_cookie": has_session_cookie,
        "external_request": via_cloudflare,
    }


@app.post("/api/auth/login")
def api_auth_login(req: LoginRequest, request: Request, response: Response) -> dict:
    user = auth.authenticate_password(req.email, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos, o cuenta suspendida.")
    token = auth.create_session_token(user.email)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
    )
    return {"user": _public_user_dict(user)}


@app.post("/api/auth/logout")
def api_auth_logout(response: Response) -> dict:
    response.delete_cookie(SESSION_COOKIE_NAME)
    return {"ok": True}


@app.get("/api/auth/invite/{token}")
def api_get_invite(token: str) -> dict:
    inv = auth.get_invitation(token)
    if not inv:
        raise HTTPException(status_code=404, detail="Esta invitación no es válida, ya fue usada o expiró.")
    return {
        "email": inv.email,
        "name": inv.name,
        "role": inv.role.value,
        "expires_at": inv.expires_at,
    }


@app.post("/api/auth/accept-invite")
def api_accept_invite(req: AcceptInviteRequest, request: Request, response: Response) -> dict:
    try:
        user = auth.accept_invitation(req.token, req.name, req.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    token = auth.create_session_token(user.email)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
    )
    return {"user": _public_user_dict(user)}


@app.post("/api/auth/set-password")
def api_set_password(req: SetPasswordRequest, user: UserRecord = Depends(require_user)) -> dict:
    try:
        auth.set_password(user.email, req.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True}


@app.get("/api/admin/users")
def api_admin_list_users(_: UserRecord = Depends(require_admin)) -> dict:
    return auth.list_users_and_invites()


@app.post("/api/admin/invitations")
def api_admin_create_invite(
    req: CreateInviteRequest, admin: UserRecord = Depends(require_admin)
) -> dict:
    try:
        return auth.create_invitation(
            email=req.email,
            name=req.name,
            role=req.role,
            created_by=admin.email,
            valid_days=req.valid_days,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/admin/invitations/{token}")
def api_admin_revoke_invite(token: str, _: UserRecord = Depends(require_admin)) -> dict:
    auth.revoke_invitation(token)
    return {"revoked": token}


@app.patch("/api/admin/users/{email}")
def api_admin_update_user(
    email: str, req: UpdateUserRequest, _: UserRecord = Depends(require_admin)
) -> dict:
    try:
        updated = auth.update_user(email, role=req.role, status=req.status, name=req.name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _public_user_dict(updated)


@app.get("/api/settings")
def api_get_settings(_: UserRecord = Depends(require_user)) -> dict:
    s = settings_store.load()
    return {
        **s.model_dump(mode="json"),
        "formatted_anecdote_cta": s.formatted_anecdote_cta(),
    }


@app.patch("/api/admin/settings")
def api_admin_update_settings(
    req: UpdateSettingsRequest, _: UserRecord = Depends(require_admin)
) -> dict:
    s = settings_store.load()
    if req.contact_email is not None:
        s.contact_email = req.contact_email.strip()
    if req.anecdote_cta_text is not None and req.anecdote_cta_text.strip():
        s.anecdote_cta_text = req.anecdote_cta_text.strip()
    settings_store.save(s)
    return {
        **s.model_dump(mode="json"),
        "formatted_anecdote_cta": s.formatted_anecdote_cta(),
    }


# ==================== ISSUES & WORKFLOW ====================


@app.get("/api/issues")
def api_list_issues(_: UserRecord = Depends(require_user)) -> list[dict]:
    return store.list_issues()


@app.post("/api/issues")
def api_create_issue(
    req: CreateIssueRequest, _: UserRecord = Depends(require_editor)
) -> dict:
    issue_id = f"num-{req.number:03d}-{slugify(req.title)[:24]}"
    if store.issue_file(issue_id).exists():
        raise HTTPException(status_code=409, detail=f"Ya existe un número con id '{issue_id}'.")
    issue = create_empty_issue(
        issue_id=issue_id,
        number=req.number,
        title=req.title.strip(),
        subtitle=req.subtitle.strip(),
        themes_titles=[t.strip() for t in req.themes if t.strip()] or None,
    )
    issue.edition_date = req.edition_date.strip()
    store.save_issue(issue)
    return issue.model_dump(mode="json")


@app.get("/api/issues/{issue_id}")
def api_get_issue(issue_id: str, _: UserRecord = Depends(require_user)) -> dict:
    issue = _load_or_404(issue_id)
    validation = validate_issue(issue)
    bundle = store.load_puzzles(issue_id)
    out_dir = store.output_dir(issue_id)
    pdf_a5_path = out_dir / "a5" / "preview" / f"{issue_id}-a5-preview.pdf"
    if not pdf_a5_path.exists():
        pdf_a5_path = out_dir / "preview" / f"{issue_id}-a5-preview.pdf"
    pdf_mc_path = out_dir / "media-carta" / "preview" / f"{issue_id}-media-carta-preview.pdf"
    ed_settings = settings_store.load()
    return {
        "issue": issue.model_dump(mode="json"),
        "validation": validation,
        "puzzles_count": len(bundle.puzzles) if bundle else 0,
        "generated_at": bundle.generated_at if bundle else None,
        "output_dir": str(out_dir.resolve()),
        "pdf_ready": pdf_a5_path.exists() or pdf_mc_path.exists(),
        "pdfs_ready": {
            "a5": pdf_a5_path.exists(),
            "media-carta": pdf_mc_path.exists(),
        },
        "editorial_settings": {
            **ed_settings.model_dump(mode="json"),
            "formatted_anecdote_cta": ed_settings.formatted_anecdote_cta(),
        },
    }


@app.patch("/api/issues/{issue_id}")
def api_update_issue(
    issue_id: str,
    req: UpdateIssueMetaRequest,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    for key in req.model_fields_set:
        value = getattr(req, key)
        if value is not None:
            setattr(issue, key, value)
    store.save_issue(issue)
    return issue.model_dump(mode="json")


@app.delete("/api/issues/{issue_id}")
def api_delete_issue(issue_id: str, _: UserRecord = Depends(require_admin)) -> dict:
    _load_or_404(issue_id)
    store.delete_issue(issue_id)
    return {"deleted": issue_id}


@app.patch("/api/issues/{issue_id}/themes/{theme_index}")
def api_update_theme(
    issue_id: str,
    theme_index: int,
    req: UpdateThemeRequest,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    for key, value in req.model_dump(exclude_none=True).items():
        setattr(theme, key, value)
    store.save_issue(issue)
    return theme.model_dump(mode="json")


@app.get("/api/issues/{issue_id}/themes/{theme_index}/epigraph-options")
def api_epigraph_options(
    issue_id: str,
    theme_index: int,
    seed: int = 0,
    include_wikiquote: bool = False,
    _: UserRecord = Depends(require_user),
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    return get_epigraph_options(theme, seed=seed, include_wikiquote=include_wikiquote)


@app.post("/api/issues/{issue_id}/themes/{theme_index}/epigraph-ai")
def api_epigraph_ai(
    issue_id: str,
    theme_index: int,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    try:
        return generate_ai_epigraphs_via_agy(issue, theme)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.patch("/api/issues/{issue_id}/themes/{theme_index}/lists/{list_index}")
def api_update_list(
    issue_id: str,
    theme_index: int,
    list_index: int,
    req: UpdateListRequest,
    _: UserRecord = Depends(require_user),
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    wl = next((l for l in theme.lists if l.index == list_index), None)
    if not wl:
        raise HTTPException(status_code=404, detail="Lista no encontrada.")

    if req.title is not None:
        wl.title = req.title.strip()
    if req.subtitle is not None:
        wl.subtitle = req.subtitle.strip()
    if req.words is not None:
        wl.words = [clean_display_word(w) for w in req.words if clean_display_word(w)]
    if req.secret_word is not None:
        wl.secret_word = clean_display_word(req.secret_word)
    if req.status is not None:
        wl.status = req.status
    if req.reviewer_note is not None:
        wl.reviewer_note = req.reviewer_note
    if req.seed is not None:
        wl.seed = req.seed

    store.save_issue(issue)
    alerts = validate_word_list(
        wl,
        theme_index=theme.index,
        grid_size=issue.specs.grid_size,
        words_per_list=issue.specs.words_per_list,
        words_per_puzzle=issue.specs.words_per_puzzle,
    )
    return {
        "list": wl.model_dump(mode="json"),
        "alerts": [a.model_dump() for a in alerts],
        "normalized_preview": [
            {"display": w, "grid": normalize_for_grid(w), "length": len(normalize_for_grid(w))}
            for w in wl.words
        ],
    }


@app.patch("/api/issues/{issue_id}/themes/{theme_index}/lists/{list_index}/secret-word")
def api_update_secret_word(
    issue_id: str,
    theme_index: int,
    list_index: int,
    req: UpdateSecretWordRequest,
    _: UserRecord = Depends(require_user),
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    wl = next((l for l in theme.lists if l.index == list_index), None)
    if not wl:
        raise HTTPException(status_code=404, detail="Lista no encontrada.")

    cleaned = clean_display_word(req.secret_word)
    if cleaned:
        gw = normalize_for_grid(cleaned)
        if not is_valid_grid_word(gw, min_len=3, max_len=issue.specs.grid_size):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"La palabra secreta '{cleaned}' no es válida: debe tener entre 3 y "
                    f"{issue.specs.grid_size} letras en español (sin espacios ni números; conserva Ñ)."
                ),
            )
    wl.secret_word = cleaned
    store.save_issue(issue)
    alerts = validate_word_list(
        wl,
        theme_index=theme.index,
        grid_size=issue.specs.grid_size,
        words_per_list=issue.specs.words_per_list,
        words_per_puzzle=issue.specs.words_per_puzzle,
    )
    return {
        "secret_word": wl.secret_word,
        "grid_word": normalize_for_grid(wl.secret_word) if wl.secret_word else "",
        "alerts": [a.model_dump() for a in alerts],
    }


@app.post("/api/issues/{issue_id}/themes/{theme_index}/approve-valid")
def api_approve_valid_in_theme(
    issue_id: str, theme_index: int, _: UserRecord = Depends(require_user)
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    approved = 0
    for wl in theme.lists:
        alerts = validate_word_list(
            wl,
            theme_index=theme.index,
            grid_size=issue.specs.grid_size,
            words_per_list=issue.specs.words_per_list,
            words_per_puzzle=issue.specs.words_per_puzzle,
        )
        if not any(a.level == "error" for a in alerts):
            wl.status = ListApprovalStatus.APROBADA
            approved += 1
    store.save_issue(issue)
    return {"approved": approved}


@app.post("/api/issues/{issue_id}/reset-lists-status")
def api_reset_lists_status(
    issue_id: str,
    req: ResetListsStatusRequest,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    changed = 0
    for theme in issue.themes:
        if req.theme_index is not None and theme.index != req.theme_index:
            continue
        for wl in theme.lists:
            wl.status = req.status
            changed += 1
    if req.theme_index is None and req.status != ListApprovalStatus.APROBADA:
        if issue.status == IssueStatus.EN_FORMACION:
            issue.status = IssueStatus.VISTO_BUENO
    store.save_issue(issue)
    return {"updated": changed, "status": req.status.value}


@app.get("/api/issues/{issue_id}/prompts/large/{theme_index}")
def api_prompt_large(
    issue_id: str, theme_index: int, _: UserRecord = Depends(require_editor)
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    return {"prompt": build_large_model_prompt(issue, theme)}


@app.get("/api/issues/{issue_id}/prompts/small")
def api_prompt_small(
    issue_id: str,
    theme_index: Optional[int] = None,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    return {"prompt": build_small_model_prompt(issue, theme_index=theme_index)}


@app.post("/api/issues/{issue_id}/import/theme/{theme_index}")
def api_import_theme(
    issue_id: str,
    theme_index: int,
    req: ImportJsonRequest,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    try:
        text = req.raw_json.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:])
        payload = json.loads(text)
        updated = apply_imported_theme_json(issue, theme_index, payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Error al importar JSON: {exc}") from exc
    store.save_issue(issue)
    return {"updated_lists": updated}


@app.post("/api/issues/{issue_id}/run/large-agy/{theme_index}")
def api_run_large_agy(
    issue_id: str, theme_index: int, _: UserRecord = Depends(require_editor)
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    try:
        result = run_large_model_via_agy(issue, theme)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    store.save_issue(issue)
    return result


@app.post("/api/issues/{issue_id}/run/small-api")
def api_run_small_api(
    issue_id: str,
    theme_index: Optional[int] = None,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    try:
        result = run_small_model_via_api(issue, theme_index=theme_index)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    store.save_issue(issue)
    return result


@app.post("/api/issues/{issue_id}/import/small-updates")
def api_import_small(
    issue_id: str,
    req: ImportJsonRequest,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    try:
        text = req.raw_json.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:])
        payload = json.loads(text)
        updated = apply_small_model_updates(issue, payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Error al aplicar parches JSON: {exc}") from exc
    store.save_issue(issue)
    return {"updated_lists": updated}


@app.get("/api/issues/{issue_id}/preview-list/{theme_index}/{list_index}")
def api_preview_single_list(
    issue_id: str,
    theme_index: int,
    list_index: int,
    solution: bool = False,
    seed: Optional[int] = None,
    _: UserRecord = Depends(require_user),
) -> dict:
    issue = _load_or_404(issue_id)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    wl = next((l for l in theme.lists if l.index == list_index), None)
    if not wl:
        raise HTTPException(status_code=404, detail="Lista no encontrada.")

    global_index = (theme_index - 1) * issue.specs.puzzles_per_theme + list_index
    wl_copy = wl.model_copy(deep=True)
    if seed is not None:
        wl_copy.seed = seed

    try:
        puzzle = generate_puzzle(
            word_list=wl_copy,
            theme=theme,
            global_index=global_index,
            grid_size=issue.specs.grid_size,
            words_per_puzzle=issue.specs.words_per_puzzle,
            allow_diagonals=issue.specs.allow_diagonals,
            allow_backwards=issue.specs.allow_backwards,
            base_seed=issue.specs.seed,
            difficulty=issue.specs.difficulty,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    svg = render_full_puzzle_page_svg(puzzle, issue, show_solution=solution)
    return {
        "svg": svg,
        "seed": puzzle.seed,
        "difficulty": puzzle.difficulty,
        "intersections": puzzle.intersections,
        "decoy_stats": puzzle.decoy_stats.model_dump(),
        "placed_words": [p.display_word for p in puzzle.placements],
        "secret_placement": (
            puzzle.secret_placement.model_dump() if puzzle.secret_placement else None
        ),
        "reserve_words": [r.model_dump() for r in puzzle.reserve_words],
    }


@app.post("/api/issues/{issue_id}/generate")
def api_generate_issue(
    issue_id: str,
    req: GenerateRequest,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    try:
        bundle = generate_issue_puzzles(issue, only_approved=req.only_approved)
        store.save_puzzles(bundle)
        result = export_issue_formats(
            issue, bundle, store.output_dir(issue.id), formats=req.formats
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@app.get("/api/issues/{issue_id}/svg/cover-main")
def api_svg_cover_main(
    issue_id: str,
    page_format: Optional[str] = None,
    _: UserRecord = Depends(require_user),
) -> Response:
    issue = _load_or_404(issue_id)
    if page_format:
        issue = issue_with_page_format(issue, page_format)
    return Response(content=render_main_cover_svg(issue), media_type="image/svg+xml")


@app.get("/api/issues/{issue_id}/svg/section/{theme_index}")
def api_svg_section_cover(
    issue_id: str,
    theme_index: int,
    page_format: Optional[str] = None,
    _: UserRecord = Depends(require_user),
) -> Response:
    issue = _load_or_404(issue_id)
    if page_format:
        issue = issue_with_page_format(issue, page_format)
    theme = next((t for t in issue.themes if t.index == theme_index), None)
    if not theme:
        raise HTTPException(status_code=404, detail="Tema no encontrado.")
    return Response(content=render_section_cover_svg(theme, issue), media_type="image/svg+xml")


@app.get("/api/issues/{issue_id}/svg/cover-solutions")
def api_svg_solutions_cover(
    issue_id: str,
    page_format: Optional[str] = None,
    _: UserRecord = Depends(require_user),
) -> Response:
    issue = _load_or_404(issue_id)
    if page_format:
        issue = issue_with_page_format(issue, page_format)
    return Response(content=render_solutions_cover_svg(issue), media_type="image/svg+xml")


@app.patch("/api/issues/{issue_id}/anecdote")
def api_update_anecdote(
    issue_id: str,
    req: UpdateAnecdoteRequest,
    _: UserRecord = Depends(require_editor),
) -> dict:
    issue = _load_or_404(issue_id)
    if req.enabled is not None:
        issue.anecdote.enabled = req.enabled
    if req.title is not None:
        issue.anecdote.title = req.title.strip()
    if req.body is not None:
        issue.anecdote.body = req.body.strip()
    if req.max_pages is not None:
        issue.anecdote.max_pages = max(1, min(3, int(req.max_pages)))
    store.save_issue(issue)
    pages_mc = len(
        paginate_anecdote_text(
            issue.anecdote.body, page_w=139.7, page_h=215.9, max_pages=issue.anecdote.max_pages
        )
    )
    pages_a5 = len(
        paginate_anecdote_text(
            issue.anecdote.body, page_w=148.0, page_h=210.0, max_pages=issue.anecdote.max_pages
        )
    )
    return {
        "anecdote": issue.anecdote.model_dump(mode="json"),
        "pages_media_carta": pages_mc,
        "pages_a5": pages_a5,
    }


@app.get("/api/issues/{issue_id}/svg/anecdote")
def api_svg_anecdote(
    issue_id: str,
    page_format: Optional[str] = None,
    _: UserRecord = Depends(require_user),
) -> dict:
    issue = _load_or_404(issue_id)
    if page_format:
        issue = issue_with_page_format(issue, page_format)
    cta_line = settings_store.load().formatted_anecdote_cta()
    svgs = render_anecdote_pages_svg(issue, cta_line=cta_line)
    return {"pages": svgs, "cta_line": cta_line, "count": len(svgs)}


@app.get("/api/issues/{issue_id}/svg/dotted-page")
def api_svg_dotted_page(
    issue_id: str,
    page_format: Optional[str] = None,
    _: UserRecord = Depends(require_user),
) -> Response:
    issue = _load_or_404(issue_id)
    if page_format:
        issue = issue_with_page_format(issue, page_format)
    return Response(
        content=render_dotted_notes_page_svg(
            page_w=issue.specs.page_width_mm,
            page_h=issue.specs.page_height_mm,
        ),
        media_type="image/svg+xml",
    )


@app.get("/api/issues/{issue_id}/svg/puzzle/{global_index}")
def api_svg_puzzle(
    issue_id: str,
    global_index: int,
    solution: bool = False,
    grid_only: bool = False,
    page_format: Optional[str] = None,
    _: UserRecord = Depends(require_user),
) -> Response:
    issue = _load_or_404(issue_id)
    if page_format:
        issue = issue_with_page_format(issue, page_format)
    preset = resolve_page_preset(issue.specs.page_size)
    bundle = store.load_puzzles(issue_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Aún no se han generado las sopas de este número.")
    puzzle = next((p for p in bundle.puzzles if p.global_index == global_index), None)
    if not puzzle:
        raise HTTPException(status_code=404, detail=f"No se encontró la sopa #{global_index}.")
    svg = (
        render_grid_only_svg(puzzle, size_mm=float(preset["grid_mm"]), show_solution=solution)
        if grid_only
        else render_full_puzzle_page_svg(puzzle, issue, show_solution=solution)
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/api/issues/{issue_id}/pdf")
def api_download_pdf(
    issue_id: str,
    page_format: str = "a5",
    _: UserRecord = Depends(require_user),
) -> FileResponse:
    _load_or_404(issue_id)
    preset = resolve_page_preset(page_format)
    slug = preset["slug"]
    pdf_path = store.output_dir(issue_id) / slug / "preview" / f"{issue_id}-{slug}-preview.pdf"
    if not pdf_path.exists() and slug == "a5":
        pdf_path = store.output_dir(issue_id) / "preview" / f"{issue_id}-a5-preview.pdf"
    if not pdf_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Aún no existe el PDF en formato {preset['label']}. Genera el paquete primero.",
        )
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=f"{issue_id}-{slug}-preview.pdf",
    )
