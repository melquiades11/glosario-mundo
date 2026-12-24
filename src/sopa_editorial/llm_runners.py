"""Ejecutores automáticos para Nivel 2 (Modelo pequeño vía API) y Nivel 3 (Modelo grande vía agy CLI)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from .curation import (
    apply_imported_theme_json,
    apply_small_model_updates,
    build_large_model_prompt,
    build_small_model_prompt,
)
from .models import Issue, Theme

THEME_CURATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["theme_index", "epigraph", "lists"],
    "properties": {
        "theme_index": {"type": "integer"},
        "epigraph": {"type": "string"},
        "lists": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["index", "title", "words"],
                "properties": {
                    "index": {"type": "integer"},
                    "title": {"type": "string"},
                    "subtitle": {"type": "string"},
                    "words": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
            },
        },
    },
}


def _load_project_env() -> None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        env_path = parent / ".env"
        if env_path.exists():
            load_dotenv(env_path, override=False)
            return
    load_dotenv(override=False)


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if not text:
        raise ValueError("La respuesta del modelo llegó vacía.")
    # Quitar cercas ```json ... ``` si existen
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    elif not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def run_large_model_via_agy(
    issue: Issue,
    theme: Theme,
    model: str | None = None,
    effort: str | None = None,
    timeout_seconds: int = 240,
) -> dict[str, Any]:
    """Nivel 3: invoca `agy` CLI local en modo `--print` con esquema JSON estricto."""
    _load_project_env()
    agy_bin = os.getenv("AGY_BIN") or shutil.which("agy")
    if not agy_bin:
        raise RuntimeError(
            "No se encontró el binario `agy` en PATH. Define AGY_BIN en .env o instálalo."
        )

    prompt = build_large_model_prompt(issue, theme)
    chosen_model = model or os.getenv("AGY_LARGE_MODEL", "").strip()
    chosen_effort = effort or os.getenv("AGY_LARGE_EFFORT", "high").strip()

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", encoding="utf-8", delete=False
    ) as schema_file:
        json.dump(THEME_CURATION_SCHEMA, schema_file, ensure_ascii=False)
        schema_path = schema_file.name

    try:
        cmd = [
            agy_bin,
            "--print",
            "--disable-slash-commands",
            "--output-format",
            "text",
            "--json-schema",
            schema_path,
        ]
        if chosen_model:
            cmd.extend(["--model", chosen_model])
        if chosen_effort:
            cmd.extend(["--effort", chosen_effort])
        cmd.append(prompt)

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"agy CLI falló (código {proc.returncode}): {err_msg[:500]}")

        payload = _extract_json_object(proc.stdout)
        updated = apply_imported_theme_json(issue, theme.index, payload)
        return {
            "provider": "agy-cli",
            "model": chosen_model or "default",
            "theme_index": theme.index,
            "updated_lists": updated,
            "epigraph": theme.epigraph,
        }
    finally:
        Path(schema_path).unlink(missing_ok=True)


def run_small_model_via_api(
    issue: Issue,
    theme_index: int | None = None,
    timeout_seconds: int = 90,
) -> dict[str, Any]:
    """Nivel 2: invoca un modelo pequeño vía API (Gemini o OpenAI-compatible) para limpiar alertas."""
    _load_project_env()
    provider = os.getenv("SMALL_MODEL_PROVIDER", "gemini").strip().lower()
    api_key = os.getenv("SMALL_MODEL_API_KEY", "").strip()
    model_name = os.getenv("SMALL_MODEL_NAME", "").strip()
    base_url = os.getenv("SMALL_MODEL_BASE_URL", "").strip()

    if not api_key:
        raise RuntimeError(
            "Falta SMALL_MODEL_API_KEY en el entorno o archivo .env. Revisa .env.example."
        )

    prompt = build_small_model_prompt(issue, theme_index=theme_index)

    if provider == "gemini":
        model_id = model_name or "gemini-2.5-flash-lite"
        url = (
            base_url
            or f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={api_key}"
        )
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Error API Gemini ({exc.code}): {detail[:400]}") from exc
        raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
    elif provider in ("openai", "openai-compatible"):
        model_id = model_name or "gpt-4o-mini"
        endpoint = (base_url.rstrip("/") if base_url else "https://api.openai.com/v1") + "/chat/completions"
        body = {
            "model": model_id,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": "Eres un corrector técnico de listas léxicas en español. Devuelve solo JSON válido.",
                },
                {"role": "user", "content": prompt},
            ],
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Error API OpenAI-compatible ({exc.code}): {detail[:400]}") from exc
        raw_text = data["choices"][0]["message"]["content"]
    else:
        raise ValueError(
            f"SMALL_MODEL_PROVIDER '{provider}' no soportado. Usa 'gemini' u 'openai'."
        )

    payload = _extract_json_object(raw_text)
    updated = apply_small_model_updates(issue, payload)
    return {
        "provider": provider,
        "model": model_id,
        "updated_lists": updated,
    }
