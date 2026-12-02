"""Domain entities and state transitions for Story Drafts, Placement, and Imports."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from app.modules.design_intake.domain.design_analysis import is_admin_or_manager


class StoryDraftStatus(StrEnum):
    DRAFT = "DRAFT"
    EDITED = "EDITED"
    CONFIRMED = "CONFIRMED"
    DISCARDED = "DISCARDED"
    IMPORTED = "IMPORTED"


class TraceStatus(StrEnum):
    OK = "OK"
    INFERRED_ONLY = "INFERRED_ONLY"
    NO_TRAZABLE = "NO_TRAZABLE"


class DraftHistoryAction(StrEnum):
    EDITED = "EDITED"
    CONFIRMED = "CONFIRMED"
    DISCARDED = "DISCARDED"
    IMPORTED = "IMPORTED"
    CLONED = "CLONED"


@dataclass
class DuplicateCandidate:
    story_id: str
    title: str
    similarity: float


@dataclass
class StoryDraft:
    id: str
    analysis_id: str
    project_id: str
    created_by: str
    position: int
    status: StoryDraftStatus
    version: int
    content: dict[str, Any]
    original_content: dict[str, Any]
    trace_status: TraceStatus
    suggested_epic_id: str | None
    suggested_epic_name: str | None
    suggested_sprint_id: str | None
    placement_reason: str | None
    duplicate_candidates: list[dict[str, Any]]
    duplicate_override: bool
    created_at: datetime
    updated_at: datetime


@dataclass
class StoryDraftHistoryEntry:
    id: str
    draft_id: str
    actor_id: str
    action: DraftHistoryAction
    field: str | None
    old_value: Any
    new_value: Any
    at: datetime


@dataclass
class DraftImportRecord:
    draft_id: str
    story_id: str
    story_code: str
    actor_id: str
    idempotency_key: str
    created_at: datetime


@dataclass
class PlacementEpicOption:
    id: str | None
    name: str
    is_new: bool = False


@dataclass
class PlacementSprintOption:
    id: str
    name: str
    status: str


@dataclass
class PlacementSuggestion:
    epic: PlacementEpicOption
    sprint: PlacementSprintOption | None
    duplicates: list[DuplicateCandidate] = field(default_factory=list)
    reason: str = ""
    blocked_by_duplicate: bool = False
    message: str = ""


def can_modify_draft(actor_id: str, actor_role: str, draft: StoryDraft) -> bool:
    """Author or Admin/Manager can edit, confirm, or discard a draft."""
    if is_admin_or_manager(actor_role):
        return True
    return actor_id == draft.created_by


def can_import_drafts(actor_role: str) -> bool:
    """PA-DIS-04: Only Admin or Manager can import confirmed drafts into the backlog."""
    return is_admin_or_manager(actor_role)


def max_duplicate_similarity(duplicate_candidates: list[dict[str, Any]]) -> float:
    highest = 0.0
    for item in duplicate_candidates:
        try:
            sim = float(item.get("similarity", 0.0))
        except (TypeError, ValueError):
            sim = 0.0
        if sim > highest:
            highest = sim
    return highest


def compute_edited_fields(
    original_content: dict[str, Any], current_content: dict[str, Any]
) -> list[str]:
    """Identify top-level draft fields that differ from original_content."""
    tracked = (
        "title",
        "role",
        "feature",
        "reason",
        "criteria",
        "tech_spec",
        "dor",
        "dod",
        "tasks",
        "estimate",
        "moscow",
        "assumptions",
        "open_questions",
    )
    edited: list[str] = []
    for key in tracked:
        if original_content.get(key) != current_content.get(key):
            edited.append(key)
    return edited
