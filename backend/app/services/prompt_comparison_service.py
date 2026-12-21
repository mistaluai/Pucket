import asyncio
import re
from app.models.constants import SLUG_MAX_LENGTH

import difflib
from datetime import datetime
from typing import Any, Dict, Literal, Tuple
from uuid import UUID

from app.interfaces.services.prompt_comparison_service import (
    PromptComparisonServiceProtocol,
)
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.schemas.prompt_comparison import (
    ComparedVersionInfo,
    ConfigDiff,
    ConfigFieldChange,
    PromptComparisonResponse,
    TemplateDiff,
    TemplateDiffLine,
)
from app.services.errors import BadRequestError, ConflictError, NotFoundError
from app.services.validators import validate_slug, validate_uuid
from app.models.prompt import PromptRecord, PromptVersionRecord

ResolvedBy = Literal["version", "label", "latest"]
_LINE_BREAK_RE = re.compile(r"\r\n|\n|\r")


class PromptComparisonService(PromptComparisonServiceProtocol):
    """Compare immutable prompt versions through the shared repository."""

    def __init__(self, repository: MockPromptRepository) -> None:
        self._repository = repository

    @staticmethod
    def _repository_failure(operation: str, exc: Exception) -> ConflictError:
        return ConflictError(
            f"Unable to {operation} because the prompt data changed or is unavailable."
        )

    def _get_prompt(self, project_id: UUID, prompt_name: str) -> PromptRecord | None:
        try:
            return self._repository.get_prompt(project_id, prompt_name)
        except Exception as exc:
            raise self._repository_failure("read the prompt", exc) from exc

    def _require_prompt(self, project_id: UUID, prompt_name: str) -> PromptRecord:
        prompt = self._get_prompt(project_id, prompt_name)
        if prompt is None:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        if (
            prompt.project_id != project_id
            or prompt.name != prompt_name
            or not isinstance(prompt.id, UUID)
        ):
            raise BadRequestError(
                "Prompt record does not belong to the requested scope."
            )
        return prompt

    def _get_version(
        self,
        project_id: UUID,
        prompt_name: str,
        version_number: int,
    ) -> PromptVersionRecord | None:
        try:
            return self._repository.get_prompt_version(
                project_id=project_id,
                prompt_name=prompt_name,
                version_number=version_number,
            )
        except Exception as exc:
            raise self._repository_failure("read the prompt version", exc) from exc

    def _require_version(
        self,
        project: PromptRecord,
        version_number: int,
        *,
        context: str,
    ) -> PromptVersionRecord:
        version = self._get_version(project.project_id, project.name, version_number)
        if version is None:
            raise NotFoundError(
                f"{context} {version_number} not found for prompt '{project.name}' "
                f"in project '{project.project_id}'."
            )
        if (
            version.project_id != project.project_id
            or version.prompt_name != project.name
            or version.prompt_id != project.id
        ):
            raise BadRequestError(
                "Prompt version does not belong to the requested prompt."
            )
        if (
            isinstance(version.version_number, bool)
            or not isinstance(version.version_number, int)
            or version.version_number < 1
        ):
            raise BadRequestError("Stored prompt version number must be positive.")
        if not isinstance(version.template, str) or not version.template.strip():
            raise BadRequestError("Stored prompt template must be a non-blank string.")
        if not isinstance(version.config, dict):
            raise BadRequestError("Stored prompt config must be an object.")
        if not all(isinstance(key, str) for key in version.config):
            raise BadRequestError("Stored prompt config keys must be strings.")
        if version.change_summary is not None and not isinstance(
            version.change_summary, str
        ):
            raise BadRequestError("Stored change summary must be a string.")
        if version.created_by is not None and not isinstance(version.created_by, UUID):
            raise BadRequestError("Stored creator must be a UUID.")
        if not isinstance(version.created_at, datetime):
            raise BadRequestError("Stored prompt version timestamp is invalid.")
        return version

    def _resolve_reference(
        self,
        project: PromptRecord,
        ref: str,
    ) -> Tuple[PromptVersionRecord, ResolvedBy]:
        if not isinstance(ref, str) or not ref.strip():
            raise BadRequestError("Reference cannot be blank.")
        cleaned = ref.strip()
        if len(cleaned) > SLUG_MAX_LENGTH:
            raise BadRequestError(
                f"Reference must be at most {SLUG_MAX_LENGTH} characters long."
            )
        if cleaned.isascii() and cleaned.isdigit():
            if len(cleaned) > 1 and cleaned.startswith("0"):
                raise BadRequestError(
                    "Version number reference cannot have leading zeros."
                )
            version_number = int(cleaned)
            if version_number < 1:
                raise NotFoundError(
                    f"Prompt version {version_number} not found for prompt "
                    f"'{project.name}' in project '{project.project_id}'."
                )
            return (
                self._require_version(
                    project, version_number, context="Prompt version"
                ),
                "version",
            )

        if cleaned == "latest":
            try:
                latest_version = self._repository.get_latest_version_number(
                    project_id=project.project_id,
                    prompt_name=project.name,
                )
            except Exception as exc:
                raise self._repository_failure(
                    "read the latest prompt version", exc
                ) from exc
            if (
                isinstance(latest_version, bool)
                or not isinstance(latest_version, int)
                or latest_version < 1
            ):
                raise NotFoundError(
                    f"No versions found for prompt '{project.name}' "
                    f"in project '{project.project_id}'."
                )
            return (
                self._require_version(
                    project, latest_version, context="Latest version"
                ),
                "latest",
            )

        # Valid labels that do not currently exist remain a 404; malformed labels
        # are rejected before repository access.
        # Preserve the existing API behavior for non-ASCII digit-like values:
        # they are unresolved references (404), not Python int-conversion errors.
        if cleaned.isdigit():
            raise NotFoundError(
                f"Reference '{ref}' not found for prompt '{project.name}' "
                f"in project '{project.project_id}'."
            )
        validate_slug(cleaned, "Reference")
        try:
            labels = self._repository.get_labels_for_prompt(
                project_id=project.project_id,
                prompt_name=project.name,
            )
        except Exception as exc:
            raise self._repository_failure("read prompt labels", exc) from exc
        if not isinstance(labels, dict):
            raise BadRequestError("Stored prompt labels must be an object.")
        for label, version_number in labels.items():
            if (
                not isinstance(label, str)
                or not label.strip()
                or isinstance(version_number, bool)
                or not isinstance(version_number, int)
                or version_number < 1
            ):
                raise BadRequestError("Stored prompt label data is malformed.")

        version_number = labels.get(cleaned)
        if version_number is None:
            raise NotFoundError(
                f"Reference '{ref}' not found for prompt '{project.name}' "
                f"in project '{project.project_id}'."
            )
        return (
            self._require_version(project, version_number, context="Prompt version"),
            "label",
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
            created_by_type=version.created_by_type,
            created_at=version.created_at,
        )

    @staticmethod
    def _split_template_lines(template: str) -> list[str]:
        if not template:
            return []
        lines = _LINE_BREAK_RE.split(template)
        if lines and lines[-1] == "":
            lines.pop()
        return lines

    @staticmethod
    def _compute_template_diff(
        base_version: PromptVersionRecord,
        target_version: PromptVersionRecord,
    ) -> TemplateDiff:
        base_lines = PromptComparisonService._split_template_lines(
            base_version.template
        )
        target_lines = PromptComparisonService._split_template_lines(
            target_version.template
        )
        matcher = difflib.SequenceMatcher(None, base_lines, target_lines)
        diff_lines: list[TemplateDiffLine] = []
        added_lines = removed_lines = unchanged_lines = 0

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
                            type="removed", content=base_lines[idx], base_line=idx + 1
                        )
                    )
                    removed_lines += 1
            if tag in ("insert", "replace"):
                for idx in range(j1, j2):
                    diff_lines.append(
                        TemplateDiffLine(
                            type="added", content=target_lines[idx], target_line=idx + 1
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
        has_changes = base_version.template != target_version.template
        line_diff_has_changes = added_lines > 0 or removed_lines > 0
        whitespace_only_changes = has_changes and not line_diff_has_changes
        return TemplateDiff(
            has_changes=has_changes,
            unified_diff=unified_diff,
            lines=diff_lines,
            added_lines=added_lines,
            removed_lines=removed_lines,
            unchanged_lines=unchanged_lines,
            whitespace_only_changes=whitespace_only_changes,
        )

    @staticmethod
    def _config_values_equal(left: Any, right: Any) -> bool:
        """Compare JSON-like config values while distinguishing bool from int/float."""
        if isinstance(left, bool) or isinstance(right, bool):
            return type(left) is type(right) and left == right
        if isinstance(left, dict) and isinstance(right, dict):
            if left.keys() != right.keys():
                return False
            return all(
                PromptComparisonService._config_values_equal(left[k], right[k])
                for k in left
            )
        if isinstance(left, list) and isinstance(right, list):
            if len(left) != len(right):
                return False
            return all(
                PromptComparisonService._config_values_equal(a, b)
                for a, b in zip(left, right)
            )
        return bool(left == right)

    @staticmethod
    def _compute_config_diff(
        base_config: Dict[str, Any], target_config: Dict[str, Any]
    ) -> ConfigDiff:
        base_keys = set(base_config.keys())
        target_keys = set(target_config.keys())
        added = {key: target_config[key] for key in sorted(target_keys - base_keys)}
        removed = {key: base_config[key] for key in sorted(base_keys - target_keys)}
        changed = {
            key: ConfigFieldChange(base=base_config[key], target=target_config[key])
            for key in sorted(base_keys & target_keys)
            if not PromptComparisonService._config_values_equal(
                base_config[key], target_config[key]
            )
        }
        return ConfigDiff(
            has_changes=bool(added or removed or changed),
            added=added,
            removed=removed,
            changed=changed,
        )

    async def compare_versions(
        self,
        project_id: UUID,
        prompt_name: str,
        base_ref: str,
        target_ref: str,
    ) -> PromptComparisonResponse:
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_slug(prompt_name, "Prompt name")
        if not isinstance(base_ref, str) or not base_ref.strip():
            raise BadRequestError("Base reference cannot be blank.")
        if not isinstance(target_ref, str) or not target_ref.strip():
            raise BadRequestError("Target reference cannot be blank.")

        prompt = self._require_prompt(project_id, prompt_name)
        base_version, base_resolved_by = self._resolve_reference(prompt, base_ref)
        target_version, target_resolved_by = self._resolve_reference(prompt, target_ref)
        template_diff = await asyncio.to_thread(
            self._compute_template_diff, base_version, target_version
        )
        config_diff = self._compute_config_diff(
            base_version.config, target_version.config
        )

        return PromptComparisonResponse(
            project_id=project_id,
            prompt_name=prompt_name,
            has_changes=template_diff.has_changes or config_diff.has_changes,
            base=self._to_compared_version_info(
                base_ref, base_resolved_by, base_version
            ),
            target=self._to_compared_version_info(
                target_ref, target_resolved_by, target_version
            ),
            template_diff=template_diff,
            config_diff=config_diff,
        )
