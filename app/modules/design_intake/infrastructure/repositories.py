"""SQLAlchemy repository implementation for EP-17 Design Intake."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, selectinload

from app.modules.design_intake.domain.design_analysis import (
    DesignAnalysis,
    DesignAnalysisStatus,
    DesignImage,
    DesignProgressStage,
    DesignUpload,
    DesignUploadStatus,
    DesignValidationStatus,
)
from app.modules.design_intake.domain.story_draft import (
    DraftHistoryAction,
    DraftImportRecord,
    StoryDraft,
    StoryDraftHistoryEntry,
    StoryDraftStatus,
    TraceStatus,
)
from app.modules.design_intake.infrastructure.models import (
    DesignAnalysisModel,
    DesignImageModel,
    DesignUploadModel,
    DraftImportModel,
    StoryDraftHistoryModel,
    StoryDraftModel,
)


def _image_to_domain(m: DesignImageModel) -> DesignImage:
    return DesignImage(
        id=m.id,
        upload_id=m.upload_id,
        seq=int(m.seq),
        storage_key=m.storage_key,
        thumb_key=m.thumb_key,
        mime_type=m.mime_type,
        size_bytes=int(m.size_bytes),
        sha256=m.sha256,
        width=int(m.width),
        height=int(m.height),
    )


def _upload_to_domain(m: DesignUploadModel) -> DesignUpload:
    return DesignUpload(
        id=m.id,
        project_id=m.project_id,
        uploaded_by=m.uploaded_by,
        title=m.title,
        status=DesignUploadStatus(m.status),
        confirmed_sensitive_check=bool(m.confirmed_sensitive_check),
        created_at=m.created_at,
        expires_at=m.expires_at,
        images=[_image_to_domain(img) for img in sorted(m.images, key=lambda x: x.seq)],
    )


def _analysis_to_domain(m: DesignAnalysisModel) -> DesignAnalysis:
    return DesignAnalysis(
        id=m.id,
        upload_id=m.upload_id,
        project_id=m.project_id,
        requested_by=m.requested_by,
        status=DesignAnalysisStatus(m.status),
        progress_stage=DesignProgressStage(m.progress_stage) if m.progress_stage else None,
        reuse_key=m.reuse_key,
        prompt_version=m.prompt_version,
        schema_version=m.schema_version,
        result=dict(m.result) if isinstance(m.result, dict) else None,
        validation_status=DesignValidationStatus(m.validation_status),
        validated_by=m.validated_by,
        validated_at=m.validated_at,
        error_code=m.error_code,
        interaction_id=m.interaction_id,
        created_at=m.created_at,
        input_tokens=int(m.input_tokens or 0),
        output_tokens=int(m.output_tokens or 0),
        latency_ms=int(m.latency_ms or 0),
        model_id=m.model_id,
        injection_flagged=bool(m.injection_flagged),
    )


def _draft_to_domain(m: StoryDraftModel) -> StoryDraft:
    return StoryDraft(
        id=m.id,
        analysis_id=m.analysis_id,
        project_id=m.project_id,
        created_by=m.created_by,
        position=int(m.position),
        status=StoryDraftStatus(m.status),
        version=int(m.version),
        content=dict(m.content),
        original_content=dict(m.original_content),
        trace_status=TraceStatus(m.trace_status),
        suggested_epic_id=m.suggested_epic_id,
        suggested_epic_name=m.suggested_epic_name,
        suggested_sprint_id=m.suggested_sprint_id,
        placement_reason=m.placement_reason,
        duplicate_candidates=list(m.duplicate_candidates or []),
        duplicate_override=bool(m.duplicate_override),
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


class SqlAlchemyDesignIntakeRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save_upload(self, upload: DesignUpload) -> None:
        model = DesignUploadModel(
            id=upload.id,
            project_id=upload.project_id,
            uploaded_by=upload.uploaded_by,
            title=upload.title,
            status=upload.status.value,
            confirmed_sensitive_check=upload.confirmed_sensitive_check,
            created_at=upload.created_at,
            expires_at=upload.expires_at,
        )
        self._session.add(model)
        self._session.flush()
        for img in upload.images:
            self._session.add(
                DesignImageModel(
                    id=img.id,
                    upload_id=upload.id,
                    seq=img.seq,
                    storage_key=img.storage_key,
                    thumb_key=img.thumb_key,
                    mime_type=img.mime_type,
                    size_bytes=img.size_bytes,
                    sha256=img.sha256,
                    width=img.width,
                    height=img.height,
                )
            )
        self._session.flush()

    def get_upload(self, upload_id: str) -> DesignUpload | None:
        stmt = (
            select(DesignUploadModel)
            .options(selectinload(DesignUploadModel.images))
            .where(DesignUploadModel.id == upload_id)
        )
        row = self._session.scalars(stmt).first()
        return _upload_to_domain(row) if row is not None else None

    def list_uploads_by_project(self, project_id: str) -> list[DesignUpload]:
        stmt = (
            select(DesignUploadModel)
            .options(selectinload(DesignUploadModel.images))
            .where(DesignUploadModel.project_id == project_id)
            .order_by(DesignUploadModel.created_at.desc())
        )
        rows = self._session.scalars(stmt).all()
        return [_upload_to_domain(r) for r in rows]

    def update_upload_status(self, upload_id: str, status: str) -> None:
        self._session.execute(
            update(DesignUploadModel).where(DesignUploadModel.id == upload_id).values(status=status)
        )
        self._session.flush()

    def get_image(self, image_id: str) -> DesignImage | None:
        row = self._session.get(DesignImageModel, image_id)
        return _image_to_domain(row) if row is not None else None

    def list_expired_uploads(self, cutoff: datetime, limit: int = 50) -> list[DesignUpload]:
        stmt = (
            select(DesignUploadModel)
            .options(selectinload(DesignUploadModel.images))
            .where(DesignUploadModel.expires_at <= cutoff)
            .limit(limit)
        )
        rows = self._session.scalars(stmt).all()
        return [_upload_to_domain(r) for r in rows if r.images]

    def clear_upload_images(self, upload_id: str) -> None:
        self._session.execute(
            delete(DesignImageModel).where(DesignImageModel.upload_id == upload_id)
        )
        self._session.flush()

    def save_analysis(self, analysis: DesignAnalysis) -> None:
        row = DesignAnalysisModel(
            id=analysis.id,
            upload_id=analysis.upload_id,
            project_id=analysis.project_id,
            requested_by=analysis.requested_by,
            status=analysis.status.value,
            progress_stage=analysis.progress_stage.value if analysis.progress_stage else None,
            reuse_key=analysis.reuse_key,
            prompt_version=analysis.prompt_version,
            schema_version=analysis.schema_version,
            result=analysis.result,
            validation_status=analysis.validation_status.value,
            validated_by=analysis.validated_by,
            validated_at=analysis.validated_at,
            error_code=analysis.error_code,
            interaction_id=analysis.interaction_id,
            input_tokens=analysis.input_tokens,
            output_tokens=analysis.output_tokens,
            latency_ms=analysis.latency_ms,
            model_id=analysis.model_id,
            injection_flagged=analysis.injection_flagged,
            created_at=analysis.created_at,
        )
        self._session.add(row)
        self._session.flush()

    def update_analysis(self, analysis: DesignAnalysis) -> None:
        row = self._session.get(DesignAnalysisModel, analysis.id)
        if row is None:
            return
        row.status = analysis.status.value
        row.progress_stage = analysis.progress_stage.value if analysis.progress_stage else None
        row.result = analysis.result
        row.validation_status = analysis.validation_status.value
        row.validated_by = analysis.validated_by
        row.validated_at = analysis.validated_at
        row.error_code = analysis.error_code
        row.interaction_id = analysis.interaction_id
        row.input_tokens = analysis.input_tokens
        row.output_tokens = analysis.output_tokens
        row.latency_ms = analysis.latency_ms
        row.model_id = analysis.model_id
        row.injection_flagged = analysis.injection_flagged
        self._session.flush()

    def get_analysis(self, analysis_id: str) -> DesignAnalysis | None:
        row = self._session.get(DesignAnalysisModel, analysis_id)
        return _analysis_to_domain(row) if row is not None else None

    def list_analyses_by_upload(self, upload_id: str) -> list[DesignAnalysis]:
        stmt = (
            select(DesignAnalysisModel)
            .where(DesignAnalysisModel.upload_id == upload_id)
            .order_by(DesignAnalysisModel.created_at.desc())
        )
        return [_analysis_to_domain(r) for r in self._session.scalars(stmt).all()]

    def find_done_analysis_by_reuse_key(
        self, project_id: str, reuse_key: str
    ) -> DesignAnalysis | None:
        stmt = (
            select(DesignAnalysisModel)
            .where(
                DesignAnalysisModel.project_id == project_id,
                DesignAnalysisModel.reuse_key == reuse_key,
                DesignAnalysisModel.status == DesignAnalysisStatus.DONE.value,
            )
            .order_by(DesignAnalysisModel.created_at.desc())
            .limit(1)
        )
        row = self._session.scalars(stmt).first()
        return _analysis_to_domain(row) if row is not None else None

    def save_drafts(self, drafts: list[StoryDraft]) -> None:
        for d in drafts:
            self._session.add(
                StoryDraftModel(
                    id=d.id,
                    analysis_id=d.analysis_id,
                    project_id=d.project_id,
                    created_by=d.created_by,
                    position=d.position,
                    status=d.status.value,
                    version=d.version,
                    content=d.content,
                    original_content=d.original_content,
                    trace_status=d.trace_status.value,
                    suggested_epic_id=d.suggested_epic_id,
                    suggested_epic_name=d.suggested_epic_name,
                    suggested_sprint_id=d.suggested_sprint_id,
                    placement_reason=d.placement_reason,
                    duplicate_candidates=d.duplicate_candidates,
                    duplicate_override=d.duplicate_override,
                    created_at=d.created_at,
                    updated_at=d.updated_at,
                )
            )
        self._session.flush()

    def get_draft(self, draft_id: str) -> StoryDraft | None:
        row = self._session.get(StoryDraftModel, draft_id)
        return _draft_to_domain(row) if row is not None else None

    def list_drafts_by_analysis(self, analysis_id: str) -> list[StoryDraft]:
        stmt = (
            select(StoryDraftModel)
            .where(StoryDraftModel.analysis_id == analysis_id)
            .order_by(StoryDraftModel.position.asc())
        )
        return [_draft_to_domain(r) for r in self._session.scalars(stmt).all()]

    def update_draft_with_version(self, draft: StoryDraft, expected_version: int) -> bool:
        stmt = (
            update(StoryDraftModel)
            .where(
                StoryDraftModel.id == draft.id,
                StoryDraftModel.version == expected_version,
            )
            .values(
                status=draft.status.value,
                version=draft.version,
                content=draft.content,
                trace_status=draft.trace_status.value,
                suggested_epic_id=draft.suggested_epic_id,
                suggested_epic_name=draft.suggested_epic_name,
                suggested_sprint_id=draft.suggested_sprint_id,
                placement_reason=draft.placement_reason,
                duplicate_candidates=draft.duplicate_candidates,
                duplicate_override=draft.duplicate_override,
                updated_at=draft.updated_at,
            )
        )
        res = self._session.execute(stmt)
        self._session.flush()
        return int(getattr(res, "rowcount", 0) or 0) == 1

    def save_draft_no_version_check(self, draft: StoryDraft) -> None:
        row = self._session.get(StoryDraftModel, draft.id)
        if row is None:
            return
        row.status = draft.status.value
        row.version = draft.version
        row.content = draft.content
        row.trace_status = draft.trace_status.value
        row.suggested_epic_id = draft.suggested_epic_id
        row.suggested_epic_name = draft.suggested_epic_name
        row.suggested_sprint_id = draft.suggested_sprint_id
        row.placement_reason = draft.placement_reason
        row.duplicate_candidates = draft.duplicate_candidates
        row.duplicate_override = draft.duplicate_override
        row.updated_at = draft.updated_at
        self._session.flush()

    def next_draft_position(self, analysis_id: str) -> int:
        stmt = select(func.coalesce(func.max(StoryDraftModel.position), 0)).where(
            StoryDraftModel.analysis_id == analysis_id
        )
        current_max = self._session.scalar(stmt)
        return int(current_max or 0) + 1

    def add_history_entry(self, entry: StoryDraftHistoryEntry) -> None:
        self._session.add(
            StoryDraftHistoryModel(
                id=entry.id,
                draft_id=entry.draft_id,
                actor_id=entry.actor_id,
                action=entry.action.value,
                field=entry.field,
                old_value=entry.old_value,
                new_value=entry.new_value,
                at=entry.at,
            )
        )
        self._session.flush()

    def list_history(self, draft_id: str) -> list[StoryDraftHistoryEntry]:
        stmt = (
            select(StoryDraftHistoryModel)
            .where(StoryDraftHistoryModel.draft_id == draft_id)
            .order_by(StoryDraftHistoryModel.at.asc())
        )
        rows = self._session.scalars(stmt).all()
        return [
            StoryDraftHistoryEntry(
                id=r.id,
                draft_id=r.draft_id,
                actor_id=r.actor_id,
                action=DraftHistoryAction(r.action),
                field=r.field,
                old_value=r.old_value,
                new_value=r.new_value,
                at=r.at,
            )
            for r in rows
        ]

    def get_import_by_draft(self, draft_id: str) -> DraftImportRecord | None:
        row = self._session.get(DraftImportModel, draft_id)
        if row is None:
            return None
        return DraftImportRecord(
            draft_id=row.draft_id,
            story_id=row.story_id,
            story_code=row.story_code,
            actor_id=row.actor_id,
            idempotency_key=row.idempotency_key,
            created_at=row.created_at,
        )

    def save_import(self, record: DraftImportRecord) -> None:
        self._session.add(
            DraftImportModel(
                draft_id=record.draft_id,
                story_id=record.story_id,
                story_code=record.story_code,
                actor_id=record.actor_id,
                idempotency_key=record.idempotency_key,
                created_at=record.created_at,
            )
        )
        self._session.flush()
