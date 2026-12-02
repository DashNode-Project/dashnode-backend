"""HU_DN_10_139: Idempotent batch import of confirmed drafts into backlog + Markdown export."""

from __future__ import annotations

import logging
from typing import Any

from app.modules.design_intake.api.schemas import (
    FailedDraftImportItemDTO,
    ImportDraftsRequest,
    ImportDraftsResponse,
    ImportedDraftItemDTO,
)
from app.modules.design_intake.application.upload_design import _require_project_member
from app.modules.design_intake.domain import messages
from app.modules.design_intake.domain.rules import (
    MAX_IMPORT_BATCH_SIZE,
    map_draft_moscow_to_backlog,
    map_draft_task_type_to_backlog,
)
from app.modules.design_intake.domain.schemas import render_draft_markdown
from app.modules.design_intake.domain.story_draft import (
    DraftHistoryAction,
    DraftImportRecord,
    StoryDraft,
    StoryDraftHistoryEntry,
    StoryDraftStatus,
    can_import_drafts,
    max_duplicate_similarity,
)
from app.modules.design_intake.ports.backlog_gateway import (
    BacklogGatewayPort,
    DesignQuotaPort,
    ProjectAccessPort,
)
from app.modules.design_intake.ports.draft_repository import DesignIntakeRepository
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind

logger = logging.getLogger(__name__)


def _format_acceptance_criteria_text(content: dict[str, Any]) -> str:
    blocks: list[str] = []
    for idx, crit in enumerate(content.get("criteria", []), start=1):
        if not isinstance(crit, dict):
            continue
        source_tag = (
            f"[{crit.get('source_ref')}]"
            if crit.get("source_ref") and not crit.get("inferred")
            else f"[{crit.get('origin', 'inferido')}]"
        )
        blocks.append(
            f"{idx}. {source_tag} Dónde: {crit.get('where', '')} | "
            f"Campos: {crit.get('fields', '')} | "
            f"Validación: {crit.get('validation', '')} | "
            f"Restricción: {crit.get('restriction', '')} | "
            f"Éxito: {crit.get('success', '')} | "
            f"Fallo: {crit.get('failure', '')} | "
            f"Fallo técnico: {crit.get('technical_failure', '')}"
        )
    return "\n".join(blocks)[:7900]


