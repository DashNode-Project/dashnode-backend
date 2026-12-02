"""HU_DN_10_137: Review, edit (optimistic lock + history), clone, confirm, or discard drafts."""

from __future__ import annotations

import copy
from typing import Any

from pydantic import ValidationError

from app.modules.design_intake.api.schemas import (
    ConfirmDraftRequest,
    DraftHistoryItemDTO,
    DraftHistoryListResponse,
    DraftStatusActionResponse,
    EditDraftRequest,
    StoryDraftDTO,
)
from app.modules.design_intake.application.generate_drafts import draft_to_dto
from app.modules.design_intake.application.upload_design import _require_project_member
from app.modules.design_intake.domain import messages
from app.modules.design_intake.domain.rules import (
    ALLOWED_FIBONACCI_POINTS,
    evaluate_draft_traceability,
    extract_valid_source_refs,
)
from app.modules.design_intake.domain.schemas import DraftContentSchema
from app.modules.design_intake.domain.story_draft import (
    DraftHistoryAction,
    StoryDraft,
    StoryDraftHistoryEntry,
    StoryDraftStatus,
    TraceStatus,
    can_modify_draft,
    max_duplicate_similarity,
)
from app.modules.design_intake.ports.backlog_gateway import DesignQuotaPort, ProjectAccessPort
from app.modules.design_intake.ports.draft_repository import DesignIntakeRepository
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind


