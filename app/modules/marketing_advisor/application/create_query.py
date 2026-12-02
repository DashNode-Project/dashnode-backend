"""HU_DN_11_140 & HU_DN_11_146: Create, read, list history, delete, serve media, and purge."""

from __future__ import annotations

import logging
import math
from datetime import timedelta

from app.modules.marketing_advisor.api.schemas import (
    AssetAnalysisDTO,
    ComplianceAckDTO,
    ComplianceFindingDTO,
    ContextSnapshotDTO,
    CreateMarketingQueryResponse,
    DeleteMarketingQueryResponse,
    MarketingAssetDTO,
    MarketingHistoryItemDTO,
    MarketingHistoryListResponse,
    MarketingQueryDetailResponse,
    MarketingSuggestionDTO,
    MarketReferenceDTO,
)
from app.modules.marketing_advisor.domain import messages
from app.modules.marketing_advisor.domain.entities import (
    AssetKind,
    MarketingAsset,
    MarketingLanguage,
    MarketingMode,
    MarketingQuery,
    MarketingQueryStatus,
    can_delete_query,
)
from app.modules.marketing_advisor.domain.rules import (
    MAX_ASSETS,
    MAX_TOTAL_BYTES,
    MIN_ASSETS,
    validate_and_clean_asset,
    validate_brief,
)
from app.modules.marketing_advisor.ports.providers import (
    MarketingAuditPort,
    MarketingProjectAccessPort,
)
from app.modules.marketing_advisor.ports.storage import (
    MarketingRepositoryPort,
    MarketingSignedUrlPort,
    MarketingStoragePort,
)
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind

logger = logging.getLogger(__name__)


def require_marketing_project_member(
    projects: MarketingProjectAccessPort, project_id: str, actor: CurrentUser
) -> None:
    if not projects.project_exists(project_id):
        raise AppError("PROJECT_ACCESS_DENIED", messages.PROJECT_ACCESS_DENIED, ErrorKind.FORBIDDEN)
    if actor.role != "admin" and not projects.is_active_member(project_id, actor.id):
        raise AppError("PROJECT_ACCESS_DENIED", messages.PROJECT_ACCESS_DENIED, ErrorKind.FORBIDDEN)


def build_asset_dto(
    asset: MarketingAsset,
    signed_urls: MarketingSignedUrlPort,
    ttl_seconds: int,
) -> MarketingAssetDTO:
    signed = signed_urls.build_signed_url(
        project_id=asset.project_id,
        asset_id=asset.id,
        variant="full",
        ttl_seconds=ttl_seconds,
    )
    thumb = (
        signed_urls.build_signed_url(
            project_id=asset.project_id,
            asset_id=asset.id,
            variant="thumb",
            ttl_seconds=ttl_seconds,
        )
        if asset.thumb_key
        else None
    )
    return MarketingAssetDTO(
        id=asset.id,
        seq=asset.seq,
        asset_kind=asset.asset_kind.value,
        filename=asset.filename,
        mime_type=asset.mime_type,
        size_bytes=asset.size_bytes,
        sha256=asset.sha256,
        width=asset.width,
        height=asset.height,
        duration_seconds=asset.duration_seconds,
        frame_count=asset.frame_count,
        signed_url=signed,
        thumb_url=thumb,
    )


