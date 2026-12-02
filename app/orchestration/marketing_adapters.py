"""BR-4 isolated orchestration adapters for EP-18 Marketing Advisor."""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.modules.ai.infrastructure.models import AiDailyUsageModel, SystemConfigModel
from app.modules.ai_metrics.application.interaction_registry import (
    InteractionRegistry,
    StepRecord,
)
from app.modules.auth.infrastructure.models import UserModel
from app.modules.backlog.infrastructure.models import StoryTaskModel, UserStoryModel
from app.modules.marketing_advisor.domain import messages
from app.modules.marketing_advisor.ports.providers import CompletedFeatureSummary
from app.modules.projects.infrastructure.models import (
    AuditLogModel,
    ProjectMemberModel,
    ProjectModel,
)
from app.modules.sprints.infrastructure.models import SprintModel
from app.shared.application.ports import Clock, IdGenerator
from app.shared.domain.errors import AppError, ErrorKind

logger = logging.getLogger(__name__)


class SqlAlchemyMarketingProjectAccess:
    def __init__(self, session: Session) -> None:
        self._session = session

    def project_exists(self, project_id: str) -> bool:
        row = self._session.scalar(
            select(ProjectModel.id).where(
                ProjectModel.id == project_id, ProjectModel.deleted_at.is_(None)
            )
        )
        return row is not None

    def get_project_name(self, project_id: str) -> str:
        name = self._session.scalar(select(ProjectModel.name).where(ProjectModel.id == project_id))
        return str(name or "Proyecto")

    def is_active_member(self, project_id: str, user_id: str) -> bool:
        project = self._session.scalar(
            select(ProjectModel).where(
                ProjectModel.id == project_id, ProjectModel.deleted_at.is_(None)
            )
        )
        if project is None:
            return False
        if project.manager_id == user_id or project.owner_id == user_id:
            return True
        member = self._session.scalar(
            select(ProjectMemberModel.user_id).where(
                ProjectMemberModel.project_id == project_id,
                ProjectMemberModel.user_id == user_id,
            )
        )
        return member is not None

    def get_user_names(self, user_ids: set[str]) -> dict[str, str]:
        if not user_ids:
            return {}
        rows = self._session.execute(
            select(UserModel.id, UserModel.name).where(UserModel.id.in_(user_ids))
        ).all()
        return {str(uid): str(name or "Usuario") for uid, name in rows}


