"""HU_DN_11_143 & HU_DN_11_144: Generate bilingual suggestion + optional safe market references."""

from __future__ import annotations

import logging

from pydantic import ValidationError

from app.modules.marketing_advisor.api.schemas import (
    ComplianceFindingDTO,
    GenerateSuggestionRequest,
    GenerateSuggestionResponse,
    MarketingSuggestionDTO,
    MarketReferenceDTO,
)
from app.modules.marketing_advisor.application.create_query import require_marketing_project_member
from app.modules.marketing_advisor.domain import messages
from app.modules.marketing_advisor.domain.entities import (
    SUGGESTION_PROMPT_VERSION,
    ComplianceSeverity,
    MarketingMode,
    MarketingQueryStatus,
    MarketingSuggestion,
)
from app.modules.marketing_advisor.domain.rules import (
    build_safe_reference_query,
    run_bilingual_compliance_validator,
    validate_reference_url_safe,
)
from app.modules.marketing_advisor.domain.schemas import sanitize_and_validate_suggestion
from app.modules.marketing_advisor.ports.providers import (
    MarketingInteractionPort,
    MarketingProjectAccessPort,
    MarketingQuotaPort,
    MarketingSuggestionProviderPort,
    MarketReferenceSearchPort,
)
from app.modules.marketing_advisor.ports.storage import MarketingRepositoryPort
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind

logger = logging.getLogger(__name__)