class EditDraftUseCase:
    """HU_DN_10_137: Edit draft with optimistic locking, audit history, and manual criteria tags."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        quota: DesignQuotaPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._quota = quota
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self,
        *,
        project_id: str,
        draft_id: str,
        cmd: EditDraftRequest,
        actor: CurrentUser,
    ) -> StoryDraftDTO:
        _require_project_member(self._projects, project_id, actor)
        draft = self._repo.get_draft(draft_id)
        if draft is None or draft.project_id != project_id:
            raise AppError("DRAFT_NOT_FOUND", messages.DRAFT_NOT_FOUND, ErrorKind.NOT_FOUND)

        if not can_modify_draft(actor.id, actor.role, draft):
            raise AppError(
                "DRAFT_EDIT_FORBIDDEN", messages.DRAFT_EDIT_FORBIDDEN, ErrorKind.FORBIDDEN
            )

        if draft.status == StoryDraftStatus.IMPORTED:
            raise AppError("DRAFT_IMPORTED", messages.DRAFT_IMPORTED, ErrorKind.CONFLICT)
        if draft.status == StoryDraftStatus.CONFIRMED:
            raise AppError(
                "DRAFT_CONFIRMED_IMMUTABLE",
                messages.DRAFT_CONFIRMED_IMMUTABLE,
                ErrorKind.CONFLICT,
            )

        if draft.version != cmd.version:
            raise AppError("VERSION_CONFLICT", messages.VERSION_CONFLICT, ErrorKind.CONFLICT)

        # Fetch valid source_refs from parent analysis
        analysis = self._repo.get_analysis(draft.analysis_id)
        valid_refs = (
            extract_valid_source_refs(analysis.result)
            if (analysis is not None and analysis.result is not None)
            else set()
        )

        new_content = copy.deepcopy(draft.content)
        history_entries: list[StoryDraftHistoryEntry] = []
        now = self._clock.now()

        def _track_change(field_name: str, old_val: Any, new_val: Any) -> None:
            if old_val != new_val:
                history_entries.append(
                    StoryDraftHistoryEntry(
                        id=self._id_gen.generate(),
                        draft_id=draft.id,
                        actor_id=actor.id,
                        action=DraftHistoryAction.EDITED,
                        field=field_name,
                        old_value=old_val,
                        new_value=new_val,
                        at=now,
                    )
                )

        content_updates: dict[str, Any] = {}
        for attr in (
            "title",
            "role",
            "feature",
            "reason",
            "tech_spec",
            "dor",
            "dod",
            "tasks",
            "moscow",
            "assumptions",
            "open_questions",
        ):
            val = getattr(cmd, attr)
            if val is not None:
                content_updates[attr] = val

        if cmd.estimate is not None:
            pts = cmd.estimate.get("points")
            if pts not in ALLOWED_FIBONACCI_POINTS:
                raise AppError(
                    "VALIDATION_ERROR",
                    messages.INVALID_FIBONACCI,
                    ErrorKind.UNPROCESSABLE,
                    {"estimate.points": messages.INVALID_FIBONACCI},
                )
            content_updates["estimate"] = cmd.estimate

        if cmd.criteria is not None:
            existing_ids = {
                str(c.get("id")) for c in draft.content.get("criteria", []) if isinstance(c, dict)
            }
            processed_criteria: list[dict[str, Any]] = []
            for raw_crit in cmd.criteria:
                entry = dict(raw_crit)
                crit_id = str(entry.get("id") or "")
                raw_ref = entry.get("source_ref")
                ref_str = str(raw_ref).strip() if raw_ref else None
                # CA 3: A new criterion without source_ref is marked `manual`
                if not ref_str:
                    if crit_id not in existing_ids or entry.get("origin") == "manual":
                        entry["origin"] = "manual"
                        entry["inferred"] = False
                        entry["source_ref"] = None
                    else:
                        entry["origin"] = entry.get("origin") or "inferred"
                        entry["inferred"] = entry["origin"] == "inferred"
                        entry["source_ref"] = None
                elif ref_str in valid_refs:
                    entry["origin"] = "design"
                    entry["inferred"] = False
                    entry["source_ref"] = ref_str
                else:
                    entry["origin"] = "manual"
                    entry["inferred"] = False
                    entry["source_ref"] = None
                processed_criteria.append(entry)
            content_updates["criteria"] = processed_criteria

        for key, new_val in content_updates.items():
            old_val = new_content.get(key)
            _track_change(key, old_val, new_val)
            new_content[key] = new_val

        # Validate resulting draft content against dis-draft-v1 schema
        try:
            validated_schema = DraftContentSchema.model_validate(new_content)
        except ValidationError as exc:
            raise AppError(
                "VALIDATION_ERROR",
                messages.VALIDATION_ERROR_MSG,
                ErrorKind.UNPROCESSABLE,
                {"content": str(exc.errors()[0].get("msg", messages.VALIDATION_ERROR_MSG))},
            ) from exc

        final_content = validated_schema.model_dump()
        trace_status, norm_criteria = evaluate_draft_traceability(
            final_content["criteria"], valid_refs
        )
        final_content["criteria"] = norm_criteria

        # Placement overrides if provided
        if cmd.suggested_epic_id is not None:
            _track_change("suggested_epic_id", draft.suggested_epic_id, cmd.suggested_epic_id)
            draft.suggested_epic_id = cmd.suggested_epic_id or None
            if draft.suggested_epic_id is not None:
                draft.suggested_epic_name = None
        if cmd.suggested_epic_name is not None:
            cleaned_ep = cmd.suggested_epic_name.strip() or None
            _track_change("suggested_epic_name", draft.suggested_epic_name, cleaned_ep)
            draft.suggested_epic_name = cleaned_ep
            if cleaned_ep is not None and cmd.suggested_epic_id is None:
                draft.suggested_epic_id = None
        if cmd.clear_sprint:
            _track_change("suggested_sprint_id", draft.suggested_sprint_id, None)
            draft.suggested_sprint_id = None
        elif cmd.suggested_sprint_id is not None:
            _track_change("suggested_sprint_id", draft.suggested_sprint_id, cmd.suggested_sprint_id)
            draft.suggested_sprint_id = cmd.suggested_sprint_id or None
        if cmd.duplicate_override is not None:
            _track_change("duplicate_override", draft.duplicate_override, cmd.duplicate_override)
            draft.duplicate_override = cmd.duplicate_override

        draft.content = final_content
        draft.trace_status = trace_status
        if draft.status in (StoryDraftStatus.DRAFT, StoryDraftStatus.DISCARDED):
            draft.status = StoryDraftStatus.EDITED
        draft.version = cmd.version + 1
        draft.updated_at = now

        with self._uow:
            updated = self._repo.update_draft_with_version(draft, expected_version=cmd.version)
            if not updated:
                raise AppError("VERSION_CONFLICT", messages.VERSION_CONFLICT, ErrorKind.CONFLICT)
            for hist_entry in history_entries:
                self._repo.add_history_entry(hist_entry)
            self._uow.commit()

        block_threshold = self._quota.get_config_float("design_duplicate_block", 0.9)
        return draft_to_dto(draft, repo=self._repo, duplicate_block_threshold=block_threshold)


class ConfirmDraftUseCase:
    """HU_DN_10_137/138: Confirm a draft (enforces RBAC, traceability & >=0.9 dup block)."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        quota: DesignQuotaPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._quota = quota
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self,
        *,
        project_id: str,
        draft_id: str,
        cmd: ConfirmDraftRequest,
        actor: CurrentUser,
    ) -> DraftStatusActionResponse:
        _require_project_member(self._projects, project_id, actor)
        draft = self._repo.get_draft(draft_id)
        if draft is None or draft.project_id != project_id:
            raise AppError("DRAFT_NOT_FOUND", messages.DRAFT_NOT_FOUND, ErrorKind.NOT_FOUND)

        if not can_modify_draft(actor.id, actor.role, draft):
            raise AppError(
                "DRAFT_CONFIRM_FORBIDDEN",
                messages.DRAFT_CONFIRM_FORBIDDEN,
                ErrorKind.FORBIDDEN,
            )

        if draft.status == StoryDraftStatus.IMPORTED:
            raise AppError("DRAFT_IMPORTED", messages.DRAFT_IMPORTED, ErrorKind.CONFLICT)

        # HU_DN_10_136 CA 3: NO_TRAZABLE cannot be confirmed without editing
        if draft.trace_status == TraceStatus.NO_TRAZABLE:
            raise AppError(
                "DRAFT_NOT_TRACEABLE",
                messages.DRAFT_NOT_TRACEABLE,
                ErrorKind.UNPROCESSABLE,
            )

        # HU_DN_10_138 CA 3: Similarity >= 0.9 blocks confirmation unless explicitly overridden
        block_threshold = self._quota.get_config_float("design_duplicate_block", 0.9)
        highest_sim = max_duplicate_similarity(draft.duplicate_candidates)
        effective_override = draft.duplicate_override or cmd.duplicate_override
        if highest_sim >= block_threshold and not effective_override:
            raise AppError(
                "DUPLICATE_UNRESOLVED",
                messages.DUPLICATE_UNRESOLVED_TEMPLATE.format(similarity=highest_sim),
                ErrorKind.CONFLICT,
            )

        now = self._clock.now()
        old_status = draft.status.value
        expected_version = draft.version
        draft.duplicate_override = effective_override
        draft.status = StoryDraftStatus.CONFIRMED
        draft.version = expected_version + 1
        draft.updated_at = now

        with self._uow:
            ok = self._repo.update_draft_with_version(draft, expected_version=expected_version)
            if not ok:
                raise AppError("VERSION_CONFLICT", messages.VERSION_CONFLICT, ErrorKind.CONFLICT)
            self._repo.add_history_entry(
                StoryDraftHistoryEntry(
                    id=self._id_gen.generate(),
                    draft_id=draft.id,
                    actor_id=actor.id,
                    action=DraftHistoryAction.CONFIRMED,
                    field="status",
                    old_value=old_status,
                    new_value=StoryDraftStatus.CONFIRMED.value,
                    at=now,
                )
            )
            self._uow.commit()

        return DraftStatusActionResponse(
            draft_id=draft.id,
            status=draft.status.value,
            version=draft.version,
            message=messages.DRAFT_CONFIRMED,
        )


