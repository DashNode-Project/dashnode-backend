"""HU_DN_10_138: Suggest Epic, Sprint, and detect duplicates with pg_trgm (read-only)."""

from __future__ import annotations

import re

from app.modules.design_intake.api.schemas import (
    DuplicateCandidateDTO,
    PlacementEpicDTO,
    PlacementSprintDTO,
    PlacementSuggestionResponse,
)
from app.modules.design_intake.application.upload_design import _require_project_member
from app.modules.design_intake.domain import messages
from app.modules.design_intake.domain.story_draft import max_duplicate_similarity
from app.modules.design_intake.ports.backlog_gateway import (
    BacklogEpicSummary,
    BacklogGatewayPort,
    BacklogSprintSummary,
    DesignQuotaPort,
    ProjectAccessPort,
)
from app.modules.design_intake.ports.draft_repository import DesignIntakeRepository
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind

_EPIC_MATCH_THRESHOLD = 0.25
_STOPWORDS = frozenset(
    {"de", "la", "el", "los", "las", "en", "un", "una", "y", "para", "por", "con", "del", "al"}
)


def _tokenize(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9áéíóúñ]+", text.lower())
    return {t for t in tokens if len(t) > 2 and t not in _STOPWORDS}


def _lexical_overlap(a: str, b: str) -> float:
    ta = _tokenize(a)
    tb = _tokenize(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


def _propose_new_epic_name(title: str) -> str:
    cleaned = title.strip()
    words = [w for w in re.split(r"\s+", cleaned) if w]
    if not words:
        return "Nueva épica de diseño"
    short = " ".join(words[:4])
    return f"Módulo: {short}"[:100]


def _select_best_epic(
    epics: list[BacklogEpicSummary],
    story_title: str,
    story_feature: str,
) -> tuple[PlacementEpicOptionDTO, str]:
    if not epics:
        proposed = _propose_new_epic_name(story_title)
        return (
            PlacementEpicDTO(id=None, name=proposed, is_new=True),
            messages.NO_EPICS_FOUND,
        )

    combined = f"{story_title} {story_feature}"
    best_epic: BacklogEpicSummary | None = None
    best_score = 0.0
    for ep in epics:
        score = _lexical_overlap(ep.name, combined)
        if score > best_score:
            best_score = score
            best_epic = ep

    if best_epic is not None and best_score >= _EPIC_MATCH_THRESHOLD:
        return (
            PlacementEpicDTO(id=best_epic.id, name=best_epic.name, is_new=False),
            f"Coincidencia léxica con la épica existente '{best_epic.name}'.",
        )

    proposed = _propose_new_epic_name(story_title)
    return (
        PlacementEpicDTO(id=None, name=proposed, is_new=True),
        f"Ninguna épica existente coincide con el dominio; se propone crear '{proposed}'.",
    )


PlacementEpicOptionDTO = PlacementEpicDTO


def _select_best_sprint(
    sprints: list[BacklogSprintSummary],
) -> tuple[PlacementSprintDTO | None, str]:
    """Never suggest CLOSED sprints; prefer ACTIVE, else nearest PLANNING, else Backlog."""
    eligible = [s for s in sprints if s.status.upper() != "CLOSED"]
    active = [s for s in eligible if s.status.upper() == "ACTIVE"]
    if active:
        s = active[0]
        return (
            PlacementSprintDTO(id=s.id, name=s.name, status=s.status),
            f"Se sugiere el sprint activo '{s.name}'.",
        )
    planning = [s for s in eligible if s.status.upper() == "PLANNING"]
    if planning:
        s = planning[0]
        return (
            PlacementSprintDTO(id=s.id, name=s.name, status=s.status),
            f"Se sugiere el próximo sprint planificado '{s.name}'.",
        )
    return None, "Sin sprint activo ni planificado; se sugiere dejar en el backlog sin sprint."


class SuggestPlacementUseCase:
    """HU_DN_10_138: Suggest epic + sprint and detect duplicates (project-scoped, read-only)."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        backlog: BacklogGatewayPort,
        quota: DesignQuotaPort,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._backlog = backlog
        self._quota = quota
        self._clock = clock
        self._uow = uow

    def execute(
        self, *, project_id: str, draft_id: str, actor: CurrentUser
    ) -> PlacementSuggestionResponse:
        _require_project_member(self._projects, project_id, actor)
        draft = self._repo.get_draft(draft_id)
        if draft is None or draft.project_id != project_id:
            raise AppError("DRAFT_NOT_FOUND", messages.DRAFT_NOT_FOUND, ErrorKind.NOT_FOUND)

        dup_threshold = self._quota.get_config_float("design_duplicate_threshold", 0.6)
        dup_block = self._quota.get_config_float("design_duplicate_block", 0.9)

        epics = self._backlog.list_epics(project_id)
        sprints = self._backlog.list_sprints(project_id)

        title = str(draft.content.get("title", ""))
        feature = str(draft.content.get("feature", ""))

        epic_dto, epic_reason = _select_best_epic(epics, title, feature)
        sprint_dto, sprint_reason = _select_best_sprint(sprints)

        # Duplicate search scoped strictly to project_id (pg_trgm on PostgreSQL)
        matches = self._backlog.find_similar_stories(project_id, title, dup_threshold)
        dup_dtos = [
            DuplicateCandidateDTO(
                story_id=m.story_id,
                title=m.title,
                similarity=round(float(m.similarity), 4),
            )
            for m in matches
        ]
        dup_dicts = [d.model_dump() for d in dup_dtos]

        highest_sim = max_duplicate_similarity(dup_dicts)
        blocked = highest_sim >= dup_block and not draft.duplicate_override

        reason = f"{epic_reason} {sprint_reason}"
        message = messages.NO_EPICS_FOUND if not epics else messages.PLACEMENT_SUGGESTED

        # Persist suggestion metadata on the draft ONLY (backlog is never modified)
        if draft.suggested_epic_id is None and draft.suggested_epic_name is None:
            draft.suggested_epic_id = epic_dto.id
            draft.suggested_epic_name = epic_dto.name if epic_dto.is_new else None
        if draft.suggested_sprint_id is None and sprint_dto is not None:
            draft.suggested_sprint_id = sprint_dto.id
        draft.placement_reason = reason
        draft.duplicate_candidates = dup_dicts
        draft.updated_at = self._clock.now()

        with self._uow:
            self._repo.save_draft_no_version_check(draft)
            self._uow.commit()

        return PlacementSuggestionResponse(
            draft_id=draft.id,
            epic=epic_dto,
            sprint=sprint_dto,
            duplicates=dup_dtos,
            reason=reason,
            blocked_by_duplicate=blocked,
            message=message,
        )