class ImportDraftsUseCase:
    """HU_DN_10_139: Admin/Manager idempotent, per-story transactional import into backlog."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        backlog: BacklogGatewayPort,
        quota: DesignQuotaPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._backlog = backlog
        self._quota = quota
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self,
        *,
        project_id: str,
        cmd: ImportDraftsRequest,
        idempotency_key: str | None,
        actor: CurrentUser,
    ) -> ImportDraftsResponse:
        _require_project_member(self._projects, project_id, actor)

        # PA-DIS-04: Only Admin or Manager can import
        if not can_import_drafts(actor.role):
            raise AppError("IMPORT_FORBIDDEN", messages.IMPORT_FORBIDDEN, ErrorKind.FORBIDDEN)

        clean_key = (idempotency_key or "").strip()
        if not clean_key:
            raise AppError(
                "VALIDATION_ERROR",
                messages.IMPORT_IDEMPOTENCY_REQUIRED,
                ErrorKind.UNPROCESSABLE,
                {"Idempotency-Key": messages.IMPORT_IDEMPOTENCY_REQUIRED},
            )

        if not cmd.draft_ids:
            raise AppError(
                "VALIDATION_ERROR",
                messages.IMPORT_EMPTY_SELECTION,
                ErrorKind.UNPROCESSABLE,
                {"draft_ids": messages.IMPORT_EMPTY_SELECTION},
            )
        if len(cmd.draft_ids) > MAX_IMPORT_BATCH_SIZE:
            raise AppError(
                "VALIDATION_ERROR",
                messages.IMPORT_BATCH_LIMIT,
                ErrorKind.UNPROCESSABLE,
                {"draft_ids": messages.IMPORT_BATCH_LIMIT},
            )

        block_threshold = self._quota.get_config_float("design_duplicate_block", 0.9)
        imported_items: list[ImportedDraftItemDTO] = []
        failed_items: list[FailedDraftImportItemDTO] = []

        # Deduplicate request list while preserving order
        seen_ids: set[str] = set()
        ordered_ids: list[str] = []
        for did in cmd.draft_ids:
            if did not in seen_ids:
                seen_ids.add(did)
                ordered_ids.append(did)

        for draft_id in ordered_ids:
            # DIS-09: Check idempotency BEFORE any work (UNIQUE draft_id in draft_imports)
            existing_import = self._repo.get_import_by_draft(draft_id)
            if existing_import is not None:
                draft_row = self._repo.get_draft(draft_id)
                if draft_row is None or draft_row.project_id != project_id:
                    failed_items.append(
                        FailedDraftImportItemDTO(
                            draft_id=draft_id,
                            code="DRAFT_NOT_FOUND",
                            message=messages.DRAFT_NOT_FOUND,
                        )
                    )
                    continue
                imported_items.append(
                    ImportedDraftItemDTO(
                        draft_id=draft_id,
                        story_id=existing_import.story_id,
                        code=existing_import.story_code,
                        epic_id=draft_row.suggested_epic_id or "",
                        tasks_created=0,
                        already_imported=True,
                    )
                )
                continue

            draft = self._repo.get_draft(draft_id)
            if draft is None or draft.project_id != project_id:
                failed_items.append(
                    FailedDraftImportItemDTO(
                        draft_id=draft_id,
                        code="DRAFT_NOT_FOUND",
                        message=messages.DRAFT_NOT_FOUND,
                    )
                )
                continue

            failure = self._validate_draft_for_import(draft, project_id, block_threshold)
            if failure is not None:
                failed_items.append(failure)
                continue

            # Transactional per story via savepoint so one failure never leaves half-created rows
            try:
                with self._backlog.savepoint():
                    item = self._import_single_draft(
                        draft=draft,
                        project_id=project_id,
                        idempotency_key=clean_key,
                        actor=actor,
                    )
                self._uow.commit()
                imported_items.append(item)
            except AppError as err:
                self._uow.rollback()
                failed_items.append(
                    FailedDraftImportItemDTO(
                        draft_id=draft.id,
                        code=err.code,
                        message=err.message,
                    )
                )
            except Exception as exc:
                self._uow.rollback()
                # Check if a concurrent worker already imported this draft (DIS-09)
                concurrent = self._repo.get_import_by_draft(draft.id)
                if concurrent is not None:
                    imported_items.append(
                        ImportedDraftItemDTO(
                            draft_id=draft.id,
                            story_id=concurrent.story_id,
                            code=concurrent.story_code,
                            epic_id=draft.suggested_epic_id or "",
                            tasks_created=0,
                            already_imported=True,
                        )
                    )
                else:
                    logger.exception("Per-story import failed for draft=%s: %s", draft.id, exc)
                    failed_items.append(
                        FailedDraftImportItemDTO(
                            draft_id=draft.id,
                            code="IMPORT_FAILED",
                            message=messages.TECHNICAL_FAILURE,
                        )
                    )

        if failed_items and not imported_items:
            reasons = "; ".join(f"{f.draft_id}: {f.message}" for f in failed_items)
            summary_msg = messages.IMPORT_PARTIAL_TEMPLATE.format(
                count=len(failed_items), reasons=reasons
            )
        elif failed_items:
            reasons = "; ".join(f"{f.message}" for f in failed_items)
            ok_part = messages.IMPORT_SUCCESS_TEMPLATE.format(count=len(imported_items))
            fail_part = messages.IMPORT_PARTIAL_TEMPLATE.format(
                count=len(failed_items), reasons=reasons
            )
            summary_msg = f"{ok_part} {fail_part}"
        else:
            summary_msg = messages.IMPORT_SUCCESS_TEMPLATE.format(count=len(imported_items))

        return ImportDraftsResponse(
            imported=imported_items,
            failed=failed_items,
            message=summary_msg,
        )

    def _validate_draft_for_import(
        self, draft: StoryDraft, project_id: str, block_threshold: float
    ) -> FailedDraftImportItemDTO | None:
        if draft.status != StoryDraftStatus.CONFIRMED:
            return FailedDraftImportItemDTO(
                draft_id=draft.id,
                code="DRAFT_NOT_CONFIRMED",
                message=messages.IMPORT_NOT_CONFIRMED,
            )

        highest = max_duplicate_similarity(draft.duplicate_candidates)
        if highest >= block_threshold and not draft.duplicate_override:
            return FailedDraftImportItemDTO(
                draft_id=draft.id,
                code="DUPLICATE_UNRESOLVED",
                message=messages.DUPLICATE_UNRESOLVED_TEMPLATE.format(similarity=highest),
            )

        if draft.suggested_epic_id is not None:
            epic = self._backlog.get_epic(project_id, draft.suggested_epic_id)
            if epic is None:
                return FailedDraftImportItemDTO(
                    draft_id=draft.id,
                    code="EPIC_DELETED",
                    message=messages.IMPORT_EPIC_DELETED,
                )

        if draft.suggested_sprint_id is not None:
            sprint = self._backlog.get_sprint(project_id, draft.suggested_sprint_id)
            if sprint is None or sprint.status.upper() == "CLOSED":
                return FailedDraftImportItemDTO(
                    draft_id=draft.id,
                    code="SPRINT_CLOSED",
                    message=messages.IMPORT_SPRINT_CLOSED,
                )
        return None

    def _import_single_draft(
        self,
        *,
        draft: StoryDraft,
        project_id: str,
        idempotency_key: str,
        actor: CurrentUser,
    ) -> ImportedDraftItemDTO:
        content = draft.content
        raw_title = str(content.get("title", "")).strip()
        user_role = str(content.get("role", "Usuario")).strip()
        reason = str(content.get("reason", "")).strip() or str(content.get("feature", "")).strip()
        acceptance = _format_acceptance_criteria_text(content)
        dor_text = "\n".join(f"- {item}" for item in content.get("dor", []))
        dod_text = "\n".join(f"- {item}" for item in content.get("dod", []))
        moscow = map_draft_moscow_to_backlog(str(content.get("moscow", "Should have")))

        estimate = content.get("estimate") or {}
        raw_points = estimate.get("points")
        story_points = int(raw_points) if isinstance(raw_points, int) else None

        tasks_input: list[tuple[str, str]] = []
        for t in content.get("tasks", []):
            if not isinstance(t, dict):
                continue
            t_title = str(t.get("title", "")).strip()
            t_type = map_draft_task_type_to_backlog(str(t.get("type", "Backend")))
            if t_title:
                tasks_input.append((t_title, t_type))

        new_epic_name = None
        if draft.suggested_epic_id is None:
            new_epic_name = (draft.suggested_epic_name or "").strip() or "Diseño a historias"

        created = self._backlog.create_story_from_draft(
            project_id=project_id,
            actor=actor,
            epic_id=draft.suggested_epic_id,
            new_epic_name=new_epic_name,
            sprint_id=draft.suggested_sprint_id,
            title=raw_title,
            user_role=user_role,
            reason=reason,
            acceptance_criteria=acceptance,
            definition_of_ready=dor_text,
            definition_of_done=dod_text,
            moscow_priority=moscow,
            story_points=story_points,
            tasks=tasks_input,
        )

        now = self._clock.now()
        self._repo.save_import(
            DraftImportRecord(
                draft_id=draft.id,
                story_id=created.story_id,
                story_code=created.story_code,
                actor_id=actor.id,
                idempotency_key=idempotency_key,
                created_at=now,
            )
        )

        old_status = draft.status.value
        draft.status = StoryDraftStatus.IMPORTED
        draft.suggested_epic_id = created.epic_id
        draft.version += 1
        draft.updated_at = now
        self._repo.save_draft_no_version_check(draft)
        self._repo.add_history_entry(
            StoryDraftHistoryEntry(
                id=self._id_gen.generate(),
                draft_id=draft.id,
                actor_id=actor.id,
                action=DraftHistoryAction.IMPORTED,
                field="story_id",
                old_value=old_status,
                new_value={"story_id": created.story_id, "code": created.story_code},
                at=now,
            )
        )

        return ImportedDraftItemDTO(
            draft_id=draft.id,
            story_id=created.story_id,
            code=created.story_code,
            epic_id=created.epic_id,
            tasks_created=created.tasks_created,
            already_imported=False,
        )


class ExportDraftMarkdownUseCase:
    """HU_DN_10_139: Read-only deterministic Markdown export matching project HU template."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        backlog: BacklogGatewayPort,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._backlog = backlog

    def execute(self, *, project_id: str, draft_id: str, actor: CurrentUser) -> tuple[str, str]:
        _require_project_member(self._projects, project_id, actor)
        draft = self._repo.get_draft(draft_id)
        if draft is None or draft.project_id != project_id:
            raise AppError("DRAFT_NOT_FOUND", messages.DRAFT_NOT_FOUND, ErrorKind.NOT_FOUND)

        epic_name: str | None = draft.suggested_epic_name
        if draft.suggested_epic_id is not None:
            epic = self._backlog.get_epic(project_id, draft.suggested_epic_id)
            if epic is not None:
                epic_name = epic.name

        imp = self._repo.get_import_by_draft(draft.id)
        story_code = imp.story_code if imp is not None else None
        markdown = render_draft_markdown(draft.content, story_code=story_code, epic_name=epic_name)
        filename = f"{story_code or f'borrador-{draft.id[:8]}'}.md"
        return markdown, filename
