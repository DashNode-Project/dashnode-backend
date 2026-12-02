"""Ports connecting Design Intake to Projects, Quotas, AI Interactions, and Backlog."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from app.shared.application.identity import CurrentUser


@dataclass(frozen=True)
class BacklogEpicSummary:
    id: str
    project_id: str
    name: str
    sort_order: int


@dataclass(frozen=True)
class BacklogSprintSummary:
    id: str
    project_id: str
    name: str
    status: str  # PLANNING, ACTIVE, CLOSED


@dataclass(frozen=True)
class BacklogStorySummary:
    id: str
    epic_id: str
    project_id: str
    title: str


@dataclass(frozen=True)
class SimilarStoryMatch:
    story_id: str
    title: str
    similarity: float


@dataclass(frozen=True)
class ImportedStoryResult:
    story_id: str
    story_code: str
    epic_id: str
    tasks_created: int


class ProjectAccessPort(Protocol):
    def project_exists(self, project_id: str) -> bool: ...

    def is_active_member(self, project_id: str, user_id: str) -> bool: ...


class DesignQuotaPort(Protocol):
    def get_config_int(self, key: str, default: int) -> int: ...

    def get_config_float(self, key: str, default: float) -> float: ...

    def check_and_consume_analysis_quota(self, *, user_id: str, project_id: str) -> None: ...

    def check_and_consume_generation_quota(self, *, user_id: str) -> None: ...


class InteractionRegistryPort(Protocol):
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
        model_id: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: int = 0,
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
        total_latency_ms: int = 0,
    ) -> None: ...


class BacklogGatewayPort(Protocol):
    def list_epics(self, project_id: str) -> list[BacklogEpicSummary]: ...

    def list_sprints(self, project_id: str) -> list[BacklogSprintSummary]: ...

    def list_story_titles(self, project_id: str) -> list[BacklogStorySummary]: ...

    def find_similar_stories(
        self,
        project_id: str,
        title: str,
        threshold: float,
    ) -> list[SimilarStoryMatch]: ...

    def get_epic(self, project_id: str, epic_id: str) -> BacklogEpicSummary | None: ...

    def get_sprint(self, project_id: str, sprint_id: str) -> BacklogSprintSummary | None: ...

    def create_story_from_draft(
        self,
        *,
        project_id: str,
        actor: CurrentUser,
        epic_id: str | None,
        new_epic_name: str | None,
        sprint_id: str | None,
        title: str,
        user_role: str,
        reason: str,
        acceptance_criteria: str,
        definition_of_ready: str,
        definition_of_done: str,
        moscow_priority: str,
        story_points: int | None,
        tasks: list[tuple[str, str]],
    ) -> ImportedStoryResult: ...

    def savepoint(self) -> AbstractContextManager[None]: ...


BackgroundRunner = Callable[[Callable[[], None]], None]