class CreateMarketingQueryUseCase:
    """HU_DN_11_140: Create marketing query in DRAFT with 1-3 validated media assets + brief."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
        storage: MarketingStoragePort,
        signed_urls: MarketingSignedUrlPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
        video_retention_days: int = 90,
        query_retention_days: int = 365,
        signed_url_ttl_seconds: int = 300,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._storage = storage
        self._signed_urls = signed_urls
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow
        self._video_retention_days = video_retention_days
        self._query_retention_days = query_retention_days
        self._signed_url_ttl_seconds = signed_url_ttl_seconds

    def execute(
        self,
        *,
        project_id: str,
        raw_files: list[tuple[str, bytes]],
        brief: str,
        mode: str,
        language: str,
        confirmed_sensitive_check: bool,
        actor: CurrentUser,
    ) -> CreateMarketingQueryResponse:
        require_marketing_project_member(self._projects, project_id, actor)

        if not confirmed_sensitive_check:
            raise AppError(
                "SENSITIVE_CHECK_REQUIRED",
                messages.SENSITIVE_CHECK_REQUIRED,
                ErrorKind.UNPROCESSABLE,
                {"confirmed_sensitive_check": messages.SENSITIVE_CHECK_REQUIRED},
            )

        if len(raw_files) < MIN_ASSETS or len(raw_files) > MAX_ASSETS:
            raise AppError(
                "ASSETS_COUNT_INVALID",
                messages.ASSETS_COUNT_INVALID,
                ErrorKind.UNPROCESSABLE,
                {"files": messages.ASSETS_COUNT_INVALID},
            )

        total_raw = sum(len(data) for _, data in raw_files)
        if total_raw > MAX_TOTAL_BYTES:
            raise AppError(
                "FILE_TOO_LARGE",
                messages.TOTAL_SIZE_EXCEEDED,
                ErrorKind.PAYLOAD_TOO_LARGE,
                {"files": messages.TOTAL_SIZE_EXCEEDED},
            )

        cleaned_brief, pii_redacted = validate_brief(brief)

        try:
            mode_enum = MarketingMode(mode.strip().upper() if mode else "IMAGE_ONLY")
        except ValueError as exc:
            raise AppError(
                "VALIDATION_ERROR",
                "Modo de consulta no válido.",
                ErrorKind.UNPROCESSABLE,
            ) from exc

        try:
            lang_enum = MarketingLanguage(language.strip().lower() if language else "es")
        except ValueError as exc:
            raise AppError(
                "VALIDATION_ERROR",
                "Idioma de respuesta no válido.",
                ErrorKind.UNPROCESSABLE,
            ) from exc

        cleaned_files = [(fname, validate_and_clean_asset(data)) for fname, data in raw_files]

        now = self._clock.now()
        query_id = self._id_gen.generate()
        written_keys: list[str] = []
        assets: list[MarketingAsset] = []

        try:
            for seq, (orig_name, cleaned) in enumerate(cleaned_files, start=1):
                asset_id = self._id_gen.generate()
                safe_name = (orig_name or f"asset-{seq}{cleaned.extension}").strip()[:160]
                storage_key = f"{project_id}/{query_id}/{asset_id}{cleaned.extension}"
                self._storage.save_bytes(storage_key, cleaned.sanitized_bytes)
                written_keys.append(storage_key)

                thumb_key: str | None = None
                if cleaned.thumb_bytes is not None:
                    thumb_key = f"{project_id}/{query_id}/{asset_id}_thumb.png"
                    self._storage.save_bytes(thumb_key, cleaned.thumb_bytes)
                    written_keys.append(thumb_key)

                asset_expires = (
                    now + timedelta(days=self._video_retention_days)
                    if cleaned.asset_kind == AssetKind.VIDEO
                    else now + timedelta(days=self._query_retention_days)
                )
                assets.append(
                    MarketingAsset(
                        id=asset_id,
                        query_id=query_id,
                        project_id=project_id,
                        seq=seq,
                        asset_kind=cleaned.asset_kind,
                        filename=safe_name,
                        storage_key=storage_key,
                        thumb_key=thumb_key,
                        mime_type=cleaned.mime_type,
                        size_bytes=cleaned.size_bytes,
                        sha256=cleaned.sha256,
                        width=cleaned.width,
                        height=cleaned.height,
                        duration_seconds=cleaned.duration_seconds,
                        frame_count=cleaned.frame_count,
                        created_at=now,
                        expires_at=asset_expires,
                    )
                )

            query = MarketingQuery(
                id=query_id,
                project_id=project_id,
                created_by=actor.id,
                mode=mode_enum,
                language=lang_enum,
                brief=cleaned_brief,
                brief_pii_redacted=pii_redacted,
                confirmed_sensitive_check=True,
                status=MarketingQueryStatus.DRAFT,
                error_code=None,
                created_at=now,
                updated_at=now,
                expires_at=now + timedelta(days=self._query_retention_days),
                assets=assets,
            )

            with self._uow:
                self._repo.save_query(query)
                self._uow.commit()
        except Exception:
            for key in written_keys:
                try:
                    self._storage.delete_key(key)
                except Exception:
                    logger.warning("Cleanup failed for marketing asset key %s", key)
            raise

        return CreateMarketingQueryResponse(
            query_id=query.id,
            status=query.status.value,
            mode=query.mode.value,
            language=query.language.value,
            brief=query.brief,
            brief_pii_redacted=query.brief_pii_redacted,
            pii_notice=messages.BRIEF_PII_REDACTED if pii_redacted else None,
            assets=[
                build_asset_dto(a, self._signed_urls, self._signed_url_ttl_seconds) for a in assets
            ],
            created_at=query.created_at,
            message=messages.QUERY_CREATED,
        )


class GetMarketingQueryUseCase:
    """Read-only full detail of a marketing query for any active project member."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
        signed_urls: MarketingSignedUrlPort,
        signed_url_ttl_seconds: int = 300,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._signed_urls = signed_urls
        self._signed_url_ttl_seconds = signed_url_ttl_seconds

    def execute(
        self, *, project_id: str, query_id: str, actor: CurrentUser
    ) -> MarketingQueryDetailResponse:
        require_marketing_project_member(self._projects, project_id, actor)
        query = self._repo.get_query(query_id)
        if query is None or query.project_id != project_id:
            raise AppError("QUERY_NOT_FOUND", messages.QUERY_NOT_FOUND, ErrorKind.NOT_FOUND)

        user_ids = {query.created_by} | {a.user_id for a in query.acknowledgements}
        names = self._projects.get_user_names(user_ids)

        snapshot_dto = (
            ContextSnapshotDTO(
                id=query.context_snapshot.id,
                story_ids=query.context_snapshot.story_ids,
                rendered_text=query.context_snapshot.rendered_text,
                char_count=query.context_snapshot.char_count,
                pii_redacted=query.context_snapshot.pii_redacted,
                confirmed_by=query.context_snapshot.confirmed_by,
                confirmed_at=query.context_snapshot.confirmed_at,
            )
            if query.context_snapshot
            else None
        )

        analyses_dtos = [
            AssetAnalysisDTO(
                id=an.id,
                asset_id=an.asset_id,
                reused=an.reused,
                injection_flagged=an.injection_flagged,
                result=an.result,
                model_id=an.model_id,
                input_tokens=an.input_tokens,
                output_tokens=an.output_tokens,
                latency_ms=an.latency_ms,
                created_at=an.created_at,
            )
            for an in query.asset_analyses
        ]

        sugg_dto: MarketingSuggestionDTO | None = None
        acknowledged_by_me = False
        if query.suggestion is not None:
            s = query.suggestion
            sugg_dto = MarketingSuggestionDTO(
                id=s.id,
                language=s.language.value,
                prompt_version=s.prompt_version,
                content=s.content,
                references=[MarketReferenceDTO(**r) for r in s.references],
                references_requested=s.references_requested,
                references_status=s.references_status,
                compliance_findings=[ComplianceFindingDTO(**f) for f in s.compliance_findings],
                compliance_rules_version=s.compliance_rules_version,
                high_severity_count=s.high_severity_count,
                model_id=s.model_id,
                input_tokens=s.input_tokens,
                output_tokens=s.output_tokens,
                latency_ms=s.latency_ms,
                interaction_id=s.interaction_id,
                created_at=s.created_at,
            )
            acknowledged_by_me = any(
                ack.user_id == actor.id and ack.suggestion_id == s.id
                for ack in query.acknowledgements
            )

        ack_dtos = [
            ComplianceAckDTO(
                id=ack.id,
                user_id=ack.user_id,
                user_name=names.get(ack.user_id, "Usuario"),
                rules_version=ack.rules_version,
                had_high_severity=ack.had_high_severity,
                acknowledged_at=ack.acknowledged_at,
            )
            for ack in query.acknowledgements
        ]

        return MarketingQueryDetailResponse(
            id=query.id,
            project_id=query.project_id,
            created_by=query.created_by,
            author_name=names.get(query.created_by, "Usuario"),
            mode=query.mode.value,
            language=query.language.value,
            brief=query.brief,
            brief_pii_redacted=query.brief_pii_redacted,
            status=query.status.value,
            error_code=query.error_code,
            assets=[
                build_asset_dto(a, self._signed_urls, self._signed_url_ttl_seconds)
                for a in query.assets
            ],
            context_snapshot=snapshot_dto,
            asset_analyses=analyses_dtos,
            suggestion=sugg_dto,
            acknowledgements=ack_dtos,
            acknowledged_by_current_user=acknowledged_by_me,
            can_delete=can_delete_query(actor.id, actor.role, query.created_by),
            created_at=query.created_at,
            updated_at=query.updated_at,
            expires_at=query.expires_at,
        )