class SqlAlchemyMarketingBacklogContext:
    """HU_DN_11_141: Read ONLY completed stories (all tasks DONE, >=1 task), no logs."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_completed_features(self, project_id: str) -> list[CompletedFeatureSummary]:
        stories = list(
            self._session.scalars(
                select(UserStoryModel)
                .where(UserStoryModel.project_id == project_id)
                .order_by(UserStoryModel.updated_at.desc())
            ).all()
        )
        if not stories:
            return []

        story_ids = [s.id for s in stories]
        task_rows = self._session.execute(
            select(
                StoryTaskModel.user_story_id,
                StoryTaskModel.status,
                StoryTaskModel.updated_at,
            ).where(StoryTaskModel.user_story_id.in_(story_ids))
        ).all()

        tasks_by_story: dict[str, list[tuple[str, datetime | None]]] = {}
        for sid, st, upd in task_rows:
            tasks_by_story.setdefault(str(sid), []).append((str(st), upd))

        sprint_ids = {s.sprint_id for s in stories if s.sprint_id}
        sprints_by_id: dict[str, SprintModel] = {}
        if sprint_ids:
            for sp in self._session.scalars(
                select(SprintModel).where(SprintModel.id.in_(sprint_ids))
            ).all():
                sprints_by_id[sp.id] = sp

        completed: list[CompletedFeatureSummary] = []
        for s in stories:
            st_tasks = tasks_by_story.get(s.id, [])
            if not st_tasks:
                continue
            if not all(status.upper() == "DONE" for status, _ in st_tasks):
                continue

            sprint_row = sprints_by_id.get(s.sprint_id) if s.sprint_id else None
            latest_done = max((upd for _, upd in st_tasks if upd is not None), default=s.updated_at)
            completed_at = (
                sprint_row.closed_at if (sprint_row and sprint_row.closed_at) else latest_done
            )
            completed.append(
                CompletedFeatureSummary(
                    story_id=s.id,
                    title=s.title,
                    user_role=s.user_role,
                    feature=s.title,
                    reason=s.reason,
                    acceptance_criteria=s.acceptance_criteria,
                    sprint_id=s.sprint_id,
                    sprint_name=sprint_row.name if sprint_row else None,
                    completed_at=completed_at,
                )
            )
        return completed


class SqlAlchemyMarketingQuotaAdapter:
    """Atomic per-user daily quotas for marketing asset analysis and suggestions."""

    def __init__(self, session: Session, *, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def get_config_int(self, key: str, default: int) -> int:
        row = self._session.get(SystemConfigModel, key)
        if row is None:
            return default
        try:
            return int(row.value)
        except (TypeError, ValueError):
            return default

    def _consume(self, *, service_key: str, limit: int, err_code: str, err_msg: str) -> None:
        if limit <= 0:
            raise AppError(err_code, err_msg, ErrorKind.RATE_LIMITED)
        today = self._clock.now().date()
        row = self._session.scalar(
            select(AiDailyUsageModel).where(
                AiDailyUsageModel.usage_date == today,
                AiDailyUsageModel.service == service_key,
            )
        )
        current = row.count if row is not None else 0
        if current >= limit:
            raise AppError(err_code, err_msg, ErrorKind.RATE_LIMITED)
        if row is None:
            self._session.add(AiDailyUsageModel(usage_date=today, service=service_key, count=1))
        else:
            row.count = current + 1
        self._session.flush()

    def check_and_consume_analysis_quota(self, *, user_id: str) -> None:
        limit = self.get_config_int(
            "marketing_analysis_daily_limit_user", settings.MARKETING_ANALYSIS_DAILY_LIMIT_USER
        )
        self._consume(
            service_key=f"mkt_analysis_user:{user_id}"[:100],
            limit=limit,
            err_code="DAILY_LIMIT_REACHED",
            err_msg=messages.ANALYSIS_DAILY_LIMIT_REACHED,
        )

    def check_and_consume_suggestion_quota(self, *, user_id: str) -> None:
        limit = self.get_config_int(
            "marketing_suggestion_daily_limit_user",
            settings.MARKETING_SUGGESTION_DAILY_LIMIT_USER,
        )
        self._consume(
            service_key=f"mkt_suggest_user:{user_id}"[:100],
            limit=limit,
            err_code="DAILY_LIMIT_REACHED",
            err_msg=messages.SUGGESTION_DAILY_LIMIT_REACHED,
        )


class SqlAlchemyMarketingInteractionAdapter:
    """Fail-closed EP-13 InteractionRegistry bridge for `MARKETING_QUERY` (MKT-12)."""

    def __init__(self, session: Session) -> None:
        self._registry = InteractionRegistry(session)
        self._session = session

    def start_pending(
        self,
        *,
        user_id: str,
        project_id: str,
        source: str,
        request_text: str,
    ) -> str:
        iid = self._registry.start_pending(
            user_id=user_id,
            project_id=project_id,
            source=source,
            request_text=request_text,
            counts_as_usage=True,
        )
        self._session.commit()
        return iid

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
    ) -> None:
        self._registry.record_step(
            interaction_id,
            step_order,
            StepRecord(
                step_type=step_type,
                status=status,
                model_id=model_id,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
            ),
        )
        self._session.commit()

    def complete_success(
        self,
        *,
        interaction_id: str,
        response_text: str,
        model_id: str | None,
        input_tokens: int,
        output_tokens: int,
        total_latency_ms: int,
    ) -> None:
        self._registry.complete_success(
            interaction_id,
            response_text=response_text,
            model_id=model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_latency_ms=total_latency_ms,
        )
        self._session.commit()

    def complete_error(
        self,
        *,
        interaction_id: str,
        error_code: str,
        total_latency_ms: int,
    ) -> None:
        self._registry.complete_error(
            interaction_id,
            error_code=error_code,
            total_latency_ms=total_latency_ms,
        )
        self._session.commit()


class SqlAlchemyMarketingAuditAdapter:
    """HU_DN_11_146: Contentless audit log entry when a marketing query is deleted."""

    def __init__(self, session: Session, *, id_gen: IdGenerator, clock: Clock) -> None:
        self._session = session
        self._id_gen = id_gen
        self._clock = clock

    def record_query_deleted(self, *, project_id: str, query_id: str, actor_id: str) -> None:
        _ = project_id
        self._session.add(
            AuditLogModel(
                id=self._id_gen.generate(),
                user_id=actor_id,
                action="marketing_query.deleted",
                resource_type="marketing_query",
                resource_id=query_id,
                created_at=self._clock.now(),
            )
        )
        self._session.flush()


def is_story_fully_completed(session: Session, story_id: str) -> tuple[bool, int]:
    """Return `(all_done, total_tasks)` for HU_DN_11_147 completion trigger."""
    total = int(
        session.scalar(
            select(func.count())
            .select_from(StoryTaskModel)
            .where(StoryTaskModel.user_story_id == story_id)
        )
        or 0
    )
    if total == 0:
        return False, 0
    not_done = int(
        session.scalar(
            select(func.count())
            .select_from(StoryTaskModel)
            .where(
                StoryTaskModel.user_story_id == story_id,
                StoryTaskModel.status != "DONE",
            )
        )
        or 0
    )
    return not_done == 0, total
