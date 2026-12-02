"""External provider & cross-module gateway ports for EP-18 Marketing Advisor."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class AssetVisionOutput:
    raw_result: dict[str, Any]
    model_id: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


@dataclass(frozen=True)
class SuggestionGenerationOutput:
    raw_result: dict[str, Any]
    model_id: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


@dataclass(frozen=True)
class RawMarketReference:
    title: str
    source: str
    published_at: str | None
    summary: str
    url: str
    section: str


@dataclass(frozen=True)
class CompletedFeatureSummary:
    story_id: str
    title: str
    user_role: str
    feature: str
    reason: str
    acceptance_criteria: str
    sprint_id: str | None
    sprint_name: str | None
    completed_at: datetime | None


class MarketingAssetAnalyzerPort(Protocol):
    def analyze_asset(
        self,
        *,
        asset_bytes: bytes,
        mime_type: str,
        is_video: bool,
        duration_seconds: float | None,
        frame_count: int,
        prompt_version: str,
    ) -> AssetVisionOutput: ...


class MarketingSuggestionProviderPort(Protocol):
    def generate_suggestion(
        self,
        *,
        brief: str,
        language: str,
        asset_analyses: list[dict[str, Any]],
        context_text: str | None,
        references: list[dict[str, Any]],
        channel_limits: dict[str, int],
        prompt_version: str,
    ) -> SuggestionGenerationOutput: ...


class MarketReferenceSearchPort(Protocol):
    def search_references(
        self,
        *,
        safe_query: str,
        language: str,
    ) -> list[RawMarketReference]: ...


class MarketingProjectAccessPort(Protocol):
    def project_exists(self, project_id: str) -> bool: ...
    def get_project_name(self, project_id: str) -> str: ...
    def is_active_member(self, project_id: str, user_id: str) -> bool: ...
    def get_user_names(self, user_ids: set[str]) -> dict[str, str]: ...


class MarketingBacklogContextPort(Protocol):
    def list_completed_features(self, project_id: str) -> list[CompletedFeatureSummary]: ...


class MarketingQuotaPort(Protocol):
    def check_and_consume_analysis_quota(self, *, user_id: str) -> None: ...
    def check_and_consume_suggestion_quota(self, *, user_id: str) -> None: ...
    def get_config_int(self, key: str, default: int) -> int: ...


class MarketingInteractionPort(Protocol):
    def start_pending(
        self,
        *,
        user_id: str,
        project_id: str,
        source: str,
        request_text: str,
    ) -> str: ...

    def record_step(
        self,
        *,
        interaction_id: str,
        step_order: int,
        step_type: str,
        status: str,
        model_id: str | None,
        input_tokens: int,
        output_tokens: int,
        latency_ms: int,
    ) -> None: ...

    def complete_success(
        self,
        *,
        interaction_id: str,
        response_text: str,
        model_id: str | None,
        input_tokens: int,
        output_tokens: int,
        total_latency_ms: int,
    ) -> None: ...

    def complete_error(
        self,
        *,
        interaction_id: str,
        error_code: str,
        total_latency_ms: int,
    ) -> None: ...


class MarketingAuditPort(Protocol):
    def record_query_deleted(self, *, project_id: str, query_id: str, actor_id: str) -> None: ...