class ListMarketingHistoryUseCase:
    """HU_DN_11_146: Paginated (20/page) project history with author/language/status filters."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
    ) -> None:
        self._repo = repo
        self._projects = projects

    def execute(
        self,
        *,
        project_id: str,
        actor: CurrentUser,
        author_id: str | None = None,
        language: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> MarketingHistoryListResponse:
        require_marketing_project_member(self._projects, project_id, actor)
        safe_page = max(1, page)
        safe_size = max(1, min(20, page_size))

        rows, total = self._repo.list_queries(
            project_id,
            author_id=author_id or None,
            language=language or None,
            status=status or None,
            page=safe_page,
            page_size=safe_size,
        )
        names = self._projects.get_user_names({q.created_by for q in rows})
        items = [
            MarketingHistoryItemDTO(
                id=q.id,
                created_by=q.created_by,
                author_name=names.get(q.created_by, "Usuario"),
                mode=q.mode.value,
                language=q.language.value,
                status=q.status.value,
                brief_summary=q.brief[:100],
                findings_count=len(q.suggestion.compliance_findings) if q.suggestion else 0,
                high_severity_count=q.suggestion.high_severity_count if q.suggestion else 0,
                asset_count=len(q.assets),
                can_delete=can_delete_query(actor.id, actor.role, q.created_by),
                created_at=q.created_at,
            )
            for q in rows
        ]
        total_pages = max(1, math.ceil(total / safe_size)) if total > 0 else 1
        return MarketingHistoryListResponse(
            items=items,
            page=safe_page,
            page_size=safe_size,
            total=total,
            total_pages=total_pages,
            message=messages.HISTORY_EMPTY if total == 0 else None,
        )


class DeleteMarketingQueryUseCase:
    """HU_DN_11_146: Author/Admin deletes query, snapshot, suggestion, assets + audit."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
        storage: MarketingStoragePort,
        audit: MarketingAuditPort,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._storage = storage
        self._audit = audit
        self._uow = uow

    def execute(
        self, *, project_id: str, query_id: str, actor: CurrentUser
    ) -> DeleteMarketingQueryResponse:
        require_marketing_project_member(self._projects, project_id, actor)
        query = self._repo.get_query(query_id)
        if query is None or query.project_id != project_id:
            raise AppError("QUERY_NOT_FOUND", messages.QUERY_NOT_FOUND, ErrorKind.NOT_FOUND)

        if not can_delete_query(actor.id, actor.role, query.created_by):
            raise AppError("DELETE_FORBIDDEN", messages.DELETE_FORBIDDEN, ErrorKind.FORBIDDEN)

        keys_to_delete: list[str] = []
        for asset in query.assets:
            keys_to_delete.append(asset.storage_key)
            if asset.thumb_key:
                keys_to_delete.append(asset.thumb_key)

        with self._uow:
            self._repo.delete_query(query.id)
            self._audit.record_query_deleted(
                project_id=project_id, query_id=query.id, actor_id=actor.id
            )
            self._uow.commit()

        for key in keys_to_delete:
            try:
                self._storage.delete_key(key)
            except Exception:
                logger.warning("Failed to remove stored asset %s during query deletion", key)

        return DeleteMarketingQueryResponse(query_id=query.id, message=messages.QUERY_DELETED)


