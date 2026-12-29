import hashlib
import logging
from uuid import UUID

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.security.auth_security import ClockProtocol
from app.interfaces.services.experiment_service import ExperimentServiceProtocol
from app.models.experiment import (
    ExperimentStatus,
    FallbackType,
    PromptExperimentRecord,
    PromptExperimentVariantRecord,
)
from app.models.prompt import PromptVersionRecord
from app.schemas.common import CursorPaginatedResponse
from app.schemas.experiments import (
    CreateExperimentRequest,
    ExperimentResponse,
    ExperimentStatusRequest,
    ExperimentVariantResponse,
    ResolvedPromptResponse,
)
from app.security.clock import SystemClock
from app.services.errors import BadRequestError, ConflictError, NotFoundError
from app.services.validators import validate_non_blank_str, validate_uuid

logger = logging.getLogger(__name__)


class ExperimentService(ExperimentServiceProtocol):
    """Coordinates immutable prompt experiment configuration and resolution."""

    _TRANSITIONS: dict[ExperimentStatus, set[ExperimentStatus]] = {
        "draft": {"running"},
        "running": {"paused", "completed"},
        "paused": {"running", "completed"},
        "completed": set(),
    }

    def __init__(
        self,
        uow: UnitOfWorkProtocol,
        clock: ClockProtocol | None = None,
    ) -> None:
        self._uow = uow
        self._clock: ClockProtocol = clock or SystemClock()

    async def _require_experiment(
        self, project_id: UUID, experiment_id: UUID
    ) -> PromptExperimentRecord:
        experiment = await self._uow.experiments.get_experiment(
            project_id, experiment_id
        )
        if experiment is None:
            raise NotFoundError(
                f"Experiment '{experiment_id}' not found in project '{project_id}'."
            )
        return experiment

    @classmethod
    def _build_response(
        cls,
        experiment: PromptExperimentRecord,
        variants: list[PromptExperimentVariantRecord],
    ) -> ExperimentResponse:
        return ExperimentResponse(
            id=experiment.id,
            project_id=experiment.project_id,
            prompt_id=experiment.prompt_id,
            prompt_name=experiment.prompt_name,
            name=experiment.name,
            status=experiment.status,
            fallback_type=experiment.fallback_type,
            fallback_version_id=experiment.fallback_version_id,
            fallback_label=experiment.fallback_label,
            variants=[cls._variant_response(v) for v in variants],
            created_at=experiment.created_at,
            updated_at=experiment.updated_at,
        )

    async def _response(self, experiment: PromptExperimentRecord) -> ExperimentResponse:
        variants = await self._uow.experiments.get_variants(
            experiment.project_id, experiment.id
        )
        return self._build_response(experiment, variants)

    @staticmethod
    def _variant_response(
        variant: PromptExperimentVariantRecord,
    ) -> ExperimentVariantResponse:
        return ExperimentVariantResponse(
            id=variant.id,
            experiment_id=variant.experiment_id,
            prompt_version_id=variant.prompt_version_id,
            version_number=variant.version_number,
            key=variant.key,
            traffic_weight=variant.traffic_weight,
            created_at=variant.created_at,
        )

    async def create_experiment(
        self, project_id: UUID, request: CreateExperimentRequest
    ) -> ExperimentResponse:
        project_id = validate_uuid(project_id, "Project ID")
        prompt_name = validate_non_blank_str(request.prompt_name, "Prompt name")

        created_variants: list[PromptExperimentVariantRecord] = []
        async with self._uow:
            prompt = await self._uow.prompts.get_prompt(
                project_id, prompt_name, for_update=True
            )
            if prompt is None:
                raise NotFoundError(
                    f"Prompt '{prompt_name}' not found in project '{project_id}'."
                )
            if prompt.archived:
                raise ConflictError(
                    "Cannot create an experiment for an archived prompt.",
                    code="PROMPT_ARCHIVED",
                )

            versions = []
            for variant in request.variants:
                version = await self._uow.prompts.get_prompt_version_by_id(
                    project_id, variant.prompt_version_id
                )
                if version is None or version.prompt_id != prompt.id:
                    raise BadRequestError(
                        "All experiment variants must be versions of the selected prompt."
                    )
                versions.append(version)

            if request.fallback_type == "version":
                if request.fallback_version_id is None:
                    raise BadRequestError(
                        "Fallback version ID is required for version fallback."
                    )
                fallback = await self._uow.prompts.get_prompt_version_by_id(
                    project_id, request.fallback_version_id
                )
                if fallback is None or fallback.prompt_id != prompt.id:
                    raise BadRequestError(
                        "Fallback version must belong to the selected prompt."
                    )
            else:
                fallback_version_number = await self._uow.prompts.get_label_version(
                    project_id, prompt_name, request.fallback_label or ""
                )
                if fallback_version_number is None:
                    raise BadRequestError(
                        f"Fallback label '{request.fallback_label}' does not exist."
                    )

            now = self._clock.now()
            try:
                experiment = await self._uow.experiments.create_experiment(
                    project_id=project_id,
                    prompt_id=prompt.id,
                    prompt_name=prompt.name,
                    name=request.name,
                    fallback_type=request.fallback_type,
                    fallback_version_id=request.fallback_version_id,
                    fallback_label=request.fallback_label,
                    created_at=now,
                )
                for variant, version in zip(request.variants, versions):
                    created_variants.append(
                        await self._uow.experiments.create_variant(
                            project_id=project_id,
                            experiment_id=experiment.id,
                            prompt_version_id=version.id,
                            version_number=version.version_number,
                            key=variant.key,
                            traffic_weight=variant.traffic_weight,
                            created_at=now,
                        )
                    )
            except DuplicateEntityError as exc:
                raise ConflictError(str(exc)) from exc

        logger.info(
            "Prompt experiment created: project_id=%s experiment_id=%s prompt_name=%s variants=%s",
            project_id,
            experiment.id,
            prompt_name,
            len(created_variants),
        )
        return self._build_response(experiment, created_variants)

    async def get_experiment(
        self, project_id: UUID, experiment_id: UUID
    ) -> ExperimentResponse:
        project_id = validate_uuid(project_id, "Project ID")
        experiment_id = validate_uuid(experiment_id, "Experiment ID")
        async with self._uow:
            experiment = await self._require_experiment(project_id, experiment_id)
            return await self._response(experiment)

    @staticmethod
    def _validate_cursor(cursor: str | None) -> str | None:
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise BadRequestError("Cursor must be a non-empty string.")
        return cursor

    @staticmethod
    def _validate_limit(limit: int) -> int:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise BadRequestError("Limit must be between 1 and 100.")
        return limit

    async def list_experiments(
        self,
        project_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[ExperimentResponse]:
        project_id = validate_uuid(project_id, "Project ID")
        cursor = self._validate_cursor(cursor)
        limit = self._validate_limit(limit)
        async with self._uow:
            try:
                experiments, next_cursor = await self._uow.experiments.list_experiments(
                    project_id, cursor=cursor, limit=limit
                )
            except ValueError as exc:
                raise BadRequestError(str(exc)) from exc
            variants_by_experiment = (
                await self._uow.experiments.get_variants_for_experiments(
                    project_id, [exp.id for exp in experiments]
                )
                if experiments
                else {}
            )
            items = [
                self._build_response(
                    experiment, variants_by_experiment.get(experiment.id, [])
                )
                for experiment in experiments
            ]
        return CursorPaginatedResponse(items=items, next_cursor=next_cursor)

    async def update_status(
        self,
        project_id: UUID,
        experiment_id: UUID,
        request: ExperimentStatusRequest,
    ) -> ExperimentResponse:
        project_id = validate_uuid(project_id, "Project ID")
        experiment_id = validate_uuid(experiment_id, "Experiment ID")
        async with self._uow:
            experiment = await self._require_experiment(project_id, experiment_id)
            desired = request.status
            if desired not in self._TRANSITIONS[experiment.status]:
                raise ConflictError(
                    f"Cannot transition experiment from '{experiment.status}' to '{desired}'."
                )
            variants = await self._uow.experiments.get_variants(
                project_id, experiment_id
            )
            if desired == "running":
                prompt = await self._uow.prompts.get_prompt(
                    project_id, experiment.prompt_name, for_update=True
                )
                if prompt is None or prompt.archived:
                    raise ConflictError(
                        "Cannot start an experiment for an archived prompt.",
                        code="PROMPT_ARCHIVED",
                    )
                if len(variants) < 2 or sum(v.traffic_weight for v in variants) != 100:
                    raise ConflictError(
                        "An experiment needs at least two variants with weights totaling 100."
                    )
            updated = await self._uow.experiments.set_status(
                project_id,
                experiment_id,
                desired,
                expected_status=experiment.status,
                updated_at=self._clock.now(),
            )
            if updated is None:
                raise ConflictError(
                    "Experiment status changed concurrently; reload and retry.",
                    code="EXPERIMENT_CONCURRENT_MODIFICATION",
                )
            logger.info(
                "Prompt experiment status updated: project_id=%s experiment_id=%s status=%s",
                project_id,
                experiment_id,
                desired,
            )
            return self._build_response(updated, variants)

    async def resolve(
        self,
        project_id: UUID,
        experiment_id: UUID,
        assignment_key: str,
    ) -> ResolvedPromptResponse:
        project_id = validate_uuid(project_id, "Project ID")
        experiment_id = validate_uuid(experiment_id, "Experiment ID")
        assignment_key = validate_non_blank_str(assignment_key, "Assignment key")

        async with self._uow:
            experiment = await self._require_experiment(project_id, experiment_id)
            if experiment.status == "completed":
                raise ConflictError("Completed experiments cannot be resolved.")
            if experiment.status == "draft":
                raise ConflictError("Draft experiments cannot be resolved.")

            if experiment.status == "paused":
                version = await self._resolve_fallback(experiment)
                logger.info(
                    "Prompt experiment resolved to fallback: project_id=%s experiment_id=%s prompt_version_id=%s fallback_type=%s",
                    project_id,
                    experiment.id,
                    version.id,
                    experiment.fallback_type,
                )
                return self._resolved_response(
                    version,
                    experiment_id=None,
                    variant_key=None,
                    is_fallback=True,
                    fallback_source=experiment.fallback_type,
                )

            variants = await self._uow.experiments.get_variants(
                project_id, experiment_id
            )
            if not variants or sum(v.traffic_weight for v in variants) != 100:
                raise ConflictError(
                    "Experiment variants must have weights totaling 100."
                )
            digest = hashlib.sha256(
                f"{experiment.id}:{assignment_key}".encode("utf-8")
            ).digest()
            bucket = int.from_bytes(digest[:8], "big") % 100
            cumulative = 0
            selected = variants[-1]
            for variant in variants:
                cumulative += variant.traffic_weight
                if bucket < cumulative:
                    selected = variant
                    break
            version = await self._uow.prompts.get_prompt_version_by_id(
                project_id, selected.prompt_version_id
            )
            if version is None:
                raise NotFoundError(
                    "Experiment variant prompt version no longer exists."
                )
            logger.info(
                "Prompt experiment resolved: project_id=%s experiment_id=%s prompt_version_id=%s variant_key=%s",
                project_id,
                experiment.id,
                version.id,
                selected.key,
            )
            return self._resolved_response(
                version,
                experiment_id=experiment.id,
                variant_key=selected.key,
                is_fallback=False,
                fallback_source=None,
            )

    async def _resolve_fallback(
        self, experiment: PromptExperimentRecord
    ) -> PromptVersionRecord:
        if experiment.fallback_type == "version":
            if experiment.fallback_version_id is None:
                raise ConflictError("Experiment fallback could not be resolved.")
            version = await self._uow.prompts.get_prompt_version_by_id(
                experiment.project_id, experiment.fallback_version_id
            )
        else:
            version_number = await self._uow.prompts.get_label_version(
                experiment.project_id,
                experiment.prompt_name,
                experiment.fallback_label or "",
            )
            version = (
                await self._uow.prompts.get_prompt_version(
                    experiment.project_id, experiment.prompt_name, version_number
                )
                if version_number is not None
                else None
            )
        if version is None:
            raise ConflictError("Experiment fallback could not be resolved.")
        return version

    @staticmethod
    def _resolved_response(
        version: PromptVersionRecord,
        *,
        experiment_id: UUID | None,
        variant_key: str | None,
        is_fallback: bool,
        fallback_source: FallbackType | None,
    ) -> ResolvedPromptResponse:
        return ResolvedPromptResponse(
            experiment_id=experiment_id,
            variant_key=variant_key,
            is_fallback=is_fallback,
            fallback_source=fallback_source,
            prompt_version_id=version.id,
            prompt_name=version.prompt_name,
            version_number=version.version_number,
            template=version.template,
            config=version.config,
            created_at=version.created_at,
        )