class DiscardDraftUseCase:
    """HU_DN_10_137: Mark draft as DISCARDED (audit preserved, never deleted)."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self, *, project_id: str, draft_id: str, actor: CurrentUser
    ) -> DraftStatusActionResponse:
        _require_project_member(self._projects, project_id, actor)
        draft = self._repo.get_draft(draft_id)
        if draft is None or draft.project_id != project_id:
            raise AppError("DRAFT_NOT_FOUND", messages.DRAFT_NOT_FOUND, ErrorKind.NOT_FOUND)

        if not can_modify_draft(actor.id, actor.role, draft):
            raise AppError(
                "DRAFT_DISCARD_FORBIDDEN",
                messages.DRAFT_DISCARD_FORBIDDEN,
                ErrorKind.FORBIDDEN,
            )

        if draft.status == StoryDraftStatus.IMPORTED:
            raise AppError("DRAFT_IMPORTED", messages.DRAFT_IMPORTED, ErrorKind.CONFLICT)

        now = self._clock.now()
        old_status = draft.status.value
        expected_version = draft.version
        draft.status = StoryDraftStatus.DISCARDED
        draft.version = expected_version + 1
        draft.updated_at = now

        with self._uow:
            ok = self._repo.update_draft_with_version(draft, expected_version=expected_version)
            if not ok:
                raise AppError("VERSION_CONFLICT", messages.VERSION_CONFLICT, ErrorKind.CONFLICT)
            self._repo.add_history_entry(
                StoryDraftHistoryEntry(
                    id=self._id_gen.generate(),
                    draft_id=draft.id,
                    actor_id=actor.id,
                    action=DraftHistoryAction.DISCARDED,
                    field="status",
                    old_value=old_status,
                    new_value=StoryDraftStatus.DISCARDED.value,
                    at=now,
                )
            )
            self._uow.commit()

        return DraftStatusActionResponse(
            draft_id=draft.id,
            status=draft.status.value,
            version=draft.version,
            message=messages.DRAFT_DISCARDED,
        )


class CloneDraftVersionUseCase:
    """HU_DN_10_137 CA 4: Create a new editable version from a CONFIRMED draft."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        quota: DesignQuotaPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._quota = quota
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(self, *, project_id: str, draft_id: str, actor: CurrentUser) -> StoryDraftDTO:
        _require_project_member(self._projects, project_id, actor)
        source = self._repo.get_draft(draft_id)
        if source is None or source.project_id != project_id:
            raise AppError("DRAFT_NOT_FOUND", messages.DRAFT_NOT_FOUND, ErrorKind.NOT_FOUND)
        if not can_modify_draft(actor.id, actor.role, source):
            raise AppError(
                "DRAFT_EDIT_FORBIDDEN", messages.DRAFT_EDIT_FORBIDDEN, ErrorKind.FORBIDDEN
            )
        if source.status == StoryDraftStatus.IMPORTED:
            raise AppError("DRAFT_IMPORTED", messages.DRAFT_IMPORTED, ErrorKind.CONFLICT)

        now = self._clock.now()
        new_draft = StoryDraft(
            id=self._id_gen.generate(),
            analysis_id=source.analysis_id,
            project_id=source.project_id,
            created_by=actor.id,
            position=self._repo.next_draft_position(source.analysis_id),
            status=StoryDraftStatus.DRAFT,
            version=1,
            content=copy.deepcopy(source.content),
            original_content=copy.deepcopy(source.original_content),
            trace_status=source.trace_status,
            suggested_epic_id=source.suggested_epic_id,
            suggested_epic_name=source.suggested_epic_name,
            suggested_sprint_id=source.suggested_sprint_id,
            placement_reason=source.placement_reason,
            duplicate_candidates=copy.deepcopy(source.duplicate_candidates),
            duplicate_override=False,
            created_at=now,
            updated_at=now,
        )
        with self._uow:
            self._repo.save_drafts([new_draft])
            self._repo.add_history_entry(
                StoryDraftHistoryEntry(
                    id=self._id_gen.generate(),
                    draft_id=new_draft.id,
                    actor_id=actor.id,
                    action=DraftHistoryAction.CLONED,
                    field="source_draft_id",
                    old_value=source.id,
                    new_value=new_draft.id,
                    at=now,
                )
            )
            self._uow.commit()

        block_threshold = self._quota.get_config_float("design_duplicate_block", 0.9)
        return draft_to_dto(new_draft, repo=self._repo, duplicate_block_threshold=block_threshold)


class GetDraftHistoryUseCase:
    """HU_DN_10_137: Return audit history of edits, confirmations, discards, and imports."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
    ) -> None:
        self._repo = repo
        self._projects = projects

    def execute(
        self, *, project_id: str, draft_id: str, actor: CurrentUser
    ) -> DraftHistoryListResponse:
        _require_project_member(self._projects, project_id, actor)
        draft = self._repo.get_draft(draft_id)
        if draft is None or draft.project_id != project_id:
            raise AppError("DRAFT_NOT_FOUND", messages.DRAFT_NOT_FOUND, ErrorKind.NOT_FOUND)

        entries = self._repo.list_history(draft.id)
        return DraftHistoryListResponse(
            draft_id=draft.id,
            items=[
                DraftHistoryItemDTO(
                    id=e.id,
                    actor_id=e.actor_id,
                    action=e.action.value,
                    field=e.field,
                    old_value=e.old_value,
                    new_value=e.new_value,
                    at=e.at,
                )
                for e in entries
            ],
        )