class GetMarketingAssetContentUseCase:
    """Serve private marketing media asset with HMAC signature + active membership check."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
        storage: MarketingStoragePort,
        signed_urls: MarketingSignedUrlPort,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._storage = storage
        self._signed_urls = signed_urls

    def execute(
        self,
        *,
        project_id: str,
        asset_id: str,
        variant: str,
        expires: int,
        signature: str,
        actor: CurrentUser,
    ) -> tuple[bytes, str]:
        require_marketing_project_member(self._projects, project_id, actor)
        if not self._signed_urls.verify_signature(
            project_id=project_id,
            asset_id=asset_id,
            variant=variant,
            expires=expires,
            signature=signature,
        ):
            raise AppError("SIGNATURE_INVALID", messages.SIGNATURE_INVALID, ErrorKind.FORBIDDEN)

        asset = self._repo.get_asset(asset_id)
        if asset is None or asset.project_id != project_id:
            raise AppError("ASSET_NOT_FOUND", messages.ASSET_NOT_FOUND, ErrorKind.NOT_FOUND)

        key = asset.thumb_key if (variant == "thumb" and asset.thumb_key) else asset.storage_key
        mime = "image/png" if (variant == "thumb" and asset.thumb_key) else asset.mime_type
        return self._storage.read_bytes(key), mime


class PurgeExpiredMarketingDataUseCase:
    """MKT-06 retention policy: purge video files > 90 days and full queries > 365 days."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        storage: MarketingStoragePort,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._storage = storage
        self._clock = clock
        self._uow = uow

    def execute(self) -> tuple[int, int]:
        """Returns `(purged_videos_count, purged_queries_count)`."""
        now = self._clock.now()
        expired_videos = self._repo.find_expired_video_assets(now)
        expired_queries = self._repo.find_expired_queries(now)
        expired_query_ids = {q.id for q in expired_queries}

        video_count = 0
        for vid in expired_videos:
            if vid.query_id in expired_query_ids:
                continue
            try:
                self._storage.delete_key(vid.storage_key)
                if vid.thumb_key:
                    self._storage.delete_key(vid.thumb_key)
            except Exception:
                logger.warning("Failed deleting expired video file %s", vid.storage_key)
            with self._uow:
                self._repo.delete_asset_record(vid.id)
                self._uow.commit()
            video_count += 1

        query_count = 0
        for q in expired_queries:
            for asset in q.assets:
                try:
                    self._storage.delete_key(asset.storage_key)
                    if asset.thumb_key:
                        self._storage.delete_key(asset.thumb_key)
                except Exception:
                    logger.warning("Failed deleting expired query asset %s", asset.storage_key)
            with self._uow:
                self._repo.delete_query(q.id)
                self._uow.commit()
            query_count += 1

        return video_count, query_count
