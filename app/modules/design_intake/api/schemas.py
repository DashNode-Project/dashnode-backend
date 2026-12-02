"""Pydantic request and response DTOs for EP-17 Design Intake API (Part V contract)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class DesignImageDTO(BaseModel):
    id: str
    seq: int
    width: int
    height: int
    mime_type: str
    size_bytes: int
    sha256: str
    signed_url: str
    thumb_url: str | None = None


class UploadDesignResponse(BaseModel):
    upload_id: str
    title: str | None = None
    status: str
    images: list[DesignImageDTO]
    created_at: datetime
    expires_at: datetime
    message: str


class DesignUploadListItemDTO(BaseModel):
    upload_id: str
    title: str | None = None
    status: str
    image_count: int
    images: list[DesignImageDTO]
    latest_analysis_id: str | None = None
    latest_analysis_status: str | None = None
    latest_validation_status: str | None = None
    created_at: datetime
    expires_at: datetime


class DesignUploadListResponse(BaseModel):
    items: list[DesignUploadListItemDTO]


class StartAnalysisRequest(BaseModel):
    force_new: bool = False


class StartAnalysisResponse(BaseModel):
    analysis_id: str
    upload_id: str
    status: str
    reused: bool
    message: str


class DesignAnalysisDetailResponse(BaseModel):
    analysis_id: str
    upload_id: str
    project_id: str
    requested_by: str
    status: str
    progress_stage: str | None = None
    validation_status: str
    validated_by: str | None = None
    validated_at: datetime | None = None
    reuse_key: str
    prompt_version: str
    schema_version: str
    result: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    interaction_id: str | None = None
    injection_flagged: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    model_id: str | None = None
    created_at: datetime
    images: list[DesignImageDTO] = Field(default_factory=list)


class ValidateAnalysisRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=500)


class ValidateAnalysisResponse(BaseModel):
    analysis_id: str
    validation_status: str
    validated_by: str | None = None
    validated_at: datetime | None = None
    message: str


class GenerateDraftsResponse(BaseModel):
    generation_id: str
    analysis_id: str
    status: str
    draft_count: int
    message: str


class DraftHistoryItemDTO(BaseModel):
    id: str
    actor_id: str
    action: str
    field: str | None = None
    old_value: Any = None
    new_value: Any = None
    at: datetime


class DuplicateCandidateDTO(BaseModel):
    story_id: str
    title: str
    similarity: float


class PlacementEpicDTO(BaseModel):
    id: str | None = None
    name: str
    is_new: bool = False


class PlacementSprintDTO(BaseModel):
    id: str
    name: str
    status: str


class PlacementSuggestionResponse(BaseModel):
    draft_id: str
    epic: PlacementEpicDTO
    sprint: PlacementSprintDTO | None = None
    duplicates: list[DuplicateCandidateDTO] = Field(default_factory=list)
    reason: str
    blocked_by_duplicate: bool = False
    message: str


class StoryDraftDTO(BaseModel):
    id: str
    analysis_id: str
    project_id: str
    created_by: str
    position: int
    status: str
    version: int
    content: dict[str, Any]
    original_content: dict[str, Any]
    edited_fields: list[str] = Field(default_factory=list)
    trace_status: str
    suggested_epic_id: str | None = None
    suggested_epic_name: str | None = None
    suggested_sprint_id: str | None = None
    placement_reason: str | None = None
    duplicate_candidates: list[DuplicateCandidateDTO] = Field(default_factory=list)
    duplicate_override: bool = False
    blocked_by_duplicate: bool = False
    imported_story_id: str | None = None
    imported_story_code: str | None = None
    created_at: datetime
    updated_at: datetime


class StoryDraftListResponse(BaseModel):
    analysis_id: str
    items: list[StoryDraftDTO]
    trace_coverage_percent: float
    confirmed_count: int
    total_count: int


class EditDraftRequest(BaseModel):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    role: str | None = Field(default=None, min_length=1, max_length=160)
    feature: str | None = Field(default=None, min_length=1, max_length=300)
    reason: str | None = Field(default=None, min_length=1, max_length=400)
    criteria: list[dict[str, Any]] | None = None
    tech_spec: dict[str, Any] | None = None
    dor: list[str] | None = None
    dod: list[str] | None = None
    tasks: list[dict[str, Any]] | None = None
    estimate: dict[str, Any] | None = None
    moscow: str | None = None
    assumptions: list[str] | None = None
    open_questions: list[str] | None = None
    suggested_epic_id: str | None = None
    suggested_epic_name: str | None = Field(default=None, max_length=100)
    suggested_sprint_id: str | None = None
    clear_sprint: bool = False
    duplicate_override: bool | None = None


class ConfirmDraftRequest(BaseModel):
    duplicate_override: bool = False


class DraftStatusActionResponse(BaseModel):
    draft_id: str
    status: str
    version: int
    message: str


class DraftHistoryListResponse(BaseModel):
    draft_id: str
    items: list[DraftHistoryItemDTO]


class ImportDraftsRequest(BaseModel):
    draft_ids: list[str] = Field(default_factory=list)


class ImportedDraftItemDTO(BaseModel):
    draft_id: str
    story_id: str
    code: str
    epic_id: str
    tasks_created: int
    already_imported: bool = False


class FailedDraftImportItemDTO(BaseModel):
    draft_id: str
    code: str
    message: str


class ImportDraftsResponse(BaseModel):
    imported: list[ImportedDraftItemDTO]
    failed: list[FailedDraftImportItemDTO]
    message: str
