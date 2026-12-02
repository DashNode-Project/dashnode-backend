"""HU_DN_10_136: Generate story drafts with traceability from a validated visual analysis."""

from __future__ import annotations

import copy
import json
import logging
from typing import Any

from pydantic import ValidationError

from app.modules.design_intake.api.schemas import (
    DuplicateCandidateDTO,
    GenerateDraftsResponse,
    StoryDraftDTO,
    StoryDraftListResponse,
)
from app.modules.design_intake.application.upload_design import _require_project_member
from app.modules.design_intake.domain import messages
from app.modules.design_intake.domain.design_analysis import (
    DRAFT_PROMPT_VERSION,
    analysis_is_ready_for_drafts,
)
from app.modules.design_intake.domain.rules import (
    compute_trace_coverage_percent,
    evaluate_draft_traceability,
    extract_valid_source_refs,
    strip_model_assigned_ids,
)
from app.modules.design_intake.domain.schemas import (
    DraftContentSchema,
    render_draft_markdown,
)
from app.modules.design_intake.domain.story_draft import (
    StoryDraft,
    StoryDraftStatus,
    compute_edited_fields,
    max_duplicate_similarity,
)
from app.modules.design_intake.ports.backlog_gateway import (
    BacklogGatewayPort,
    DesignQuotaPort,
    InteractionRegistryPort,
    ProjectAccessPort,
)
from app.modules.design_intake.ports.draft_repository import DesignIntakeRepository
from app.modules.design_intake.ports.draft_text_provider import DraftTextProvider
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind

logger = logging.getLogger(__name__)


def draft_to_dto(
    draft: StoryDraft,
    *,
    repo: DesignIntakeRepository,
    duplicate_block_threshold: float = 0.9,
) -> StoryDraftDTO:
    imp = repo.get_import_by_draft(draft.id)
    duplicates = [
        DuplicateCandidateDTO(
            story_id=str(c.get("story_id", "")),
            title=str(c.get("title", "")),
            similarity=float(c.get("similarity", 0.0)),
        )
        for c in draft.duplicate_candidates
    ]
    highest = max_duplicate_similarity(draft.duplicate_candidates)
    blocked = highest >= duplicate_block_threshold and not draft.duplicate_override

    return StoryDraftDTO(
        id=draft.id,
        analysis_id=draft.analysis_id,
        project_id=draft.project_id,
        created_by=draft.created_by,
        position=draft.position,
        status=draft.status.value,
        version=draft.version,
        content=draft.content,
        original_content=draft.original_content,
        edited_fields=compute_edited_fields(draft.original_content, draft.content),
        trace_status=draft.trace_status.value,
        suggested_epic_id=draft.suggested_epic_id,
        suggested_epic_name=draft.suggested_epic_name,
        suggested_sprint_id=draft.suggested_sprint_id,
        placement_reason=draft.placement_reason,
        duplicate_candidates=duplicates,
        duplicate_override=draft.duplicate_override,
        blocked_by_duplicate=blocked,
        imported_story_id=imp.story_id if imp else None,
        imported_story_code=imp.story_code if imp else None,
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )


