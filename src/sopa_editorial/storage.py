"""Persistencia basada en archivos YAML/JSON en `issues/<issue-id>/`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import yaml

from .models import GeneratedIssueBundle, Issue, ListApprovalStatus


def default_issues_root() -> Path:
    """Localiza la carpeta `issues/` relativa a la raíz del proyecto."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists():
            root = parent / "issues"
            root.mkdir(parents=True, exist_ok=True)
            return root
    root = Path.cwd() / "issues"
    root.mkdir(parents=True, exist_ok=True)
    return root


class IssueStore:
    def __init__(self, issues_root: Optional[Path] = None) -> None:
        self.root = Path(issues_root) if issues_root else default_issues_root()
        self.root.mkdir(parents=True, exist_ok=True)

    def issue_dir(self, issue_id: str) -> Path:
        return self.root / issue_id

    def issue_file(self, issue_id: str) -> Path:
        return self.issue_dir(issue_id) / "issue.yaml"

    def puzzles_file(self, issue_id: str) -> Path:
        return self.issue_dir(issue_id) / "puzzles.json"

    def output_dir(self, issue_id: str) -> Path:
        return self.issue_dir(issue_id) / "output"

    def list_issues(self) -> list[dict]:
        """Devuelve el catálogo completo de números con métricas de avance."""
        summaries: list[dict] = []
        for path in sorted(self.root.iterdir()):
            yaml_path = path / "issue.yaml"
            if not path.is_dir() or not yaml_path.exists():
                continue
            issue = self.load_issue(path.name)
            total_lists = sum(len(t.lists) for t in issue.themes)
            approved_lists = sum(
                1
                for t in issue.themes
                for wl in t.lists
                if wl.status == ListApprovalStatus.APROBADA
            )
            curated_lists = sum(
                1 for t in issue.themes for wl in t.lists if len(wl.words) >= issue.specs.words_per_puzzle
            )
            puzzles_generated = self.puzzles_file(issue.id).exists()
            out_dir = self.output_dir(issue.id)
            pdf_a5 = (out_dir / "a5" / "preview" / f"{issue.id}-a5-preview.pdf").exists() or (
                out_dir / "preview" / f"{issue.id}-a5-preview.pdf"
            ).exists()
            pdf_mc = (out_dir / "media-carta" / "preview" / f"{issue.id}-media-carta-preview.pdf").exists()
            pdf_exists = pdf_a5 or pdf_mc

            summaries.append(
                {
                    "id": issue.id,
                    "number": issue.number,
                    "title": issue.title,
                    "subtitle": issue.subtitle,
                    "status": issue.status.value,
                    "edition_date": issue.edition_date,
                    "isbn": issue.isbn,
                    "sku": issue.sku,
                    "price": issue.price,
                    "links": issue.links.model_dump(),
                    "notes": issue.notes,
                    "total_lists": total_lists,
                    "curated_lists": curated_lists,
                    "approved_lists": approved_lists,
                    "puzzles_generated": puzzles_generated,
                    "pdf_ready": pdf_exists,
                    "updated_at": issue.updated_at,
                }
            )
        summaries.sort(key=lambda item: (-item["number"], item["id"]))
        return summaries

    def load_issue(self, issue_id: str) -> Issue:
        path = self.issue_file(issue_id)
        if not path.exists():
            raise FileNotFoundError(f"No existe el número '{issue_id}'.")
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return Issue.model_validate(data)

    def save_issue(self, issue: Issue) -> Path:
        issue.touch()
        folder = self.issue_dir(issue.id)
        folder.mkdir(parents=True, exist_ok=True)
        path = self.issue_file(issue.id)
        dumped = yaml.safe_dump(
            issue.model_dump(mode="json"),
            allow_unicode=True,
            sort_keys=False,
            width=100,
        )
        path.write_text(dumped, encoding="utf-8")
        return path

    def delete_issue(self, issue_id: str) -> None:
        import shutil

        folder = self.issue_dir(issue_id)
        if folder.exists():
            shutil.rmtree(folder)

    def save_puzzles(self, bundle: GeneratedIssueBundle) -> Path:
        folder = self.issue_dir(bundle.issue_id)
        folder.mkdir(parents=True, exist_ok=True)
        path = self.puzzles_file(bundle.issue_id)
        path.write_text(
            json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    def load_puzzles(self, issue_id: str) -> Optional[GeneratedIssueBundle]:
        path = self.puzzles_file(issue_id)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return GeneratedIssueBundle.model_validate(data)
