"""HU_DN_11_142: Analyze attached images/videos (mkt-asset-v1), hash reuse (MKT-13), quota."""

from __future__ import annotations

import logging

from pydantic import ValidationError

from app.modules.marketing_advisor.api.schemas import AnalyzeAssetsResponse, AssetAnalysisDTO
from app.modules.marketing_advisor.application.create_query import require_marketing_project_member
from app.modules.marketing_advisor.domain import messages
from app.modules.marketing_advisor.domain.entities import (
    ASSET_ANALYSIS_PROMPT_VERSION,
    AssetKind,
    MarketingAssetAnalysis,
    MarketingQueryStatus,
)
from app.modules.marketing_advisor.domain.schemas import sanitize_and_validate_asset_analysis
from app.modules.marketing_advisor.ports.providers import (
    MarketingAssetAnalyzerPort,
    MarketingInteractionPort,
    MarketingProjectAccessPort,
    MarketingQuotaPort,
)
from app.modules.marketing_advisor.ports.storage import (
    MarketingRepositoryPort,
    MarketingStoragePort,
)
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind

logger = logging.getLogger(__name__)


class AnalyzeMarketingAssetsUseCase:
    """HU_DN_11_142: Extract visual description, tone, implicit message, and frame notes."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
        storage: MarketingStoragePort,
        analyzer: MarketingAssetAnalyzerPort,
        quota: MarketingQuotaPort,
        interactions: MarketingInteractionPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._storage = storage
        self._analyzer = analyzer
        self._quota = quota
        self._interactions = interactions
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self, *, project_id: str, query_id: str, actor: CurrentUser
    ) -> AnalyzeAssetsResponse:
        require_marketing_project_member(self._projects, project_id, actor)
        query = self._repo.get_query(query_id)
        if query is None or query.project_id != project_id:
            raise AppError("QUERY_NOT_FOUND", messages.QUERY_NOT_FOUND, ErrorKind.NOT_FOUND)
        if not query.assets:
            raise AppError("ASSET_NOT_FOUND", messages.ASSET_NOT_FOUND, ErrorKind.UNPROCESSABLE)

        existing_by_asset = {a.asset_id: a for a in query.asset_analyses}
        results: list[MarketingAssetAnalysis] = []

        # Determine which assets need a fresh provider call (MKT-13 hash reuse inside project)
        to_call: list[tuple[int, str]] = []
        reusable_map: dict[str, MarketingAssetAnalysis] = {}
        for idx, asset in enumerate(query.assets, start=1):
            if asset.id in existing_by_asset:
                results.append(existing_by_asset[asset.id])
                continue
            cached = self._repo.find_reusable_asset_analysis(
                project_id, asset.sha256, ASSET_ANALYSIS_PROMPT_VERSION
            )
            if cached is not None:
                reusable_map[asset.id] = cached
            else:
                to_call.append((idx, asset.id))

        interaction_id: str | None = None
        if to_call:
            self._quota.check_and_consume_analysis_quota(user_id=actor.id)
            try:
                interaction_id = self._interactions.start_pending(
                    user_id=actor.id,
                    project_id=project_id,
                    source="MARKETING_QUERY",
                    request_text=(
                        f"marketing_asset_analysis:{query_id} assets:{len(to_call)} "
                        f"prompt:{ASSET_ANALYSIS_PROMPT_VERSION}"
                    ),
                )
            except Exception as exc:
                logger.exception("Fail-closed marketing interaction registry failed: %s", exc)
                raise AppError(
                    "INTERACTION_REGISTRY_FAILED",
                    messages.INTERACTION_REGISTRY_FAILED,
                    ErrorKind.UNAVAILABLE,
                ) from exc

        now = self._clock.now()
        total_in = 0
        total_out = 0
        total_latency = 0
        last_model: str | None = None
        step_order = 0

        try:
            for asset in query.assets:
                if asset.id in existing_by_asset:
                    continue
                if asset.id in reusable_map:
                    cached = reusable_map[asset.id]
                    cloned = MarketingAssetAnalysis(
                        id=self._id_gen.generate(),
                        query_id=query.id,
                        asset_id=asset.id,
                        project_id=project_id,
                        asset_sha256=asset.sha256,
                        prompt_version=ASSET_ANALYSIS_PROMPT_VERSION,
                        result=dict(cached.result),
                        reused=True,
                        injection_flagged=cached.injection_flagged,
                        model_id=cached.model_id,
                        input_tokens=0,
                        output_tokens=0,
                        latency_ms=0,
                        interaction_id=None,
                        created_at=now,
                    )
                    with self._uow:
                        self._repo.save_asset_analysis(cloned)
                        self._uow.commit()
                    results.append(cloned)
                    continue

                step_order += 1
                is_video = asset.asset_kind == AssetKind.VIDEO
                try:
                    raw_bytes = self._storage.read_bytes(asset.storage_key)
                except Exception as exc:
                    raise AppError(
                        "VIDEO_PROCESSING_ERROR" if is_video else "AI_PROVIDER_ERROR",
                        messages.VIDEO_PROCESSING_ERROR if is_video else messages.TECHNICAL_FAILURE,
                        ErrorKind.UNPROCESSABLE if is_video else ErrorKind.UNAVAILABLE,
                    ) from exc

                out = self._analyzer.analyze_asset(
                    asset_bytes=raw_bytes,
                    mime_type=asset.mime_type,
                    is_video=is_video,
                    duration_seconds=asset.duration_seconds,
                    frame_count=asset.frame_count,
                    prompt_version=ASSET_ANALYSIS_PROMPT_VERSION,
                )
                total_in += out.input_tokens
                total_out += out.output_tokens
                total_latency += out.latency_ms
                last_model = out.model_id

                try:
                    validated, injection_flagged = sanitize_and_validate_asset_analysis(
                        out.raw_result, is_video=is_video
                    )
                except ValidationError as verr:
                    if interaction_id:
                        self._interactions.record_step(
                            interaction_id=interaction_id,
                            step_order=step_order,
                            step_type="MARKETING_ASSET_ANALYSIS",
                            status="ERROR",
                            model_id=out.model_id,
                            input_tokens=out.input_tokens,
                            output_tokens=out.output_tokens,
                            latency_ms=out.latency_ms,
                        )
                    raise AppError(
                        "AI_PROVIDER_ERROR", messages.AI_PROVIDER_ERROR, ErrorKind.UNAVAILABLE
                    ) from verr

                if not validated.get("analyzable", True):
                    raise AppError(
                        "ASSET_NOT_ANALYZABLE",
                        messages.ASSET_NOT_ANALYZABLE,
                        ErrorKind.UNPROCESSABLE,
                    )

                if interaction_id:
                    self._interactions.record_step(
                        interaction_id=interaction_id,
                        step_order=step_order,
                        step_type="MARKETING_ASSET_ANALYSIS",
                        status="SUCCESS",
                        model_id=out.model_id,
                        input_tokens=out.input_tokens,
                        output_tokens=out.output_tokens,
                        latency_ms=out.latency_ms,
                    )

                row = MarketingAssetAnalysis(
                    id=self._id_gen.generate(),
                    query_id=query.id,
                    asset_id=asset.id,
                    project_id=project_id,
                    asset_sha256=asset.sha256,
                    prompt_version=ASSET_ANALYSIS_PROMPT_VERSION,
                    result=validated,
                    reused=False,
                    injection_flagged=injection_flagged,
                    model_id=out.model_id,
                    input_tokens=out.input_tokens,
                    output_tokens=out.output_tokens,
                    latency_ms=out.latency_ms,
                    interaction_id=interaction_id,
                    created_at=now,
                )
                with self._uow:
                    self._repo.save_asset_analysis(row)
                    self._uow.commit()
                results.append(row)

            if query.status in (MarketingQueryStatus.DRAFT, MarketingQueryStatus.CONTEXT_CONFIRMED):
                query.status = MarketingQueryStatus.ANALYZED
                query.updated_at = now
                with self._uow:
                    self._repo.update_query(query)
                    self._uow.commit()

            if interaction_id:
                self._interactions.complete_success(
                    interaction_id=interaction_id,
                    response_text=f"analyzed_assets:{len(results)}",
                    model_id=last_model,
                    input_tokens=total_in,
                    output_tokens=total_out,
                    total_latency_ms=total_latency,
                )
        except AppError as exc:
            if interaction_id:
                self._interactions.complete_error(
                    interaction_id=interaction_id,
                    error_code=exc.code,
                    total_latency_ms=total_latency,
                )
            raise
        except Exception as exc:
            if interaction_id:
                self._interactions.complete_error(
                    interaction_id=interaction_id,
                    error_code="AI_PROVIDER_ERROR",
                    total_latency_ms=total_latency,
                )
            raise AppError(
                "AI_PROVIDER_ERROR", messages.AI_PROVIDER_ERROR, ErrorKind.UNAVAILABLE
            ) from exc

        return AnalyzeAssetsResponse(
            query_id=query.id,
            status=query.status.value,
            analyses=[
                AssetAnalysisDTO(
                    id=r.id,
                    asset_id=r.asset_id,
                    reused=r.reused,
                    injection_flagged=r.injection_flagged,
                    result=r.result,
                    model_id=r.model_id,
                    input_tokens=r.input_tokens,
                    output_tokens=r.output_tokens,
                    latency_ms=r.latency_ms,
                    created_at=r.created_at,
                )
                for r in results
            ],
            message=messages.ASSETS_ANALYZED,
        )
