"""Domain entities and state rules for Design Uploads and Visual Analyses (HU_DN_10_134..135)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class DesignUploadStatus(StrEnum):
    UPLOADED = "UPLOADED"
    ANALYZING = "ANALYZING"
    ANALYZED = "ANALYZED"
    FAILED = "FAILED"


class DesignAnalysisStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"


class DesignValidationStatus(StrEnum):
    PENDING_VALIDATION = "PENDING_VALIDATION"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"


class DesignProgressStage(StrEnum):
    PREPROCESSING = "PREPROCESSING"
    UPLOADING = "UPLOADING"
    ANALYZING = "ANALYZING"


ANALYSIS_PROMPT_VERSION = "dis-analysis-v1"
ANALYSIS_SCHEMA_VERSION = "dis-analysis-v1"
DRAFT_PROMPT_VERSION = "dis-draft-v1"
DRAFT_SCHEMA_VERSION = "dis-draft-v1"


@dataclass
class DesignImage:
    id: str
    upload_id: str
    seq: int
    storage_key: str
    thumb_key: str | None
    mime_type: str
    size_bytes: int
    sha256: str
    width: int
    height: int


@dataclass
class DesignUpload:
    id: str
    project_id: str
    uploaded_by: str
    title: str | None
    status: DesignUploadStatus
    confirmed_sensitive_check: bool
    created_at: datetime
    expires_at: datetime
    images: list[DesignImage] = field(default_factory=list)


@dataclass
class DesignAnalysis:
    id: str
    upload_id: str
    project_id: str
    requested_by: str
    status: DesignAnalysisStatus
    progress_stage: DesignProgressStage | None
    reuse_key: str
    prompt_version: str
    schema_version: str
    result: dict[str, Any] | None
    validation_status: DesignValidationStatus
    validated_by: str | None
    validated_at: datetime | None
    error_code: str | None
    interaction_id: str | None
    created_at: datetime
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    model_id: str | None = None
    injection_flagged: bool = False


def compute_reuse_key(ordered_image_hashes: list[str], prompt_version: str) -> str:
    """DIS-10: SHA-256(sha256 of images in sequence order || prompt_version)."""
    material = "|".join(ordered_image_hashes) + "||" + prompt_version
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def is_admin_or_manager(role: str) -> bool:
    return role.strip().lower() in {"admin", "administrator", "administrador", "manager", "gerente"}


def can_validate_analysis(role: str) -> bool:
    """RN-IAG-03: Only Administrator or Manager can validate a visual analysis."""
    return is_admin_or_manager(role)


def analysis_is_ready_for_drafts(analysis: DesignAnalysis) -> bool:
    """DIS-03 + DIS-11: Analysis must be DONE, VALIDATED, and not flagged for visual injection."""
    return (
        analysis.status == DesignAnalysisStatus.DONE
        and analysis.validation_status == DesignValidationStatus.VALIDATED
        and analysis.result is not None
        and not analysis.injection_flagged
    )
