"""SQLAlchemy repository for EP-18 Marketing Advisor."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.modules.marketing_advisor.domain.entities import (
    AssetKind,
    ComplianceAcknowledgement,
    MarketingAsset,
    MarketingAssetAnalysis,
    MarketingContextSnapshot,
    MarketingLanguage,
    MarketingMode,
    MarketingQuery,
    MarketingQueryStatus,
    MarketingSuggestion,
)
from app.modules.marketing_advisor.infrastructure.models import (
    MarketingAssetAnalysisModel,
    MarketingAssetModel,
    MarketingComplianceAckModel,
    MarketingContextSnapshotModel,
    MarketingQueryModel,
    MarketingSuggestionModel,
)


def _to_asset(m: MarketingAssetModel) -> MarketingAsset:
    return MarketingAsset(
        id=m.id,
        query_id=m.query_id,
        project_id=m.project_id,
        seq=m.seq,
        asset_kind=AssetKind(m.asset_kind),
        filename=m.filename,
        storage_key=m.storage_key,
        thumb_key=m.thumb_key,
        mime_type=m.mime_type,
        size_bytes=m.size_bytes,
        sha256=m.sha256,
        width=m.width,
        height=m.height,
        duration_seconds=m.duration_seconds,
        frame_count=m.frame_count,
        created_at=m.created_at,
        expires_at=m.expires_at,
    )


def _to_snapshot(m: MarketingContextSnapshotModel) -> MarketingContextSnapshot:
    return MarketingContextSnapshot(
        id=m.id,
        query_id=m.query_id,
        project_id=m.project_id,
        story_ids=list(m.story_ids or []),
        rendered_text=m.rendered_text,
        char_count=m.char_count,
        pii_redacted=bool(m.pii_redacted),
        confirmed_by=m.confirmed_by,
        confirmed_at=m.confirmed_at,
    )


def _to_asset_analysis(m: MarketingAssetAnalysisModel) -> MarketingAssetAnalysis:
    return MarketingAssetAnalysis(
        id=m.id,
        query_id=m.query_id,
        asset_id=m.asset_id,
        project_id=m.project_id,
        asset_sha256=m.asset_sha256,
        prompt_version=m.prompt_version,
        result=dict(m.result or {}),
        reused=bool(m.reused),
        injection_flagged=bool(m.injection_flagged),
        model_id=m.model_id,
        input_tokens=m.input_tokens,
        output_tokens=m.output_tokens,
        latency_ms=m.latency_ms,
        interaction_id=m.interaction_id,
        created_at=m.created_at,
    )


def _to_suggestion(m: MarketingSuggestionModel) -> MarketingSuggestion:
    return MarketingSuggestion(
        id=m.id,
        query_id=m.query_id,
        project_id=m.project_id,
        language=MarketingLanguage(m.language),
        prompt_version=m.prompt_version,
        content=dict(m.content or {}),
        references=list(m.references or []),
        references_requested=bool(m.references_requested),
        references_status=m.references_status,
        compliance_findings=list(m.compliance_findings or []),
        compliance_rules_version=m.compliance_rules_version,
        high_severity_count=m.high_severity_count,
        model_id=m.model_id,
        input_tokens=m.input_tokens,
        output_tokens=m.output_tokens,
        latency_ms=m.latency_ms,
        interaction_id=m.interaction_id,
        created_at=m.created_at,
    )


def _to_ack(m: MarketingComplianceAckModel) -> ComplianceAcknowledgement:
    return ComplianceAcknowledgement(
        id=m.id,
        query_id=m.query_id,
        suggestion_id=m.suggestion_id,
        user_id=m.user_id,
        rules_version=m.rules_version,
        had_high_severity=bool(m.had_high_severity),
        acknowledged_at=m.acknowledged_at,
    )


def _to_query(m: MarketingQueryModel) -> MarketingQuery:
    return MarketingQuery(
        id=m.id,
        project_id=m.project_id,
        created_by=m.created_by,
        mode=MarketingMode(m.mode),
        language=MarketingLanguage(m.language),
        brief=m.brief,
        brief_pii_redacted=bool(m.brief_pii_redacted),
        confirmed_sensitive_check=bool(m.confirmed_sensitive_check),
        status=MarketingQueryStatus(m.status),
        error_code=m.error_code,
        created_at=m.created_at,
        updated_at=m.updated_at,
        expires_at=m.expires_at,
        assets=[_to_asset(a) for a in m.assets],
        context_snapshot=_to_snapshot(m.context_snapshot) if m.context_snapshot else None,
        asset_analyses=[_to_asset_analysis(a) for a in m.asset_analyses],
        suggestion=_to_suggestion(m.suggestion) if m.suggestion else None,
        acknowledgements=[_to_ack(a) for a in m.acknowledgements],
    )


class SqlAlchemyMarketingRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save_query(self, query: MarketingQuery) -> None:
        model = MarketingQueryModel(
            id=query.id,
            project_id=query.project_id,
            created_by=query.created_by,
            mode=query.mode.value,
            language=query.language.value,
            brief=query.brief,
            brief_pii_redacted=query.brief_pii_redacted,
            confirmed_sensitive_check=query.confirmed_sensitive_check,
            status=query.status.value,
            error_code=query.error_code,
            created_at=query.created_at,
            updated_at=query.updated_at,
            expires_at=query.expires_at,
            assets=[
                MarketingAssetModel(
                    id=a.id,
                    query_id=a.query_id,
                    project_id=a.project_id,
                    seq=a.seq,
                    asset_kind=a.asset_kind.value,
                    filename=a.filename,
                    storage_key=a.storage_key,
                    thumb_key=a.thumb_key,
                    mime_type=a.mime_type,
                    size_bytes=a.size_bytes,
                    sha256=a.sha256,
                    width=a.width,
                    height=a.height,
                    duration_seconds=a.duration_seconds,
                    frame_count=a.frame_count,
                    created_at=a.created_at,
                    expires_at=a.expires_at,
                )
                for a in query.assets
            ],
        )
        self._session.add(model)
        self._session.flush()

    def update_query(self, query: MarketingQuery) -> None:
        row = self._session.get(MarketingQueryModel, query.id)
        if row is None:
            return
        row.status = query.status.value
        row.error_code = query.error_code
        row.updated_at = query.updated_at
        self._session.flush()

    def get_query(self, query_id: str) -> MarketingQuery | None:
        stmt = (
            select(MarketingQueryModel)
            .options(
                selectinload(MarketingQueryModel.assets),
                selectinload(MarketingQueryModel.context_snapshot),
                selectinload(MarketingQueryModel.asset_analyses),
                selectinload(MarketingQueryModel.suggestion),
                selectinload(MarketingQueryModel.acknowledgements),
            )
            .where(MarketingQueryModel.id == query_id)
        )
        row = self._session.scalar(stmt)
        return _to_query(row) if row is not None else None

    def get_asset(self, asset_id: str) -> MarketingAsset | None:
        row = self._session.get(MarketingAssetModel, asset_id)
        return _to_asset(row) if row is not None else None

    def list_queries(
        self,
        project_id: str,
        *,
        author_id: str | None = None,
        language: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[MarketingQuery], int]:
        base = select(MarketingQueryModel).where(MarketingQueryModel.project_id == project_id)
        if author_id:
            base = base.where(MarketingQueryModel.created_by == author_id)
        if language:
            base = base.where(MarketingQueryModel.language == language)
        if status:
            base = base.where(MarketingQueryModel.status == status)

        total = int(self._session.scalar(select(func.count()).select_from(base.subquery())) or 0)
        stmt = (
            base.options(
                selectinload(MarketingQueryModel.assets),
                selectinload(MarketingQueryModel.suggestion),
            )
            .order_by(MarketingQueryModel.created_at.desc(), MarketingQueryModel.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = list(self._session.scalars(stmt).all())
        return [_to_query(r) for r in rows], total

    def delete_query(self, query_id: str) -> None:
        row = self._session.get(MarketingQueryModel, query_id)
        if row is not None:
            self._session.delete(row)
            self._session.flush()

    def save_context_snapshot(self, snapshot: MarketingContextSnapshot) -> None:
        self._session.add(
            MarketingContextSnapshotModel(
                id=snapshot.id,
                query_id=snapshot.query_id,
                project_id=snapshot.project_id,
                story_ids=snapshot.story_ids,
                rendered_text=snapshot.rendered_text,
                char_count=snapshot.char_count,
                pii_redacted=snapshot.pii_redacted,
                confirmed_by=snapshot.confirmed_by,
                confirmed_at=snapshot.confirmed_at,
            )
        )
        self._session.flush()

    def get_context_snapshot(self, query_id: str) -> MarketingContextSnapshot | None:
        row = self._session.scalar(
            select(MarketingContextSnapshotModel).where(
                MarketingContextSnapshotModel.query_id == query_id
            )
        )
        return _to_snapshot(row) if row is not None else None

    def find_reusable_asset_analysis(
        self, project_id: str, asset_sha256: str, prompt_version: str
    ) -> MarketingAssetAnalysis | None:
        row = self._session.scalar(
            select(MarketingAssetAnalysisModel)
            .where(
                MarketingAssetAnalysisModel.project_id == project_id,
                MarketingAssetAnalysisModel.asset_sha256 == asset_sha256,
                MarketingAssetAnalysisModel.prompt_version == prompt_version,
            )
            .order_by(MarketingAssetAnalysisModel.created_at.desc())
            .limit(1)
        )
        return _to_asset_analysis(row) if row is not None else None

    def save_asset_analysis(self, analysis: MarketingAssetAnalysis) -> None:
        self._session.add(
            MarketingAssetAnalysisModel(
                id=analysis.id,
                query_id=analysis.query_id,
                asset_id=analysis.asset_id,
                project_id=analysis.project_id,
                asset_sha256=analysis.asset_sha256,
                prompt_version=analysis.prompt_version,
                result=analysis.result,
                reused=analysis.reused,
                injection_flagged=analysis.injection_flagged,
                model_id=analysis.model_id,
                input_tokens=analysis.input_tokens,
                output_tokens=analysis.output_tokens,
                latency_ms=analysis.latency_ms,
                interaction_id=analysis.interaction_id,
                created_at=analysis.created_at,
            )
        )
        self._session.flush()

    def save_suggestion(self, suggestion: MarketingSuggestion) -> None:
        # Remove previous suggestion if regenerated for the same query
        existing = self._session.scalar(
            select(MarketingSuggestionModel).where(
                MarketingSuggestionModel.query_id == suggestion.query_id
            )
        )
        if existing is not None:
            self._session.delete(existing)
            self._session.flush()

        self._session.add(
            MarketingSuggestionModel(
                id=suggestion.id,
                query_id=suggestion.query_id,
                project_id=suggestion.project_id,
                language=suggestion.language.value,
                prompt_version=suggestion.prompt_version,
                content=suggestion.content,
                references=suggestion.references,
                references_requested=suggestion.references_requested,
                references_status=suggestion.references_status,
                compliance_findings=suggestion.compliance_findings,
                compliance_rules_version=suggestion.compliance_rules_version,
                high_severity_count=suggestion.high_severity_count,
                model_id=suggestion.model_id,
                input_tokens=suggestion.input_tokens,
                output_tokens=suggestion.output_tokens,
                latency_ms=suggestion.latency_ms,
                interaction_id=suggestion.interaction_id,
                created_at=suggestion.created_at,
            )
        )
        self._session.flush()

    def save_acknowledgement(self, ack: ComplianceAcknowledgement) -> None:
        self._session.add(
            MarketingComplianceAckModel(
                id=ack.id,
                query_id=ack.query_id,
                suggestion_id=ack.suggestion_id,
                user_id=ack.user_id,
                rules_version=ack.rules_version,
                had_high_severity=ack.had_high_severity,
                acknowledged_at=ack.acknowledged_at,
            )
        )
        self._session.flush()

    def has_user_acknowledged(self, suggestion_id: str, user_id: str) -> bool:
        count = self._session.scalar(
            select(func.count())
            .select_from(MarketingComplianceAckModel)
            .where(
                MarketingComplianceAckModel.suggestion_id == suggestion_id,
                MarketingComplianceAckModel.user_id == user_id,
            )
        )
        return bool(count and count > 0)

    def find_expired_video_assets(self, now: datetime) -> list[MarketingAsset]:
        rows = self._session.scalars(
            select(MarketingAssetModel).where(
                MarketingAssetModel.asset_kind == AssetKind.VIDEO.value,
                MarketingAssetModel.expires_at.is_not(None),
                MarketingAssetModel.expires_at <= now,
            )
        ).all()
        return [_to_asset(r) for r in rows]

    def delete_asset_record(self, asset_id: str) -> None:
        row = self._session.get(MarketingAssetModel, asset_id)
        if row is not None:
            self._session.delete(row)
            self._session.flush()

    def find_expired_queries(self, now: datetime) -> list[MarketingQuery]:
        stmt = (
            select(MarketingQueryModel)
            .options(selectinload(MarketingQueryModel.assets))
            .where(MarketingQueryModel.expires_at <= now)
        )
        rows = self._session.scalars(stmt).all()
        return [_to_query(r) for r in rows]
