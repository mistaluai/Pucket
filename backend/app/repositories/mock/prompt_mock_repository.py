from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from uuid import uuid4
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.interfaces.repositories.errors import DuplicateEntityError


@dataclass
class PromptRecord:
    """In-memory representation of a prompt belonging to a project."""

    id: str
    project_id: str
    name: str
    archived: bool
    latest_version: int
    created_at: datetime
    updated_at: datetime
    archived_at: Optional[datetime] = None


@dataclass(frozen=True)
class PromptVersionRecord:
    """Immutable snapshot of a single prompt version."""

    id: str
    prompt_id: str
    project_id: str
    prompt_name: str
    version_number: int
    template: str
    config: Dict[str, Any] = field(default_factory=dict)
    change_summary: Optional[str] = None
    created_by: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class DuplicatePromptError(DuplicateEntityError):
    """Raised when a prompt with the same name already exists in a project."""


class MockPromptRepository:
    """Shared in-memory mock repository for prompts, versions, and labels."""

    def __init__(self) -> None:
        self._prompts: Dict[str, PromptRecord] = {}
        self._prompt_index: Dict[Tuple[str, str], str] = {}
        self._versions: Dict[str, List[PromptVersionRecord]] = {}
        # Composite key (prompt_id, label_value) -> version_number
        self._prompt_labels: Dict[Tuple[str, str], int] = {}
        self._seed_data()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _copy_prompt(record: PromptRecord) -> PromptRecord:
        return PromptRecord(
            id=record.id,
            project_id=record.project_id,
            name=record.name,
            archived=record.archived,
            latest_version=record.latest_version,
            created_at=record.created_at,
            updated_at=record.updated_at,
            archived_at=record.archived_at,
        )

    @staticmethod
    def _copy_version(record: PromptVersionRecord) -> PromptVersionRecord:
        return PromptVersionRecord(
            id=record.id,
            prompt_id=record.prompt_id,
            project_id=record.project_id,
            prompt_name=record.prompt_name,
            version_number=record.version_number,
            template=record.template,
            config=deepcopy(record.config),
            change_summary=record.change_summary,
            created_by=record.created_by,
            created_at=record.created_at,
        )

    def reset(self) -> None:
        """Restore the repository to its initial seeded state."""
        self._prompts.clear()
        self._prompt_index.clear()
        self._versions.clear()
        self._prompt_labels.clear()
        self._seed_data()

    def _seed_data(self) -> None:
        """Populate shared mock prompts, versions, and labels."""
        project_id = SEED_PROJECT_ID

        self.create_prompt(
            project_id=project_id,
            name="welcome-email",
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        )
        self.create_prompt_version(
            project_id=project_id,
            prompt_name="welcome-email",
            template="Welcome {{user_name}}! Thanks for joining {{company}}.",
            config={"model": "gpt-4.1", "temperature": 0.4, "max_tokens": 500},
            change_summary="Initial prompt version",
            created_by=str(SEED_OWNER_ID),
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            version_id="version-welcome-001",
        )
        self.upsert_label(project_id, "welcome-email", "production", 1)

        self.create_prompt(
            project_id=project_id,
            name="draft-classifier",
            created_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
        )
        self.create_prompt_version(
            project_id=project_id,
            prompt_name="draft-classifier",
            template="Classify the following draft into support, sales, or billing:\n\n{{text}}",
            config={"model": "gpt-4.1-mini", "temperature": 0.0, "max_tokens": 200},
            change_summary="Initial prompt version",
            created_by=str(SEED_OWNER_ID),
            created_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
            version_id="version-draft-001",
        )

        self.create_prompt(
            project_id=project_id,
            name="code-reviewer",
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        )
        self.create_prompt_version(
            project_id=project_id,
            prompt_name="code-reviewer",
            template="Review this diff: {{diff}}",
            config={"model": "gpt-4.1", "temperature": 0.5, "max_tokens": 1000},
            change_summary="Initial prompt version",
            created_by=str(SEED_OWNER_ID),
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            version_id="version-001",
        )
        self.create_prompt_version(
            project_id=project_id,
            prompt_name="code-reviewer",
            template=(
                "You are an expert Python code reviewer. " "Review this diff: {{diff}}"
            ),
            config={"model": "gpt-4.1", "temperature": 0.3, "max_tokens": 2000},
            change_summary="Improved review instructions",
            created_by=str(SEED_OWNER_ID),
            created_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
            version_id="version-002",
        )

        archived_at = datetime(2026, 12, 3, tzinfo=timezone.utc)
        self.create_prompt(
            project_id=project_id,
            name="old-archived-prompt",
            created_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
            archived=True,
            archived_at=archived_at,
        )
        self.create_prompt_version(
            project_id=project_id,
            prompt_name="old-archived-prompt",
            template="Legacy prompt template: {{input}}",
            config={"model": "gpt-4o-mini", "temperature": 0.7, "max_tokens": 800},
            change_summary="Initial prompt version",
            created_by=str(SEED_OWNER_ID),
            created_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
            version_id="version-archived-001",
        )
        # Preserve archived_at timestamp as updated_at after seeding its v1 snapshot
        archived_prompt_id = self._prompt_index[(project_id, "old-archived-prompt")]
        self._prompts[archived_prompt_id].updated_at = archived_at

        self.create_prompt(
            project_id=project_id,
            name="staging-bot",
            created_at=datetime(2026, 12, 4, tzinfo=timezone.utc),
        )
        self.create_prompt_version(
            project_id=project_id,
            prompt_name="staging-bot",
            template="Respond to staging user query: {{query}}",
            config={"model": "gpt-4.1", "temperature": 0.2, "max_tokens": 1000},
            change_summary="Initial prompt version",
            created_by=str(SEED_OWNER_ID),
            created_at=datetime(2026, 12, 4, tzinfo=timezone.utc),
            version_id="version-staging-001",
        )
        self.upsert_label(project_id, "staging-bot", "staging", 1)

    def create_prompt(
        self,
        project_id: str,
        name: str,
        created_at: Optional[datetime] = None,
        archived: bool = False,
        archived_at: Optional[datetime] = None,
    ) -> PromptRecord:
        """Create and store a new prompt record scoped to a project."""
        key = (project_id, name)
        if key in self._prompt_index:
            raise DuplicatePromptError(
                f"Prompt '{name}' already exists in project '{project_id}'."
            )

        timestamp = created_at or self._now()
        prompt_id = str(uuid4())
        record = PromptRecord(
            id=prompt_id,
            project_id=project_id,
            name=name,
            archived=archived,
            latest_version=0,
            created_at=timestamp,
            updated_at=archived_at or timestamp,
            archived_at=archived_at,
        )
        self._prompts[prompt_id] = record
        self._prompt_index[key] = prompt_id
        self._versions[prompt_id] = []
        return self._copy_prompt(record)

    def get_prompt(self, project_id: str, prompt_name: str) -> Optional[PromptRecord]:
        """Retrieve a prompt by project ID and prompt name."""
        prompt_id = self._prompt_index.get((project_id, prompt_name))
        if prompt_id is None:
            return None
        return self._copy_prompt(self._prompts[prompt_id])

    def list_prompts(
        self,
        project_id: str,
        page: int = 1,
        page_size: int = 10,
        include_archived: bool = False,
    ) -> Tuple[List[PromptRecord], int]:
        """Return paginated prompts for a project along with total matching count."""
        matching = [
            self._copy_prompt(prompt)
            for prompt in self._prompts.values()
            if prompt.project_id == project_id
            and (include_archived or not prompt.archived)
        ]
        total = len(matching)
        start = (page - 1) * page_size
        end = start + page_size
        return matching[start:end], total

    def archive_prompt(
        self,
        project_id: str,
        prompt_name: str,
        archived_at: Optional[datetime] = None,
    ) -> Optional[PromptRecord]:
        """Mark a prompt as archived while preserving its version history."""
        prompt_id = self._prompt_index.get((project_id, prompt_name))
        if prompt_id is None:
            return None

        record = self._prompts[prompt_id]
        if not record.archived:
            timestamp = archived_at or self._now()
            record.archived = True
            record.archived_at = record.archived_at or timestamp
            record.updated_at = timestamp
        return self._copy_prompt(record)

    def create_prompt_version(
        self,
        project_id: str,
        prompt_name: str,
        template: str,
        config: Optional[Dict[str, Any]] = None,
        change_summary: Optional[str] = None,
        created_by: Optional[str] = None,
        created_at: Optional[datetime] = None,
        version_id: Optional[str] = None,
    ) -> PromptVersionRecord:
        """Append a new immutable version to an existing prompt."""
        prompt_id = self._prompt_index.get((project_id, prompt_name))
        if prompt_id is None:
            raise KeyError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )

        prompt = self._prompts[prompt_id]
        versions = self._versions[prompt_id]
        next_version = max((v.version_number for v in versions), default=0) + 1
        timestamp = created_at or self._now()

        new_version = PromptVersionRecord(
            id=version_id or str(uuid4()),
            prompt_id=prompt_id,
            project_id=project_id,
            prompt_name=prompt_name,
            version_number=next_version,
            template=template,
            config=deepcopy(config) if config is not None else {},
            change_summary=change_summary,
            created_by=created_by,
            created_at=timestamp,
        )
        versions.append(new_version)
        prompt.latest_version = next_version
        prompt.updated_at = timestamp
        return self._copy_version(new_version)

    def get_prompt_version(
        self,
        project_id: str,
        prompt_name: str,
        version_number: int,
    ) -> Optional[PromptVersionRecord]:
        """Retrieve a specific immutable version for a prompt."""
        prompt_id = self._prompt_index.get((project_id, prompt_name))
        if prompt_id is None:
            return None

        for version in self._versions[prompt_id]:
            if version.version_number == version_number:
                return self._copy_version(version)
        return None

    def get_prompt_version_by_id(
        self, version_id: str
    ) -> Optional[PromptVersionRecord]:
        """Retrieve a prompt version by its stable version ID."""
        for versions in self._versions.values():
            for version in versions:
                if version.id == version_id:
                    return self._copy_version(version)
        return None

    def list_prompt_versions(
        self,
        project_id: str,
        prompt_name: str,
        page: int = 1,
        page_size: int = 20,
    ) -> Tuple[List[PromptVersionRecord], int]:
        """Return paginated version history sorted newest-first along with total count."""
        prompt_id = self._prompt_index.get((project_id, prompt_name))
        if prompt_id is None:
            return [], 0

        sorted_versions = sorted(
            self._versions[prompt_id],
            key=lambda version: version.version_number,
            reverse=True,
        )
        total = len(sorted_versions)
        start = (page - 1) * page_size
        end = start + page_size
        return [self._copy_version(v) for v in sorted_versions[start:end]], total

    def get_latest_version_number(self, project_id: str, prompt_name: str) -> int:
        """Return the highest version number for a prompt, or 0 if none exist."""
        prompt_id = self._prompt_index.get((project_id, prompt_name))
        if prompt_id is None:
            return 0
        return max((v.version_number for v in self._versions[prompt_id]), default=0)

    def upsert_label(
        self,
        project_id: str,
        prompt_name: str,
        label_value: str,
        version_number: int,
    ) -> None:
        """Associate a label with a specific version number on an existing prompt."""
        prompt_id = self._prompt_index.get((project_id, prompt_name))
        if prompt_id is None:
            raise KeyError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        self._prompt_labels[(prompt_id, label_value)] = version_number

    def get_labels_for_prompt(
        self, project_id: str, prompt_name: str
    ) -> Dict[str, int]:
        """Return {label_value: version_number} pointers for a prompt."""
        prompt_id = self._prompt_index.get((project_id, prompt_name))
        if prompt_id is None:
            return {}
        return {
            label: version
            for (pid, label), version in sorted(self._prompt_labels.items())
            if pid == prompt_id
        }

    def has_active_labels(self, project_id: str, prompt_name: str) -> bool:
        """Return True if any label currently points to this prompt."""
        prompt_id = self._prompt_index.get((project_id, prompt_name))
        if prompt_id is None:
            return False
        return any(pid == prompt_id for pid, _ in self._prompt_labels)

    def delete_label(
        self,
        project_id: str,
        prompt_name: str,
        label_value: str,
    ) -> bool:
        """Delete a label from a prompt.

        Returns True if the label existed and was deleted.
        Returns False if the label did not exist.
        """
        prompt_id = self._prompt_index.get((project_id, prompt_name))

        if prompt_id is None:
            return False

        return self._prompt_labels.pop((prompt_id, label_value), None) is not None
