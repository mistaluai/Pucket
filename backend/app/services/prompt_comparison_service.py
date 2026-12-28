import asyncio
import difflib
import re
from datetime import datetime
from typing import Any, Dict, Literal, Tuple
from uuid import UUID

from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.services.prompt_comparison_service import (
    PromptComparisonServiceProtocol,
)
from app.models.constants import MAX_DIFF_LINES, PG_INTEGER_MAX, SLUG_MAX_LENGTH
from app.models.prompt import PromptRecord, PromptVersionRecord
from app.schemas.prompt_comparison import (
    ComparedVersionInfo,
    ConfigDiff,
    ConfigFieldChange,
    PromptComparisonResponse,
    TemplateDiff,
    TemplateDiffLine,
)
from app.services.errors import BadRequestError, NotFoundError
from app.services.validators import validate_slug, validate_uuid

ResolvedBy = Literal["version", "label", "latest"]
_LINE_BREAK_RE = re.compile(r"\r\n|\n|\r")


class PromptComparisonService(PromptComparisonServiceProtocol):
    """Compare immutable prompt versions through the UnitOfWork contract."""

    def __init__(self, uow: UnitOfWorkProtocol) -> None:
        self._uow = uow

    async def _require_prompt(self, project_id: UUID, prompt_name: str) -> PromptRecord:
        prompt = await self._uow.prompts.get_prompt(project_id, prompt_name)
        if prompt is None:
            raise NotFoundError(
                f"Prompt '{prompt_name}' not found in project '{project_id}'."
            )
        if (
            prompt.project_id != project_id
            or prompt.name != prompt_name
            or not isinstance(prompt.id, UUID)
        ):
            raise RuntimeError("Prompt record does not belong to the requested scope.")
        return prompt

    @staticmethod
    def _validate_version_record(
        prompt: PromptRecord,
        version: PromptVersionRecord,
    ) -> PromptVersionRecord:
        if (
            version.project_id != prompt.project_id
            or version.prompt_name != prompt.name
            or version.prompt_id != prompt.id
        ):
            raise RuntimeError(
                "Prompt version does not belong to the requested prompt."
            )
        if (
            isinstance(version.version_number, bool)
            or not isinstance(version.version_number, int)
            or version.version_number < 1
        ):
            raise RuntimeError("Stored prompt version number must be positive.")
        if not isinstance(version.template, str) or not version.template.strip():
            raise RuntimeError("Stored prompt template must be a non-blank string.")
        if not isinstance(version.config, dict):
            raise RuntimeError("Stored prompt config must be an object.")
        if not all(isinstance(key, str) for key in version.config):
            raise RuntimeError("Stored prompt config keys must be strings.")
        if version.change_summary is not None and not isinstance(
            version.change_summary, str
        ):
            raise RuntimeError("Stored change summary must be a string.")
        if version.created_by is not None and not isinstance(version.created_by, UUID):
            raise RuntimeError("Stored creator must be a UUID.")
        if not isinstance(version.created_at, datetime):
            raise RuntimeError("Stored prompt version timestamp is invalid.")
        return version

    async def _require_version(
        self,
        prompt: PromptRecord,
        version_number: int,
        *,
        context: str,
    ) -> PromptVersionRecord:
        version = await self._uow.prompts.get_prompt_version(
            project_id=prompt.project_id,
            prompt_name=prompt.name,
            version_number=version_number,
        )
        if version is None:
            raise NotFoundError(
                f"{context} {version_number} not found for prompt '{prompt.name}' "
                f"in project '{prompt.project_id}'."
            )
        return self._validate_version_record(prompt, version)

    async def _resolve_reference(
        self,
        prompt: PromptRecord,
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
            if version_number > PG_INTEGER_MAX:
                raise BadRequestError("Version number exceeds maximum supported value.")
            if version_number < 1:
                raise NotFoundError(
                    f"Prompt version {version_number} not found for prompt "
                    f"'{prompt.name}' in project '{prompt.project_id}'."
                )
            return (
                await self._require_version(
                    prompt, version_number, context="Prompt version"
                ),
                "version",
            )

        if cleaned == "latest":
            latest_version = await self._uow.prompts.get_latest_prompt_version(
                project_id=prompt.project_id,
                prompt_name=prompt.name,
            )
            if latest_version is None:
                raise NotFoundError(
                    f"No versions found for prompt '{prompt.name}' "
                    f"in project '{prompt.project_id}'."
                )
            return self._validate_version_record(prompt, latest_version), "latest"

        # Valid labels that do not currently exist remain a 404; malformed labels
        # are rejected before repository access.
        # Preserve the existing API behavior for non-ASCII digit-like values:
        # they are unresolved references (404), not Python int-conversion errors.
        if cleaned.isdigit():
            raise NotFoundError(
                f"Reference '{ref}' not found for prompt '{prompt.name}' "
                f"in project '{prompt.project_id}'."
            )
        validate_slug(cleaned, "Reference")
        version_number = await self._uow.prompts.get_label_version(
            project_id=prompt.project_id,
            prompt_name=prompt.name,
            label_value=cleaned,
        )
        if version_number is None:
            raise NotFoundError(
                f"Reference '{ref}' not found for prompt '{prompt.name}' "
                f"in project '{prompt.project_id}'."
            )
        if (
            isinstance(version_number, bool)
            or not isinstance(version_number, int)
            or version_number < 1
        ):
            raise RuntimeError("Stored prompt label data is malformed.")
        return (
            await self._require_version(
                prompt, version_number, context="Prompt version"
            ),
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
        if len(base_lines) + len(target_lines) > MAX_DIFF_LINES:
            raise BadRequestError(
                f"Templates exceed maximum diffable line count ({MAX_DIFF_LINES})."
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

        async with self._uow:
            prompt = await self._require_prompt(project_id, prompt_name)
            base_version, base_resolved_by = await self._resolve_reference(
                prompt, base_ref
            )
            if base_ref.strip() == target_ref.strip():
                target_version, target_resolved_by = base_version, base_resolved_by
            else:
                target_version, target_resolved_by = await self._resolve_reference(
                    prompt, target_ref
                )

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
