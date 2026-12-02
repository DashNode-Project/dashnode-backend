"""Ports for private media storage, HMAC signed URLs, and persistence repository."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.modules.marketing_advisor.domain.entities import (
    ComplianceAcknowledgement,
    MarketingAsset,
    MarketingAssetAnalysis,
    MarketingContextSnapshot,
    MarketingQuery,
    MarketingSuggestion,
)


class MarketingStoragePort(Protocol):
    def save_bytes(self, storage_key: str, data: bytes) -> None: ...
    def read_bytes(self, storage_key: str) -> bytes: ...
    def delete_key(self, storage_key: str) -> None: ...


class MarketingSignedUrlPort(Protocol):
    def build_signed_url(
        self,
        *,
        project_id: str,
        asset_id: str,
        variant: str,
        ttl_seconds: int,
    ) -> str: ...

    def verify_signature(
        self,
        *,
        project_id: str,
        asset_id: str,
        variant: str,
        expires: int,
        signature: str,
    ) -> bool: ...


class MarketingRepositoryPort(Protocol):
    def save_query(self, query: MarketingQuery) -> None: ...
    def update_query(self, query: MarketingQuery) -> None: ...
    def get_query(self, query_id: str) -> MarketingQuery | None: ...
    def get_asset(self, asset_id: str) -> MarketingAsset | None: ...

    def list_queries(
        self,
        project_id: str,
        *,
        author_id: str | None = None,
        language: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[MarketingQuery], int]: ...

    def delete_query(self, query_id: str) -> None: ...

    def save_context_snapshot(self, snapshot: MarketingContextSnapshot) -> None: ...
    def get_context_snapshot(self, query_id: str) -> MarketingContextSnapshot | None: ...

    def find_reusable_asset_analysis(
        self, project_id: str, asset_sha256: str, prompt_version: str
    ) -> MarketingAssetAnalysis | None: ...

    def save_asset_analysis(self, analysis: MarketingAssetAnalysis) -> None: ...
    def save_suggestion(self, suggestion: MarketingSuggestion) -> None: ...
    def save_acknowledgement(self, ack: ComplianceAcknowledgement) -> None: ...
    def has_user_acknowledged(self, suggestion_id: str, user_id: str) -> bool: ...

    def find_expired_video_assets(self, now: datetime) -> list[MarketingAsset]: ...
    def delete_asset_record(self, asset_id: str) -> None: ...
    def find_expired_queries(self, now: datetime) -> list[MarketingQuery]: ...
