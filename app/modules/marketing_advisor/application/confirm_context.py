"""HU_DN_11_141: Select completed features, preview text, confirm immutable snapshot."""

from __future__ import annotations

from app.modules.marketing_advisor.api.schemas import (
    CompletedFeatureDTO,
    CompletedFeatureListResponse,
    ConfirmContextResponse,
    ContextPreviewRequest,
    ContextPreviewResponse,
    ContextSnapshotDTO,
)
from app.modules.marketing_advisor.application.create_query import require_marketing_project_member
from app.modules.marketing_advisor.domain import messages
from app.modules.marketing_advisor.domain.entities import (
    MarketingContextSnapshot,
    MarketingMode,
    MarketingQueryStatus,
)
from app.modules.marketing_advisor.domain.rules import (
    MAX_CONTEXT_CHARS,
    MAX_CONTEXT_STORIES,
    redact_pii,
)
from app.modules.marketing_advisor.ports.providers import (
    CompletedFeatureSummary,
    MarketingBacklogContextPort,
    MarketingProjectAccessPort,
)
from app.modules.marketing_advisor.ports.storage import MarketingRepositoryPort
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind


def _render_features_context(features: list[CompletedFeatureSummary]) -> tuple[str, bool]:
    """Render ONLY title, role, feature, reason, and PII-redacted acceptance criteria."""
    blocks: list[str] = []
    any_redacted = False
    for idx, feat in enumerate(features, start=1):
        clean_title, r1 = redact_pii(feat.title)
        clean_role, r2 = redact_pii(feat.user_role)
        clean_feature, r3 = redact_pii(feat.feature)
        clean_reason, r4 = redact_pii(feat.reason)
        clean_criteria, r5 = redact_pii(feat.acceptance_criteria)
        if r1 or r2 or r3 or r4 or r5:
            any_redacted = True
        sprint_part = f" (Sprint: {feat.sprint_name})" if feat.sprint_name else ""
        blocks.append(
            f"[{idx}] {clean_title}{sprint_part}\n"
            f"- Rol: {clean_role}\n"
            f"- Característica: {clean_feature}\n"
            f"- Razón / Resultado: {clean_reason}\n"
            f"- Criterios de aceptación:\n{clean_criteria or '(Sin criterios registrados)'}"
        )
    return "\n\n".join(blocks), any_redacted


class ListCompletedFeaturesUseCase:
    """List completed stories of the project (all tasks DONE) with sprint and completion date."""

    def __init__(
        self,
        *,
        projects: MarketingProjectAccessPort,
        backlog: MarketingBacklogContextPort,
    ) -> None:
        self._projects = projects
        self._backlog = backlog

    def execute(self, *, project_id: str, actor: CurrentUser) -> CompletedFeatureListResponse:
        require_marketing_project_member(self._projects, project_id, actor)
        features = self._backlog.list_completed_features(project_id)
        return CompletedFeatureListResponse(
            items=[
                CompletedFeatureDTO(
                    story_id=f.story_id,
                    title=f.title,
                    user_role=f.user_role,
                    reason=f.reason,
                    sprint_id=f.sprint_id,
                    sprint_name=f.sprint_name,
                    completed_at=f.completed_at,
                )
                for f in features
            ]
        )


