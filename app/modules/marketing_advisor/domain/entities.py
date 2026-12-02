"""Domain entities and value objects for EP-18 Marketing Advisor (MKT)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

ASSET_ANALYSIS_PROMPT_VERSION = "mkt-asset-v1"
SUGGESTION_PROMPT_VERSION = "mkt-suggestion-v1"
COMPLIANCE_RULES_VERSION = "mkt-compliance-v1"


class MarketingMode(StrEnum):
    IMAGE_ONLY = "IMAGE_ONLY"
    PROJECT_CONTEXT = "PROJECT_CONTEXT"


class MarketingLanguage(StrEnum):
    ES = "es"
    EN = "en"


class MarketingQueryStatus(StrEnum):
    DRAFT = "DRAFT"
    CONTEXT_CONFIRMED = "CONTEXT_CONFIRMED"
    ANALYZED = "ANALYZED"
    SUGGESTED = "SUGGESTED"
    FAILED = "FAILED"


class AssetKind(StrEnum):
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"


class ComplianceSeverity(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass
class MarketingAsset:
    id: str
    query_id: str
    project_id: str
    seq: int
    asset_kind: AssetKind
    filename: str
    storage_key: str
    thumb_key: str | None
    mime_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    duration_seconds: float | None
    frame_count: int
    created_at: datetime
    expires_at: datetime | None


@dataclass
class MarketingContextSnapshot:
    id: str
    query_id: str
    project_id: str
    story_ids: list[str]
    rendered_text: str
    char_count: int
    pii_redacted: bool
    confirmed_by: str
    confirmed_at: datetime


@dataclass
class MarketingAssetAnalysis:
    id: str
    query_id: str
    asset_id: str
    project_id: str
    asset_sha256: str
    prompt_version: str
    result: dict[str, Any]
    reused: bool
    injection_flagged: bool
    model_id: str | None
    input_tokens: int
    output_tokens: int
    latency_ms: int
    interaction_id: str | None
    created_at: datetime


@dataclass
class ComplianceAcknowledgement:
    id: str
    query_id: str
    suggestion_id: str
    user_id: str
    rules_version: str
    had_high_severity: bool
    acknowledged_at: datetime


@dataclass
class MarketingSuggestion:
    id: str
    query_id: str
    project_id: str
    language: MarketingLanguage
    prompt_version: str
    content: dict[str, Any]
    references: list[dict[str, Any]]
    references_requested: bool
    references_status: str
    compliance_findings: list[dict[str, Any]]
    compliance_rules_version: str
    high_severity_count: int
    model_id: str | None
    input_tokens: int
    output_tokens: int
    latency_ms: int
    interaction_id: str | None
    created_at: datetime


@dataclass
class MarketingQuery:
    id: str
    project_id: str
    created_by: str
    mode: MarketingMode
    language: MarketingLanguage
    brief: str
    brief_pii_redacted: bool
    confirmed_sensitive_check: bool
    status: MarketingQueryStatus
    error_code: str | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    assets: list[MarketingAsset] = field(default_factory=list)
    context_snapshot: MarketingContextSnapshot | None = None
    asset_analyses: list[MarketingAssetAnalysis] = field(default_factory=list)
    suggestion: MarketingSuggestion | None = None
    acknowledgements: list[ComplianceAcknowledgement] = field(default_factory=list)


def can_delete_query(actor_id: str, actor_role: str, query_author_id: str) -> bool:
    """HU_DN_11_146: Only the query author or an Admin may delete a marketing query."""
    return actor_role == "admin" or actor_id == query_author_id
