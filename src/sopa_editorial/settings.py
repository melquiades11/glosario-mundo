"""Configuración editorial global (correo de contacto para anécdotas y textos institucionales)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel

from .storage import default_issues_root


class EditorialSettings(BaseModel):
    contact_email: str = ""
    anecdote_cta_text: str = "Comparte tus anécdotas a nuestro correo"

    def formatted_anecdote_cta(self) -> str:
        prefix = (self.anecdote_cta_text or "Comparte tus anécdotas a nuestro correo").strip().rstrip(":.")
        email = self.contact_email.strip()
        if email:
            return f"{prefix}: {email}"
        return f"{prefix}."


class SettingsStore:
    def __init__(self, issues_root: Optional[Path] = None) -> None:
        self.root = Path(issues_root) if issues_root else default_issues_root()
        self.path = self.root / "editorial.yaml"

    def load(self) -> EditorialSettings:
        if not self.path.exists():
            return EditorialSettings()
        data = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        return EditorialSettings.model_validate(data)

    def save(self, settings: EditorialSettings) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        dumped = yaml.safe_dump(
            settings.model_dump(mode="json"),
            allow_unicode=True,
            sort_keys=False,
        )
        self.path.write_text(dumped, encoding="utf-8")
        return self.path
