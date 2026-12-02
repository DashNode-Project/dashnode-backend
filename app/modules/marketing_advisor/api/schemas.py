"""Pydantic request and response DTOs for EP-18 Marketing Advisor (HU_DN_11_140..147)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class MarketingAssetDTO(BaseModel):
    id: str
    seq: int
    asset_kind: Literal["IMAGE", "VIDEO"]
    filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None
    frame_count: int
    signed_url: str
    thumb_url: str | None = None


class CompletedFeatureDTO(BaseModel):
    story_id: str
    title: str
    user_role: str
    reason: str
    sprint_id: str | None = None
    sprint_name: str | None = None
    completed_at: datetime | None = None


class CompletedFeatureListResponse(BaseModel):
    items: list[CompletedFeatureDTO]


class ContextPreviewRequest(BaseModel):
    story_ids: list[str] = Field(default_factory=list)


class ContextPreviewResponse(BaseModel):
    story_ids: list[str]
    rendered_text: str
    char_count: int
    max_chars: int
    exceeds_limit: bool
    pii_redacted: bool


class ContextSnapshotDTO(BaseModel):
    id: str
    story_ids: list[str]
    rendered_text: str
    char_count: int
    pii_redacted: bool
    confirmed_by: str
    confirmed_at: datetime


class ConfirmContextResponse(BaseModel):
    snapshot: ContextSnapshotDTO
    status: str
    message: str


class AssetAnalysisDTO(BaseModel):
    id: str
    asset_id: str
    reused: bool
    injection_flagged: bool
    result: dict[str, Any]
    model_id: str | None = None
    input_tokens: int
    output_tokens: int
    latency_ms: int
    created_at: datetime


class AnalyzeAssetsResponse(BaseModel):
    query_id: str
    status: str
    analyses: list[AssetAnalysisDTO]
    message: str


class MarketReferenceDTO(BaseModel):
    title: str
    source: str
    published_at: str | None = None
    summary: str
    url: str
    section: str


class ComplianceFindingDTO(BaseModel):
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    section: str
    excerpt: str
    rule_code: str
    rule_label: str


class ComplianceAckDTO(BaseModel):
    id: str
    user_id: str
    user_name: str
    rules_version: str
    had_high_severity: bool
    acknowledged_at: datetime


class MarketingSuggestionDTO(BaseModel):
    id: str
    language: Literal["es", "en"]
    prompt_version: str
    content: dict[str, Any]
    references: list[MarketReferenceDTO]
    references_requested: bool
    references_status: str
    compliance_findings: list[ComplianceFindingDTO]
    compliance_rules_version: str
    high_severity_count: int
    model_id: str | None = None
    input_tokens: int
    output_tokens: int
    latency_ms: int
    interaction_id: str | None = None
    created_at: datetime


class GenerateSuggestionRequest(BaseModel):
    include_references: bool = False
    product_type: str = Field(default="", max_length=100)
    sector: str = Field(default="", max_length=100)


class GenerateSuggestionResponse(BaseModel):
    query_id: str
    status: str
    suggestion: MarketingSuggestionDTO
    references_notice: str | None = None
    message: str


class AcknowledgeComplianceRequest(BaseModel):
    confirmed: bool = False


class AcknowledgeComplianceResponse(BaseModel):
    acknowledgement: ComplianceAckDTO
    message: str


class CreateMarketingQueryResponse(BaseModel):
    query_id: str
    status: str
    mode: Literal["IMAGE_ONLY", "PROJECT_CONTEXT"]
    language: Literal["es", "en"]
    brief: str
    brief_pii_redacted: bool
    pii_notice: str | None = None
    assets: list[MarketingAssetDTO]
    created_at: datetime
    message: str


class MarketingQueryDetailResponse(BaseModel):
    id: str
    project_id: str
    created_by: str
    author_name: str
    mode: Literal["IMAGE_ONLY", "PROJECT_CONTEXT"]
    language: Literal["es", "en"]
    brief: str
    brief_pii_redacted: bool
    status: str
    error_code: str | None = None
    assets: list[MarketingAssetDTO]
    context_snapshot: ContextSnapshotDTO | None = None
    asset_analyses: list[AssetAnalysisDTO]
    suggestion: MarketingSuggestionDTO | None = None
    acknowledgements: list[ComplianceAckDTO]
    acknowledged_by_current_user: bool
    can_delete: bool
    created_at: datetime
    updated_at: datetime
    expires_at: datetime


class MarketingHistoryItemDTO(BaseModel):
    id: str
    created_by: str
    author_name: str
    mode: Literal["IMAGE_ONLY", "PROJECT_CONTEXT"]
    language: Literal["es", "en"]
    status: str
    brief_summary: str
    findings_count: int
    high_severity_count: int
    asset_count: int
    can_delete: bool
    created_at: datetime


class MarketingHistoryListResponse(BaseModel):
    items: list[MarketingHistoryItemDTO]
    page: int
    page_size: int
    total: int
    total_pages: int
    message: str | None = None


class DeleteMarketingQueryResponse(BaseModel):
    query_id: str
    message: str
