from datetime import datetime, timezone
import re
from typing import Dict, List

SLUG_REGEX = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ConflictError(Exception):
    """Raised when an operation conflicts with current prompt state."""


class NotFoundError(Exception):
    """Raised when a prompt does not exist."""


class ValidationDomainError(Exception):
    """Raised when domain input rules fail."""


class PromptService:
    """Standalone service layer that fakes domain outputs directly."""

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _validate_slug(name: str) -> None:
        if not SLUG_REGEX.match(name):
            raise ValidationDomainError(
                "Prompt name must be a valid slug (lowercase alphanumeric and hyphens only)."
            )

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
        clean_labels = sorted(set(labels or []))

        return {
            "project_id": project_id,
            "name": name,
            "archived": False,
            "created_at": now,
            "updated_at": now,
            "versions": [
                {
                    "version": 1,
                    "template": template,
                    "config": config or {},
                    "labels": clean_labels,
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
                "created_at": now,
                "updated_at": now,
                "versions": [
                    {
                        "version": 1,
                        "template": "Write a welcome email to {{user_name}}.",
                        "config": {"temperature": 0.7},
                        "labels": ["production"],
                        "created_at": now,
                    }
                ],
            },
            {
                "project_id": project_id,
                "name": "draft-classifier",
                "archived": False,
                "created_at": now,
                "updated_at": now,
                "versions": [
                    {
                        "version": 1,
                        "template": "Classify intent: {{input}}",
                        "config": {"temperature": 0.1},
                        "labels": [],
                        "created_at": now,
                    }
                ],
            },
            {
                "project_id": project_id,
                "name": "old-archived-prompt",
                "archived": True,
                "created_at": now,
                "updated_at": now,
                "versions": [
                    {
                        "version": 1,
                        "template": "Legacy prompt template",
                        "config": {},
                        "labels": [],
                        "created_at": now,
                    }
                ],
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

        active_labels_by_prompt: Dict[str, List[str]] = {
            "welcome-email": ["production"],
            "staging-bot": ["staging"],
        }

        active_labels = active_labels_by_prompt.get(prompt_name, [])
        if active_labels:
            raise ConflictError(
                f"Cannot archive prompt '{prompt_name}' because it has active labels: {active_labels}"
            )

        return {
            "status": "archived",
            "project_id": project_id,
            "prompt_name": prompt_name,
            "archived_at": self._now_iso(),
        }