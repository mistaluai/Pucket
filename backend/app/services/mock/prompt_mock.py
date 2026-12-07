from datetime import datetime, timezone
import re
from typing import Dict, List, Tuple

from services.errors import ConflictError, NotFoundError, ValidationDomainError

SLUG_REGEX = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class PromptService:
    """Standalone service layer that fakes domain outputs directly."""

    def __init__(self) -> None:
        # Models the prompt_labels table: (prompt_id, label_value) -> version_number.
        # The composite key enforces the unique constraint on (prompt_id, label_value),
        # so one label points to at most one version and PUT is an upsert.
        self._prompt_labels: Dict[Tuple[str, str], int] = {
            ("welcome-email", "production"): 1,
            ("staging-bot", "staging"): 1,
        }

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _validate_slug(name: str) -> None:
        if not SLUG_REGEX.match(name):
            raise ValidationDomainError(
                "Prompt name must be a valid slug (lowercase alphanumeric and hyphens only)."
            )

    def _upsert_label(self, prompt_id: str, label_value: str, version_number: int) -> None:
        """Upserts (prompt_id, label_value) -> version_number without mutating versions."""
        self._prompt_labels[(prompt_id, label_value)] = version_number

    def _get_labels_for_prompt(self, prompt_id: str) -> Dict[str, int]:
        """Returns {label_value: version_number} pointers for a prompt."""
        return {
            label: version
            for (pid, label), version in sorted(self._prompt_labels.items())
            if pid == prompt_id
        }

    def _has_active_labels(self, prompt_id: str) -> bool:
        """Checks whether any label points to this prompt (EXISTS query)."""
        return any(pid == prompt_id for pid, _ in self._prompt_labels)

    async def create_prompt_with_v1(
        self,
        project_id: str,
        name: str,
        template: str,
        config: Dict | None = None,
        labels: List[str] | None = None,
    ) -> dict:
        self._validate_slug(name)

        if name == "existing-prompt":
            raise ConflictError(f"Prompt '{name}' already exists in project '{project_id}'.")

        now = self._now_iso()
        for label in sorted(set(labels or [])):
            self._upsert_label(name, label, 1)

        return {
            "project_id": project_id,
            "name": name,
            "archived": False,
            "created_at": now,
            "updated_at": now,
            "labels": self._get_labels_for_prompt(name),
            "versions": [
                {
                    "version": 1,
                    "template": template,
                    "config": config or {},
                    "created_at": now,
                }
            ],
        }

    async def list_prompts(
        self,
        project_id: str,
        page: int = 1,
        page_size: int = 10,
        include_archived: bool = False,
    ) -> dict:
        now = self._now_iso()

        faked_prompts: List[dict] = [
            {
                "project_id": project_id,
                "name": "welcome-email",
                "archived": False,
                "latest_version": 1,
                "labels": self._get_labels_for_prompt("welcome-email"),
                "created_at": now,
                "updated_at": now,
            },
            {
                "project_id": project_id,
                "name": "draft-classifier",
                "archived": False,
                "latest_version": 1,
                "labels": self._get_labels_for_prompt("draft-classifier"),
                "created_at": now,
                "updated_at": now,
            },
            {
                "project_id": project_id,
                "name": "old-archived-prompt",
                "archived": True,
                "latest_version": 1,
                "labels": self._get_labels_for_prompt("old-archived-prompt"),
                "created_at": now,
                "updated_at": now,
            },
        ]

        items = [p for p in faked_prompts if include_archived or not p["archived"]]
        total = len(items)
        total_pages = (total + page_size - 1) // page_size if total > 0 else 1
        start = (page - 1) * page_size
        end = start + page_size

        return {
            "items": items[start:end],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    async def archive_prompt(self, project_id: str, prompt_name: str) -> dict:
        if prompt_name == "missing-prompt":
            raise NotFoundError(f"Prompt '{prompt_name}' not found in project '{project_id}'.")

        if self._has_active_labels(prompt_name):
            active_labels = list(self._get_labels_for_prompt(prompt_name).keys())
            raise ConflictError(
                f"Cannot archive prompt '{prompt_name}' because it has active labels: {active_labels}"
            )

        return {
            "status": "archived",
            "project_id": project_id,
            "prompt_name": prompt_name,
            "archived_at": self._now_iso(),
        }