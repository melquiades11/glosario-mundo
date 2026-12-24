"""Autenticación por invitación, roles (RBAC), sesiones firmadas y verificación JWT de Cloudflare Access."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Optional

import jwt
from dotenv import load_dotenv
from jwt import PyJWKClient
from pydantic import BaseModel, Field

SESSION_COOKIE_NAME = "glosario_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 14  # 14 días


class UserRole(str, Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    REVISOR = "revisor"


class UserStatus(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class UserRecord(BaseModel):
    email: str
    name: str
    role: UserRole = UserRole.REVISOR
    status: UserStatus = UserStatus.ACTIVE
    password_hash: str = ""
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    last_login: str = ""


class InvitationRecord(BaseModel):
    token: str
    email: str
    name: str = ""
    role: UserRole = UserRole.REVISOR
    created_by: str = ""
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    expires_at: str
    accepted_at: str = ""


class AuthDatabase(BaseModel):
    users: list[UserRecord] = Field(default_factory=list)
    invitations: list[InvitationRecord] = Field(default_factory=list)


def _project_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists():
            return parent
    return Path.cwd()


def load_env() -> None:
    env_path = _project_root() / ".env"
    if env_path.exists():
        load_dotenv(env_path, override=False)
    else:
        load_dotenv(override=False)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    try:
        _, salt_b64, dk_b64 = stored_hash.split("$", 2)
        salt = base64.urlsafe_b64decode(salt_b64.encode())
        expected = base64.urlsafe_b64decode(dk_b64.encode())
        candidate = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(candidate, expected)
    except Exception:
        return False


class AuthManager:
    """Almacén local de usuarios/invitaciones + verificación de sesión y Cloudflare Access JWT."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        load_env()
        self.data_dir = Path(data_dir) if data_dir else (_project_root() / "data")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "users.json"
        self.secret_path = self.data_dir / ".session_secret"
        self._jwks_client: Optional[PyJWKClient] = None
        self._jwks_domain: str = ""
        self._ensure_bootstrap()

    def auth_required(self) -> bool:
        load_env()
        return os.getenv("AUTH_REQUIRED", "false").strip().lower() in ("1", "true", "yes", "on")

    def public_url(self) -> str:
        load_env()
        return os.getenv("PUBLIC_URL", "http://127.0.0.1:8123").rstrip("/")

    def cf_team_domain(self) -> str:
        load_env()
        return os.getenv("CF_ACCESS_TEAM_DOMAIN", "").strip().removeprefix("https://").rstrip("/")

    def cf_access_aud(self) -> str:
        load_env()
        return os.getenv("CF_ACCESS_AUD", "").strip()

    def admin_email(self) -> str:
        load_env()
        return os.getenv("ADMIN_EMAIL", "oscar.isaac@gmail.com").strip().lower()

    def admin_name(self) -> str:
        load_env()
        return os.getenv("ADMIN_NAME", "Oscar Isaac").strip()

    def _get_session_secret(self) -> bytes:
        load_env()
        env_secret = os.getenv("SESSION_SECRET", "").strip()
        if env_secret:
            return env_secret.encode("utf-8")
        if self.secret_path.exists():
            return self.secret_path.read_text(encoding="utf-8").strip().encode("utf-8")
        generated = secrets.token_urlsafe(48)
        self.secret_path.write_text(generated, encoding="utf-8")
        try:
            self.secret_path.chmod(0o600)
        except OSError:
            pass
        return generated.encode("utf-8")

    def _load_db(self) -> AuthDatabase:
        if not self.db_path.exists():
            return AuthDatabase()
        data = json.loads(self.db_path.read_text(encoding="utf-8"))
        return AuthDatabase.model_validate(data)

    def _save_db(self, db: AuthDatabase) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.write_text(
            json.dumps(db.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        try:
            self.db_path.chmod(0o600)
        except OSError:
            pass

    def _ensure_bootstrap(self) -> None:
        db = self._load_db()
        admin_em = self.admin_email()
        if not any(u.email.lower() == admin_em for u in db.users):
            db.users.append(
                UserRecord(
                    email=admin_em,
                    name=self.admin_name(),
                    role=UserRole.ADMIN,
                    status=UserStatus.ACTIVE,
                )
            )
            self._save_db(db)

    def get_user(self, email: str) -> Optional[UserRecord]:
        norm = email.strip().lower()
        db = self._load_db()
        return next((u for u in db.users if u.email.lower() == norm), None)

    def list_users_and_invites(self) -> dict:
        db = self._load_db()
        safe_users = [
            {
                "email": u.email,
                "name": u.name,
                "role": u.role.value,
                "status": u.status.value,
                "has_password": bool(u.password_hash),
                "created_at": u.created_at,
                "last_login": u.last_login,
            }
            for u in db.users
        ]
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        invites = [
            {
                "token": inv.token,
                "email": inv.email,
                "name": inv.name,
                "role": inv.role.value,
                "created_by": inv.created_by,
                "created_at": inv.created_at,
                "expires_at": inv.expires_at,
                "accepted_at": inv.accepted_at,
                "expired": inv.expires_at < now_iso,
                "invite_url": f"{self.public_url()}/invite/{inv.token}",
            }
            for inv in db.invitations
            if not inv.accepted_at
        ]
        return {
            "users": safe_users,
            "invitations": invites,
            "security": {
                "auth_required": self.auth_required(),
                "cf_access_enabled": bool(self.cf_team_domain() and self.cf_access_aud()),
                "cf_team_domain": self.cf_team_domain(),
                "public_url": self.public_url(),
            },
        }

    def create_invitation(
        self,
        email: str,
        name: str,
        role: UserRole,
        created_by: str,
        valid_days: int = 7,
    ) -> dict:
        norm = email.strip().lower()
        if not norm or "@" not in norm:
            raise ValueError("Ingresa un correo electrónico válido.")
        db = self._load_db()
        if any(u.email.lower() == norm and u.status == UserStatus.ACTIVE for u in db.users):
            raise ValueError(f"'{norm}' ya es un miembro activo del equipo.")

        # Reemplazar invitación pendiente previa del mismo correo
        db.invitations = [i for i in db.invitations if not (i.email.lower() == norm and not i.accepted_at)]
        token = secrets.token_urlsafe(24)
        expires = (datetime.now(timezone.utc) + timedelta(days=valid_days)).isoformat(timespec="seconds")
        inv = InvitationRecord(
            token=token,
            email=norm,
            name=name.strip() or norm.split("@")[0],
            role=role,
            created_by=created_by,
            expires_at=expires,
        )
        db.invitations.append(inv)
        self._save_db(db)
        return {
            **inv.model_dump(mode="json"),
            "invite_url": f"{self.public_url()}/invite/{token}",
        }

    def get_invitation(self, token: str) -> Optional[InvitationRecord]:
        db = self._load_db()
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for inv in db.invitations:
            if inv.token == token and not inv.accepted_at and inv.expires_at >= now_iso:
                return inv
        return None

    def accept_invitation(self, token: str, name: str, password: str) -> UserRecord:
        db = self._load_db()
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        inv = next(
            (i for i in db.invitations if i.token == token and not i.accepted_at and i.expires_at >= now_iso),
            None,
        )
        if not inv:
            raise ValueError("La invitación no existe, ya fue usada o expiró.")
        if len(password.strip()) < 8:
            raise ValueError("La contraseña debe tener al menos 8 caracteres.")

        existing = next((u for u in db.users if u.email.lower() == inv.email.lower()), None)
        if existing:
            existing.name = name.strip() or existing.name
            existing.role = inv.role
            existing.status = UserStatus.ACTIVE
            existing.password_hash = hash_password(password.strip())
            existing.last_login = now_iso
            user = existing
        else:
            user = UserRecord(
                email=inv.email.lower(),
                name=name.strip() or inv.name or inv.email.split("@")[0],
                role=inv.role,
                status=UserStatus.ACTIVE,
                password_hash=hash_password(password.strip()),
                last_login=now_iso,
            )
            db.users.append(user)

        inv.accepted_at = now_iso
        self._save_db(db)
        return user

    def revoke_invitation(self, token: str) -> None:
        db = self._load_db()
        db.invitations = [i for i in db.invitations if i.token != token]
        self._save_db(db)

    def update_user(
        self,
        email: str,
        role: Optional[UserRole] = None,
        status: Optional[UserStatus] = None,
        name: Optional[str] = None,
    ) -> UserRecord:
        norm = email.strip().lower()
        db = self._load_db()
        user = next((u for u in db.users if u.email.lower() == norm), None)
        if not user:
            raise KeyError(f"Usuario '{norm}' no encontrado.")
        if norm == self.admin_email() and (status == UserStatus.SUSPENDED or (role and role != UserRole.ADMIN)):
            raise ValueError("No puedes degradar ni suspender al administrador principal.")
        if role is not None:
            user.role = role
        if status is not None:
            user.status = status
        if name is not None and name.strip():
            user.name = name.strip()
        self._save_db(db)
        return user

    def set_password(self, email: str, password: str) -> None:
        if len(password.strip()) < 8:
            raise ValueError("La contraseña debe tener al menos 8 caracteres.")
        norm = email.strip().lower()
        db = self._load_db()
        user = next((u for u in db.users if u.email.lower() == norm), None)
        if not user:
            raise KeyError(f"Usuario '{norm}' no encontrado.")
        user.password_hash = hash_password(password.strip())
        self._save_db(db)

    def authenticate_password(self, email: str, password: str) -> Optional[UserRecord]:
        norm = email.strip().lower()
        db = self._load_db()
        user = next((u for u in db.users if u.email.lower() == norm), None)
        if not user or user.status != UserStatus.ACTIVE:
            return None
        if not verify_password(password, user.password_hash):
            return None
        user.last_login = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._save_db(db)
        return user

    def create_session_token(self, email: str) -> str:
        payload = {
            "sub": email.strip().lower(),
            "exp": int(time.time()) + SESSION_TTL_SECONDS,
        }
        raw = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
        sig = hmac.new(self._get_session_secret(), raw.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{raw}.{sig}"

    def verify_session_token(self, token: str) -> Optional[UserRecord]:
        if not token or "." not in token:
            return None
        try:
            raw, sig = token.split(".", 1)
            expected = hmac.new(
                self._get_session_secret(), raw.encode("ascii"), hashlib.sha256
            ).hexdigest()
            if not hmac.compare_digest(sig, expected):
                return None
            payload = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
            if int(payload.get("exp", 0)) < int(time.time()):
                return None
            user = self.get_user(payload.get("sub", ""))
            if not user or user.status != UserStatus.ACTIVE:
                return None
            return user
        except Exception:
            return None

    def verify_cloudflare_access_jwt(self, jwt_token: str) -> Optional[str]:
        """Verifica criptográficamente el JWT Cf-Access-Jwt-Assertion contra las llaves públicas de Cloudflare."""
        team_domain = self.cf_team_domain()
        aud = self.cf_access_aud()
        if not jwt_token or not team_domain or not aud:
            return None
        try:
            if self._jwks_client is None or self._jwks_domain != team_domain:
                self._jwks_domain = team_domain
                self._jwks_client = PyJWKClient(
                    f"https://{team_domain}/cdn-cgi/access/certs",
                    cache_keys=True,
                )
            signing_key = self._jwks_client.get_signing_key_from_jwt(jwt_token)
            decoded = jwt.decode(
                jwt_token,
                signing_key.key,
                algorithms=["RS256"],
                audience=aud,
                issuer=f"https://{team_domain}",
            )
            email = str(decoded.get("email", "")).strip().lower()
            return email or None
        except Exception:
            return None

    def resolve_cloudflare_user(self, jwt_token: str) -> Optional[UserRecord]:
        """Resuelve un usuario verificado por Cloudflare Access (auto-acepta si tenía invitación vigente)."""
        email = self.verify_cloudflare_access_jwt(jwt_token)
        if not email:
            return None
        db = self._load_db()
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        user = next((u for u in db.users if u.email.lower() == email), None)
        if user:
            if user.status != UserStatus.ACTIVE:
                return None
            user.last_login = now_iso
            self._save_db(db)
            return user

        # Si el correo tenía invitación pendiente en el panel de admin, auto-activar
        inv = next(
            (i for i in db.invitations if i.email.lower() == email and not i.accepted_at and i.expires_at >= now_iso),
            None,
        )
        if inv:
            new_user = UserRecord(
                email=email,
                name=inv.name or email.split("@")[0],
                role=inv.role,
                status=UserStatus.ACTIVE,
                last_login=now_iso,
            )
            db.users.append(new_user)
            inv.accepted_at = now_iso
            self._save_db(db)
            return new_user
        return None