class PreviewContextSnapshotUseCase:
    """HU_DN_11_141: Preview exact text to be sent + character count without persisting."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
        backlog: MarketingBacklogContextPort,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._backlog = backlog

    def execute(
        self,
        *,
        project_id: str,
        query_id: str,
        cmd: ContextPreviewRequest,
        actor: CurrentUser,
    ) -> ContextPreviewResponse:
        require_marketing_project_member(self._projects, project_id, actor)
        query = self._repo.get_query(query_id)
        if query is None or query.project_id != project_id:
            raise AppError("QUERY_NOT_FOUND", messages.QUERY_NOT_FOUND, ErrorKind.NOT_FOUND)
        if query.mode != MarketingMode.PROJECT_CONTEXT:
            raise AppError(
                "CONTEXT_NOT_APPLICABLE", messages.CONTEXT_NOT_APPLICABLE, ErrorKind.CONFLICT
            )

        selected = _resolve_selected_features(self._backlog, project_id, cmd.story_ids)
        rendered, pii_redacted = _render_features_context(selected)
        return ContextPreviewResponse(
            story_ids=[f.story_id for f in selected],
            rendered_text=rendered,
            char_count=len(rendered),
            max_chars=MAX_CONTEXT_CHARS,
            exceeds_limit=len(rendered) > MAX_CONTEXT_CHARS,
            pii_redacted=pii_redacted,
        )


class ConfirmContextSnapshotUseCase:
    """HU_DN_11_141: Save an immutable snapshot of completed stories (<=10, <=12000 chars)."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
        backlog: MarketingBacklogContextPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._backlog = backlog
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self,
        *,
        project_id: str,
        query_id: str,
        cmd: ContextPreviewRequest,
        actor: CurrentUser,
    ) -> ConfirmContextResponse:
        require_marketing_project_member(self._projects, project_id, actor)
        query = self._repo.get_query(query_id)
        if query is None or query.project_id != project_id:
            raise AppError("QUERY_NOT_FOUND", messages.QUERY_NOT_FOUND, ErrorKind.NOT_FOUND)
        if query.mode != MarketingMode.PROJECT_CONTEXT:
            raise AppError(
                "CONTEXT_NOT_APPLICABLE", messages.CONTEXT_NOT_APPLICABLE, ErrorKind.CONFLICT
            )
        if query.context_snapshot is not None or self._repo.get_context_snapshot(query.id):
            raise AppError(
                "CONTEXT_ALREADY_CONFIRMED",
                messages.CONTEXT_ALREADY_CONFIRMED,
                ErrorKind.CONFLICT,
            )

        selected = _resolve_selected_features(self._backlog, project_id, cmd.story_ids)
        rendered, pii_redacted = _render_features_context(selected)
        if len(rendered) > MAX_CONTEXT_CHARS:
            raise AppError(
                "CONTEXT_TOO_LARGE",
                messages.CONTEXT_TOO_LARGE,
                ErrorKind.UNPROCESSABLE,
                {"story_ids": messages.CONTEXT_TOO_LARGE},
            )

        now = self._clock.now()
        snapshot = MarketingContextSnapshot(
            id=self._id_gen.generate(),
            query_id=query.id,
            project_id=project_id,
            story_ids=[f.story_id for f in selected],
            rendered_text=rendered,
            char_count=len(rendered),
            pii_redacted=pii_redacted,
            confirmed_by=actor.id,
            confirmed_at=now,
        )
        query.status = MarketingQueryStatus.CONTEXT_CONFIRMED
        query.updated_at = now

        with self._uow:
            self._repo.save_context_snapshot(snapshot)
            self._repo.update_query(query)
            self._uow.commit()

        return ConfirmContextResponse(
            snapshot=ContextSnapshotDTO(
                id=snapshot.id,
                story_ids=snapshot.story_ids,
                rendered_text=snapshot.rendered_text,
                char_count=snapshot.char_count,
                pii_redacted=snapshot.pii_redacted,
                confirmed_by=snapshot.confirmed_by,
                confirmed_at=snapshot.confirmed_at,
            ),
            status=query.status.value,
            message=messages.CONTEXT_CONFIRMED,
        )


def _resolve_selected_features(
    backlog: MarketingBacklogContextPort, project_id: str, story_ids: list[str]
) -> list[CompletedFeatureSummary]:
    unique_ids: list[str] = []
    seen: set[str] = set()
    for sid in story_ids:
        clean = (sid or "").strip()
        if clean and clean not in seen:
            seen.add(clean)
            unique_ids.append(clean)

    if not unique_ids:
        raise AppError(
            "FEATURES_REQUIRED",
            messages.SELECT_AT_LEAST_ONE_FEATURE,
            ErrorKind.UNPROCESSABLE,
            {"story_ids": messages.SELECT_AT_LEAST_ONE_FEATURE},
        )
    if len(unique_ids) > MAX_CONTEXT_STORIES:
        raise AppError(
            "TOO_MANY_FEATURES",
            messages.TOO_MANY_FEATURES,
            ErrorKind.UNPROCESSABLE,
            {"story_ids": messages.TOO_MANY_FEATURES},
        )

    completed = {f.story_id: f for f in backlog.list_completed_features(project_id)}
    selected: list[CompletedFeatureSummary] = []
    for sid in unique_ids:
        feat = completed.get(sid)
        if feat is None:
            raise AppError(
                "FEATURE_NOT_COMPLETED",
                messages.FEATURE_NOT_COMPLETED,
                ErrorKind.UNPROCESSABLE,
                {"story_ids": messages.FEATURE_NOT_COMPLETED},
            )
        selected.append(feat)
    return selected