class GenerateMarketingSuggestionUseCase:
    """HU_DN_11_143 & HU_DN_11_144: Bilingual suggestion + safe references + compliance audit."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
        suggestion_provider: MarketingSuggestionProviderPort,
        reference_search: MarketReferenceSearchPort,
        quota: MarketingQuotaPort,
        interactions: MarketingInteractionPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._suggestion_provider = suggestion_provider
        self._reference_search = reference_search
        self._quota = quota
        self._interactions = interactions
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self,
        *,
        project_id: str,
        query_id: str,
        cmd: GenerateSuggestionRequest,
        actor: CurrentUser,
    ) -> GenerateSuggestionResponse:
        require_marketing_project_member(self._projects, project_id, actor)
        query = self._repo.get_query(query_id)
        if query is None or query.project_id != project_id:
            raise AppError("QUERY_NOT_FOUND", messages.QUERY_NOT_FOUND, ErrorKind.NOT_FOUND)

        if query.mode == MarketingMode.PROJECT_CONTEXT and query.context_snapshot is None:
            raise AppError(
                "CONTEXT_CONFIRMATION_REQUIRED",
                messages.CONTEXT_CONFIRMATION_REQUIRED,
                ErrorKind.CONFLICT,
            )

        self._quota.check_and_consume_suggestion_quota(user_id=actor.id)

        # Fail-closed interaction registry (MKT-12 / DA-13-10)
        try:
            interaction_id = self._interactions.start_pending(
                user_id=actor.id,
                project_id=project_id,
                source="MARKETING_QUERY",
                request_text=(
                    f"marketing_suggestion:{query_id} lang:{query.language.value} "
                    f"mode:{query.mode.value} refs:{cmd.include_references}"
                ),
            )
        except Exception as exc:
            logger.exception("Fail-closed marketing suggestion interaction failed: %s", exc)
            raise AppError(
                "INTERACTION_REGISTRY_FAILED",
                messages.INTERACTION_REGISTRY_FAILED,
                ErrorKind.UNAVAILABLE,
            ) from exc

        # Optional HU_DN_11_144 market references (NEVER passes full brief or PII; anti-SSRF)
        verified_references: list[dict[str, object]] = []
        references_status = "DISABLED"
        references_notice: str | None = None
        if cmd.include_references:
            safe_q = build_safe_reference_query(cmd.product_type, cmd.sector)
            try:
                raw_refs = self._reference_search.search_references(
                    safe_query=safe_q, language=query.language.value
                )
                for ref in raw_refs:
                    if not ref.source.strip() or not ref.url.strip():
                        continue
                    if not validate_reference_url_safe(ref.url):
                        logger.warning("Rejected unsafe reference URL: %s", ref.url)
                        continue
                    verified_references.append(
                        {
                            "title": ref.title.strip()[:180],
                            "source": ref.source.strip()[:120],
                            "published_at": ref.published_at.strip()[:40]
                            if ref.published_at
                            else None,
                            "summary": ref.summary.strip()[:320],
                            "url": ref.url.strip()[:500],
                            "section": ref.section.strip()[:80] or "canales",
                        }
                    )
                if verified_references:
                    references_status = "FOUND"
                    references_notice = messages.REFERENCES_ADDED
                else:
                    references_status = "NONE_FOUND"
                    references_notice = messages.NO_VERIFIABLE_REFERENCES
            except Exception as exc:
                logger.warning("Market reference search unavailable: %s", exc)
                references_status = "UNAVAILABLE"
                references_notice = messages.REFERENCES_UNAVAILABLE

        headline_max = self._quota.get_config_int("marketing_channel_headline_max", 90)
        body_max = self._quota.get_config_int("marketing_channel_body_max", 500)
        cta_max = self._quota.get_config_int("marketing_channel_cta_max", 40)
        channel_limits = {
            "headline_max": headline_max,
            "body_max": body_max,
            "cta_max": cta_max,
        }

        asset_payloads = [a.result for a in query.asset_analyses]
        context_text = (
            query.context_snapshot.rendered_text
            if query.mode == MarketingMode.PROJECT_CONTEXT and query.context_snapshot
            else None
        )

        total_latency = 0
        try:
            gen = self._suggestion_provider.generate_suggestion(
                brief=query.brief,
                language=query.language.value,
                asset_analyses=asset_payloads,
                context_text=context_text,
                references=verified_references,
                channel_limits=channel_limits,
                prompt_version=SUGGESTION_PROMPT_VERSION,
            )
            total_latency = gen.latency_ms

            try:
                validated_content = sanitize_and_validate_suggestion(
                    gen.raw_result,
                    language=query.language.value,
                    headline_max=headline_max,
                    body_max=body_max,
                    cta_max=cta_max,
                )
            except ValidationError as verr:
                self._interactions.record_step(
                    interaction_id=interaction_id,
                    step_order=1,
                    step_type="MARKETING_SUGGESTION",
                    status="ERROR",
                    model_id=gen.model_id,
                    input_tokens=gen.input_tokens,
                    output_tokens=gen.output_tokens,
                    latency_ms=gen.latency_ms,
                )
                raise AppError(
                    "AI_PROVIDER_ERROR", messages.AI_PROVIDER_ERROR, ErrorKind.UNAVAILABLE
                ) from verr

            if validated_content.get("insufficient_context"):
                self._interactions.complete_error(
                    interaction_id=interaction_id,
                    error_code="INSUFFICIENT_CONTEXT",
                    total_latency_ms=total_latency,
                )
                raise AppError(
                    "INSUFFICIENT_CONTEXT",
                    messages.INSUFFICIENT_INFO_FOR_SUGGESTION,
                    ErrorKind.UNPROCESSABLE,
                )

            # HU_DN_11_145: Mandatory compliance validator runs before returning suggestion
            findings, rules_version = run_bilingual_compliance_validator(
                validated_content, verified_references
            )
            high_count = sum(
                1 for f in findings if f.get("severity") == ComplianceSeverity.HIGH.value
            )

            now = self._clock.now()
            suggestion = MarketingSuggestion(
                id=self._id_gen.generate(),
                query_id=query.id,
                project_id=project_id,
                language=query.language,
                prompt_version=SUGGESTION_PROMPT_VERSION,
                content=validated_content,
                references=verified_references,
                references_requested=cmd.include_references,
                references_status=references_status,
                compliance_findings=findings,
                compliance_rules_version=rules_version,
                high_severity_count=high_count,
                model_id=gen.model_id,
                input_tokens=gen.input_tokens,
                output_tokens=gen.output_tokens,
                latency_ms=gen.latency_ms,
                interaction_id=interaction_id,
                created_at=now,
            )
            query.status = MarketingQueryStatus.SUGGESTED
            query.error_code = None
            query.updated_at = now

            with self._uow:
                self._repo.save_suggestion(suggestion)
                self._repo.update_query(query)
                self._uow.commit()

            self._interactions.record_step(
                interaction_id=interaction_id,
                step_order=1,
                step_type="MARKETING_SUGGESTION",
                status="SUCCESS",
                model_id=gen.model_id,
                input_tokens=gen.input_tokens,
                output_tokens=gen.output_tokens,
                latency_ms=gen.latency_ms,
            )
            self._interactions.complete_success(
                interaction_id=interaction_id,
                response_text=str(validated_content.get("summary") or "")[:500],
                model_id=gen.model_id,
                input_tokens=gen.input_tokens,
                output_tokens=gen.output_tokens,
                total_latency_ms=gen.latency_ms,
            )
        except AppError as exc:
            if exc.code != "INSUFFICIENT_CONTEXT":
                self._interactions.complete_error(
                    interaction_id=interaction_id,
                    error_code=exc.code,
                    total_latency_ms=total_latency,
                )
            raise
        except Exception as exc:
            self._interactions.complete_error(
                interaction_id=interaction_id,
                error_code="AI_PROVIDER_ERROR",
                total_latency_ms=total_latency,
            )
            raise AppError(
                "AI_PROVIDER_ERROR", messages.AI_PROVIDER_ERROR, ErrorKind.UNAVAILABLE
            ) from exc

        return GenerateSuggestionResponse(
            query_id=query.id,
            status=query.status.value,
            suggestion=MarketingSuggestionDTO(
                id=suggestion.id,
                language=suggestion.language.value,
                prompt_version=suggestion.prompt_version,
                content=suggestion.content,
                references=[MarketReferenceDTO(**r) for r in suggestion.references],
                references_requested=suggestion.references_requested,
                references_status=suggestion.references_status,
                compliance_findings=[
                    ComplianceFindingDTO(**f) for f in suggestion.compliance_findings
                ],
                compliance_rules_version=suggestion.compliance_rules_version,
                high_severity_count=suggestion.high_severity_count,
                model_id=suggestion.model_id,
                input_tokens=suggestion.input_tokens,
                output_tokens=suggestion.output_tokens,
                latency_ms=suggestion.latency_ms,
                interaction_id=suggestion.interaction_id,
                created_at=suggestion.created_at,
            ),
            references_notice=references_notice,
            message=messages.SUGGESTION_GENERATED,
        )