class GenerateStoryDraftsUseCase:
    """HU_DN_10_136: Textual generation (Step 2) using validated analysis + minimal project ctx."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        backlog: BacklogGatewayPort,
        quota: DesignQuotaPort,
        text_provider: DraftTextProvider,
        interactions: InteractionRegistryPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._backlog = backlog
        self._quota = quota
        self._text_provider = text_provider
        self._interactions = interactions
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self,
        *,
        project_id: str,
        analysis_id: str,
        actor: CurrentUser,
    ) -> GenerateDraftsResponse:
        _require_project_member(self._projects, project_id, actor)

        analysis = self._repo.get_analysis(analysis_id)
        if analysis is None or analysis.project_id != project_id:
            raise AppError("ANALYSIS_NOT_FOUND", messages.ANALYSIS_NOT_FOUND, ErrorKind.NOT_FOUND)
        if not analysis_is_ready_for_drafts(analysis):
            raise AppError(
                "ANALYSIS_NOT_VALIDATED",
                messages.ANALYSIS_NOT_VALIDATED,
                ErrorKind.CONFLICT,
            )
        assert analysis.result is not None

        # Separate daily quota for draft generation
        self._quota.check_and_consume_generation_quota(user_id=actor.id)

        max_drafts = self._quota.get_config_int("design_max_drafts", 12)
        dup_threshold = self._quota.get_config_float("design_duplicate_threshold", 0.6)

        # Minimal project context ONLY: epic names, sprint names, existing story titles
        epics = self._backlog.list_epics(project_id)
        sprints = [s for s in self._backlog.list_sprints(project_id) if s.status != "CLOSED"]
        stories = self._backlog.list_story_titles(project_id)

        # Fail-closed interaction recording (DA-13-10)
        try:
            interaction_id = self._interactions.start_pending(
                user_id=actor.id,
                project_id=project_id,
                source="DESIGN_DRAFT_GENERATION",
                request_text=(
                    f"design_analysis:{analysis_id} max_drafts:{max_drafts} "
                    f"prompt:{DRAFT_PROMPT_VERSION}"
                ),
            )
        except Exception as exc:
            logger.exception("Fail-closed interaction registration failed: %s", exc)
            raise AppError(
                "INTERACTION_REGISTRY_FAILED",
                messages.INTERACTION_REGISTRY_FAILED,
                ErrorKind.UNAVAILABLE,
            ) from exc

        try:
            gen_output = self._text_provider.generate_drafts(
                validated_analysis=analysis.result,
                existing_epics=[e.name for e in epics],
                existing_sprints=[s.name for s in sprints],
                existing_story_titles=[st.title for st in stories],
                max_drafts=max_drafts,
                prompt_version=DRAFT_PROMPT_VERSION,
            )
            self._interactions.record_step(
                interaction_id=interaction_id,
                step_order=1,
                step_type="DESIGN_DRAFT_TEXT",
                status="SUCCESS",
                model_id=gen_output.model_id,
                input_tokens=gen_output.input_tokens,
                output_tokens=gen_output.output_tokens,
                latency_ms=gen_output.latency_ms,
            )
        except AppError as err:
            self._interactions.complete_error(
                interaction_id=interaction_id,
                error_code=err.code,
                total_latency_ms=0,
            )
            raise
        except Exception as exc:
            self._interactions.complete_error(
                interaction_id=interaction_id,
                error_code="AI_OUTPUT_INVALID",
                total_latency_ms=0,
            )
            logger.exception("Draft text provider failed: %s", exc)
            raise AppError(
                "AI_OUTPUT_INVALID",
                messages.AI_OUTPUT_INVALID,
                ErrorKind.UNAVAILABLE,
            ) from exc

        valid_refs = extract_valid_source_refs(analysis.result)
        now = self._clock.now()
        start_pos = self._repo.next_draft_position(analysis_id)
        created_drafts: list[StoryDraft] = []

        for offset, raw_item in enumerate(gen_output.raw_drafts[:max_drafts]):
            try:
                normalized_content = self._validate_and_normalize_draft(raw_item, valid_refs)
            except (ValidationError, ValueError) as exc:
                self._interactions.complete_error(
                    interaction_id=interaction_id,
                    error_code="AI_OUTPUT_INVALID",
                    total_latency_ms=gen_output.latency_ms,
                )
                logger.warning("Generated draft failed schema/template check: %s", exc)
                raise AppError(
                    "AI_OUTPUT_INVALID",
                    messages.AI_OUTPUT_INVALID,
                    ErrorKind.UNAVAILABLE,
                ) from exc

            trace_status, norm_criteria = evaluate_draft_traceability(
                normalized_content["criteria"], valid_refs
            )
            normalized_content["criteria"] = norm_criteria

            # Verify deterministic Markdown renderer conformance (DIS-04)
            try:
                render_draft_markdown(normalized_content)
            except ValueError as exc:
                self._interactions.complete_error(
                    interaction_id=interaction_id,
                    error_code="AI_OUTPUT_INVALID",
                    total_latency_ms=gen_output.latency_ms,
                )
                raise AppError(
                    "AI_OUTPUT_INVALID",
                    messages.DRAFT_TEMPLATE_INVALID,
                    ErrorKind.UNAVAILABLE,
                ) from exc

            # Initial duplicate scan for immediate awareness
            sim_matches = self._backlog.find_similar_stories(
                project_id, normalized_content["title"], dup_threshold
            )
            dup_dicts = [
                {
                    "story_id": m.story_id,
                    "title": m.title,
                    "similarity": round(float(m.similarity), 4),
                }
                for m in sim_matches
            ]

            draft_entity = StoryDraft(
                id=self._id_gen.generate(),
                analysis_id=analysis_id,
                project_id=project_id,
                created_by=actor.id,
                position=start_pos + offset,
                status=StoryDraftStatus.DRAFT,
                version=1,
                content=normalized_content,
                original_content=copy.deepcopy(normalized_content),
                trace_status=trace_status,
                suggested_epic_id=None,
                suggested_epic_name=None,
                suggested_sprint_id=None,
                placement_reason=None,
                duplicate_candidates=dup_dicts,
                duplicate_override=False,
                created_at=now,
                updated_at=now,
            )
            created_drafts.append(draft_entity)

        if not created_drafts:
            self._interactions.complete_error(
                interaction_id=interaction_id,
                error_code="AI_OUTPUT_INVALID",
                total_latency_ms=gen_output.latency_ms,
            )
            raise AppError("AI_OUTPUT_INVALID", messages.AI_OUTPUT_INVALID, ErrorKind.UNAVAILABLE)

        self._interactions.complete_success(
            interaction_id=interaction_id,
            response_text=json.dumps({"draft_count": len(created_drafts)}, ensure_ascii=False),
            model_id=gen_output.model_id,
            input_tokens=gen_output.input_tokens,
            output_tokens=gen_output.output_tokens,
            total_latency_ms=gen_output.latency_ms,
        )

        with self._uow:
            self._repo.save_drafts(created_drafts)
            self._uow.commit()

        return GenerateDraftsResponse(
            generation_id=interaction_id,
            analysis_id=analysis_id,
            status="DONE",
            draft_count=len(created_drafts),
            message=messages.DRAFTS_GENERATED_TEMPLATE.format(count=len(created_drafts)),
        )

    def _validate_and_normalize_draft(
        self, raw_item: dict[str, Any], valid_refs: set[str]
    ) -> dict[str, Any]:
        # Strip any model-assigned IDs proactively (DIS-05)
        cleaned_raw = copy.deepcopy(raw_item)
        for key in ("id", "story_id", "code", "hu_id"):
            cleaned_raw.pop(key, None)
        if "title" in cleaned_raw:
            cleaned_raw["title"] = strip_model_assigned_ids(str(cleaned_raw["title"]))
        parsed = DraftContentSchema.model_validate(cleaned_raw)
        data = parsed.model_dump()
        # Clean invalid task source_refs gracefully
        for task in data.get("tasks", []):
            ref = task.get("source_ref")
            if ref and ref not in valid_refs:
                task["source_ref"] = None
        return data


class ListStoryDraftsUseCase:
    """HU_DN_10_136: List generated drafts for an analysis with trace coverage metrics."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        quota: DesignQuotaPort,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._quota = quota

    def execute(
        self, *, project_id: str, analysis_id: str, actor: CurrentUser
    ) -> StoryDraftListResponse:
        _require_project_member(self._projects, project_id, actor)
        analysis = self._repo.get_analysis(analysis_id)
        if analysis is None or analysis.project_id != project_id:
            raise AppError("ANALYSIS_NOT_FOUND", messages.ANALYSIS_NOT_FOUND, ErrorKind.NOT_FOUND)

        block_threshold = self._quota.get_config_float("design_duplicate_block", 0.9)
        drafts = self._repo.list_drafts_by_analysis(analysis_id)
        dtos = [
            draft_to_dto(d, repo=self._repo, duplicate_block_threshold=block_threshold)
            for d in drafts
        ]
        coverage = compute_trace_coverage_percent([d.content for d in drafts])
        confirmed_count = sum(
            1 for d in drafts if d.status in (StoryDraftStatus.CONFIRMED, StoryDraftStatus.IMPORTED)
        )
        return StoryDraftListResponse(
            analysis_id=analysis_id,
            items=dtos,
            trace_coverage_percent=coverage,
            confirmed_count=confirmed_count,
            total_count=len(drafts),
        )
