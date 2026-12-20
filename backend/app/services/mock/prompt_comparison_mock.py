import difflib
from typing import Any, Dict, Literal, Tuple

from app.interfaces.services.prompt_comparison_service import (
    PromptComparisonServiceProtocol,
)
from app.repositories.mock.prompt_mock_repository import (
    MockPromptRepository,
    PromptVersionRecord,
)
from app.schemas.prompt_comparison import (
    ComparedVersionInfo,
    ConfigDiff,
    ConfigFieldChange,
    PromptComparisonResponse,
    TemplateDiff,
    TemplateDiffLine,
)
from app.services.errors import NotFoundError

ResolvedBy = Literal["version", "label", "latest"]


class PromptComparisonService(PromptComparisonServiceProtocol):
    """Service layer comparing two versions of a prompt via a shared mock repository."""

    def __init__(self, repository: MockPromptRepository) -> None:
        self._repository = repository

    def _require_prompt(self, project_id: str, prompt_name: str):
        """Ensure the prompt exists in the project (archived prompts remain readable)."""
        prompt = self._repository.get_prompt(project_id, prompt_name)
        if prompt is None:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        return prompt

    def _resolve_reference(
        self,
        project_id: str,
        prompt_name: str,
        ref: str,
    ) -> Tuple[PromptVersionRecord, ResolvedBy]:
        """Resolve a version number, label, or 'latest' reference to a version record."""
        cleaned = ref.strip()

        # 1. Explicit version number (e.g. "1", "2")
        if cleaned.isascii() and cleaned.isdigit():
            version_number = int(cleaned)
            if version_number < 1:
                raise NotFoundError(
                    f"Prompt version {version_number} not found for prompt "
                    f"'{prompt_name}' in project '{project_id}'."
                )
            version = self._repository.get_prompt_version(
                project_id=project_id,
                prompt_name=prompt_name,
                version_number=version_number,
            )
            if version is None:
                raise NotFoundError(
                    f"Prompt version {version_number} not found for prompt "
                    f"'{prompt_name}' in project '{project_id}'."
                )
            return version, "version"

        # 2. Prompt label (e.g. "production", "staging")
        labels = self._repository.get_labels_for_prompt(
            project_id=project_id,
            prompt_name=prompt_name,
        )
        if cleaned in labels:
            version_number = labels[cleaned]
            version = self._repository.get_prompt_version(
                project_id=project_id,
                prompt_name=prompt_name,
                version_number=version_number,
            )
            if version is None:
                raise NotFoundError(
                    f"Prompt version {version_number} for label '{cleaned}' not found "
                    f"for prompt '{prompt_name}' in project '{project_id}'."
                )
            return version, "label"

        # 3. 'latest' keyword
        if cleaned == "latest":
            latest_version = self._repository.get_latest_version_number(
                project_id=project_id,
                prompt_name=prompt_name,
            )
            if latest_version < 1:
                raise NotFoundError(
                    f"No versions found for prompt '{prompt_name}' "
                    f"in project '{project_id}'."
                )
            version = self._repository.get_prompt_version(
                project_id=project_id,
                prompt_name=prompt_name,
                version_number=latest_version,
            )
            if version is None:
                raise NotFoundError(
                    f"Latest version {latest_version} not found for prompt "
                    f"'{prompt_name}' in project '{project_id}'."
                )
            return version, "latest"

        # 4. Unknown reference
        raise NotFoundError(
            f"Reference '{ref}' not found for prompt '{prompt_name}' "
            f"in project '{project_id}'."
        )

    @staticmethod
    def _to_compared_version_info(
        ref: str,
        resolved_by: ResolvedBy,
        version: PromptVersionRecord,
    ) -> ComparedVersionInfo:
        return ComparedVersionInfo(
            ref=ref,
            resolved_by=resolved_by,
            version_number=version.version_number,
            template=version.template,
            config=version.config,
            change_summary=version.change_summary,
            created_by=version.created_by,
            created_at=version.created_at,
        )

    @staticmethod
    def _compute_template_diff(
        base_version: PromptVersionRecord,
        target_version: PromptVersionRecord,
    ) -> TemplateDiff:
        """Compute both a unified diff and structured line-by-line diff details."""
        base_lines = base_version.template.splitlines()
        target_lines = target_version.template.splitlines()

        matcher = difflib.SequenceMatcher(None, base_lines, target_lines)
        diff_lines: list[TemplateDiffLine] = []
        added_lines = 0
        removed_lines = 0
        unchanged_lines = 0

        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                for offset, line in enumerate(base_lines[i1:i2]):
                    diff_lines.append(
                        TemplateDiffLine(
                            type="unchanged",
                            content=line,
                            base_line=i1 + offset + 1,
                            target_line=j1 + offset + 1,
                        )
                    )
                    unchanged_lines += 1
            if tag in ("delete", "replace"):
                for idx in range(i1, i2):
                    diff_lines.append(
                        TemplateDiffLine(
                            type="removed",
                            content=base_lines[idx],
                            base_line=idx + 1,
                            target_line=None,
                        )
                    )
                    removed_lines += 1
            if tag in ("insert", "replace"):
                for idx in range(j1, j2):
                    diff_lines.append(
                        TemplateDiffLine(
                            type="added",
                            content=target_lines[idx],
                            base_line=None,
                            target_line=idx + 1,
                        )
                    )
                    added_lines += 1

        unified_diff = "\n".join(
            difflib.unified_diff(
                base_lines,
                target_lines,
                fromfile=f"v{base_version.version_number}",
                tofile=f"v{target_version.version_number}",
                lineterm="",
            )
        )

        return TemplateDiff(
            has_changes=added_lines > 0 or removed_lines > 0,
            unified_diff=unified_diff,
            lines=diff_lines,
            added_lines=added_lines,
            removed_lines=removed_lines,
            unchanged_lines=unchanged_lines,
        )

    @staticmethod
    def _compute_config_diff(
        base_config: Dict[str, Any],
        target_config: Dict[str, Any],
    ) -> ConfigDiff:
        """Compute added, removed, and changed configuration fields."""
        base_keys = set(base_config.keys())
        target_keys = set(target_config.keys())

        added = {key: target_config[key] for key in sorted(target_keys - base_keys)}
        removed = {key: base_config[key] for key in sorted(base_keys - target_keys)}
        changed = {
            key: ConfigFieldChange(base=base_config[key], target=target_config[key])
            for key in sorted(base_keys & target_keys)
            if base_config[key] != target_config[key]
        }

        return ConfigDiff(
            has_changes=bool(added or removed or changed),
            added=added,
            removed=removed,
            changed=changed,
        )

    async def compare_versions(
        self,
        project_id: str,
        prompt_name: str,
        base_ref: str,
        target_ref: str,
    ) -> PromptComparisonResponse:
        """Compare two prompt versions across template text and config."""
        self._require_prompt(project_id, prompt_name)

        base_version, base_resolved_by = self._resolve_reference(
            project_id=project_id,
            prompt_name=prompt_name,
            ref=base_ref,
        )
        target_version, target_resolved_by = self._resolve_reference(
            project_id=project_id,
            prompt_name=prompt_name,
            ref=target_ref,
        )

        template_diff = self._compute_template_diff(base_version, target_version)
        config_diff = self._compute_config_diff(
            base_version.config, target_version.config
        )

        return PromptComparisonResponse(
            project_id=project_id,
            prompt_name=prompt_name,
            has_changes=template_diff.has_changes or config_diff.has_changes,
            base=self._to_compared_version_info(
                ref=base_ref,
                resolved_by=base_resolved_by,
                version=base_version,
            ),
            target=self._to_compared_version_info(
                ref=target_ref,
                resolved_by=target_resolved_by,
                version=target_version,
            ),
            template_diff=template_diff,
            config_diff=config_diff,
        )
