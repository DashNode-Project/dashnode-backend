"""Cross-module orchestration adapters for EP-17 Design Intake (BR-4 isolation)."""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.modules.ai.infrastructure.models import AiDailyUsageModel, SystemConfigModel
from app.modules.ai_metrics.application.interaction_registry import (
    InteractionRegistry,
    StepRecord,
)
from app.modules.auth.infrastructure.models import UserModel
from app.modules.backlog.application.dtos import (
    AssignStoryPointsCommand,
    CreateEpicCommand,
    CreateStoryTaskCommand,
    CreateUserStoryCommand,
)
from app.modules.backlog.application.use_cases import (
    AssignStoryPointsUseCase,
    CreateEpicUseCase,
    CreateStoryTaskUseCase,
    CreateUserStoryUseCase,
)
from app.modules.backlog.domain.entities import (
    EstimationMode,
    MoscowPriority,
    StoryTaskType,
)
from app.modules.backlog.infrastructure.models import EpicModel, UserStoryModel
from app.modules.backlog.infrastructure.repositories import SqlAlchemyBacklogRepository
from app.modules.design_intake.domain import messages
from app.modules.design_intake.domain.rules import format_story_code
from app.modules.design_intake.ports.backlog_gateway import (
    BacklogEpicSummary,
    BacklogSprintSummary,
    BacklogStorySummary,
    ImportedStoryResult,
    SimilarStoryMatch,
)
from app.modules.projects.infrastructure.models import ProjectMemberModel, ProjectModel
from app.modules.sprints.infrastructure.models import SprintModel
from app.orchestration.backlog_adapters import SqlAlchemyProjectLookup as BacklogProjectLookup
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind
from app.shared.infrastructure.clock import SystemClock
from app.shared.infrastructure.id_generator import UuidGenerator

# Process-local fallback lock for SQLite concurrent numbering tests (PostgreSQL uses FOR UPDATE)
_NUMBERING_LOCK = threading.RLock()


class _FlushOnlyUnitOfWork(UnitOfWork):
    """Allows nested Backlog use cases to run inside a parent savepoint transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def __enter__(self) -> _FlushOnlyUnitOfWork:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object | None,
    ) -> None:
        return None

    def commit(self) -> None:
        self._session.flush()

    def rollback(self) -> None:
        return None


class SqlAlchemyDesignProjectAccess:
    def __init__(self, session: Session) -> None:
        self._session = session

    def project_exists(self, project_id: str) -> bool:
        project = self._session.get(ProjectModel, project_id)
        return project is not None and project.deleted_at is None

    def is_active_member(self, project_id: str, user_id: str) -> bool:
        project = self._session.get(ProjectModel, project_id)
        if project is None or project.deleted_at is not None:
            return False
        user = self._session.get(UserModel, user_id)
        if user is None or not user.is_active:
            return False
        role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
        if role_val.lower() in {"admin", "administrator", "administrador"}:
            return True
        if project.manager_id == user_id:
            return True
        member = self._session.get(ProjectMemberModel, (project_id, user_id))
        return member is not None


class SqlAlchemyDesignQuotaAdapter:
    """Atomic daily quota & system_configs reader for EP-17 Design Intake."""

    def __init__(self, session: Session, clock: Clock | None = None) -> None:
        self._session = session
        self._clock = clock or SystemClock()

    def get_config_int(self, key: str, default: int) -> int:
        row = self._session.get(SystemConfigModel, key)
        if row is None:
            return default
        try:
            return int(row.value)
        except ValueError:
            return default

    def get_config_float(self, key: str, default: float) -> float:
        row = self._session.get(SystemConfigModel, key)
        if row is None:
            return default
        try:
            return float(row.value)
        except ValueError:
            return default

    def _consume_key(self, service_key: str, limit: int, error_message: str) -> None:
        if limit <= 0:
            raise AppError("DAILY_LIMIT_REACHED", error_message, ErrorKind.RATE_LIMITED)
        today = self._clock.now().date()
        row = self._session.get(AiDailyUsageModel, {"service": service_key, "usage_date": today})
        current = int(row.count) if row is not None else 0
        if current >= limit:
            raise AppError("DAILY_LIMIT_REACHED", error_message, ErrorKind.RATE_LIMITED)
        if row is None:
            self._session.add(AiDailyUsageModel(service=service_key, usage_date=today, count=1))
        else:
            row.count = current + 1
        self._session.flush()

    def check_and_consume_analysis_quota(self, *, user_id: str, project_id: str) -> None:
        user_limit = self.get_config_int(
            "design_daily_limit_user", settings.DESIGN_DAILY_LIMIT_USER
        )
        project_limit = self.get_config_int(
            "design_daily_limit_project", settings.DESIGN_DAILY_LIMIT_PROJECT
        )
        # Validate both before mutating so a project limit failure never burns user quota
        today = self._clock.now().date()
        user_key = f"dis_an_u_{user_id}"
        proj_key = f"dis_an_p_{project_id}"

        u_row = self._session.get(AiDailyUsageModel, {"service": user_key, "usage_date": today})
        p_row = self._session.get(AiDailyUsageModel, {"service": proj_key, "usage_date": today})
        if user_limit <= 0 or (u_row is not None and int(u_row.count) >= user_limit):
            raise AppError(
                "DAILY_LIMIT_REACHED",
                messages.DAILY_LIMIT_ANALYSIS_REACHED,
                ErrorKind.RATE_LIMITED,
            )
        if project_limit <= 0 or (p_row is not None and int(p_row.count) >= project_limit):
            raise AppError(
                "DAILY_LIMIT_REACHED",
                messages.DAILY_LIMIT_ANALYSIS_REACHED,
                ErrorKind.RATE_LIMITED,
            )

        self._consume_key(user_key, user_limit, messages.DAILY_LIMIT_ANALYSIS_REACHED)
        self._consume_key(proj_key, project_limit, messages.DAILY_LIMIT_ANALYSIS_REACHED)

    def check_and_consume_generation_quota(self, *, user_id: str) -> None:
        gen_limit = self.get_config_int(
            "design_generation_daily_limit_user", settings.DESIGN_GENERATION_DAILY_LIMIT_USER
        )
        self._consume_key(
            f"dis_gen_u_{user_id}", gen_limit, messages.DAILY_LIMIT_GENERATION_REACHED
        )


class SqlAlchemyDesignInteractionRecorder:
    """Fail-closed adapter over EP-13 InteractionRegistry (DA-13-10)."""

    def __init__(self, session: Session) -> None:
        self._registry = InteractionRegistry(session)

    def start_pending(
        self,
        *,
        user_id: str,
        project_id: str,
        source: str,
        request_text: str,
    ) -> str:
        return self._registry.start_pending(
            user_id=user_id,
            project_id=project_id,
            source=source,
            request_text=request_text,
            counts_as_usage=True,
        )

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

    def complete_error(
        self,
        *,
        interaction_id: str,
        error_code: str,
        total_latency_ms: int = 0,
    ) -> None:
        self._registry.complete_error(
            interaction_id,
            error_code=error_code,
            total_latency_ms=total_latency_ms,
        )


def _pg_trgm_trigrams(raw: str) -> set[str]:
    """Mirror PostgreSQL pg_trgm trigram extraction for SQLite fallback."""
    words = re.findall(r"[a-z0-9áéíóúñ]+", raw.lower())
    grams: set[str] = set()
    for word in words:
        padded = f"  {word} "
        for idx in range(len(padded) - 2):
            grams.add(padded[idx : idx + 3])
    return grams


def _python_trgm_similarity(a: str, b: str) -> float:
    ta = _pg_trgm_trigrams(a)
    tb = _pg_trgm_trigrams(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


class SqlAlchemyBacklogGateway:
    """Bridges Design Intake to existing Backlog & Sprints modules (PA-DIS-04, DIS-05, DIS-07)."""

    def __init__(
        self,
        session: Session,
        id_gen: IdGenerator | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._session = session
        self._id_gen = id_gen or UuidGenerator()
        self._clock = clock or SystemClock()

    def list_epics(self, project_id: str) -> list[BacklogEpicSummary]:
        stmt = (
            select(EpicModel)
            .where(EpicModel.project_id == project_id)
            .order_by(EpicModel.sort_order.asc(), EpicModel.created_at.asc())
        )
        rows = self._session.scalars(stmt).all()
        return [
            BacklogEpicSummary(
                id=r.id, project_id=r.project_id, name=r.name, sort_order=int(r.sort_order)
            )
            for r in rows
        ]

    def list_sprints(self, project_id: str) -> list[BacklogSprintSummary]:
        stmt = (
            select(SprintModel)
            .where(SprintModel.project_id == project_id)
            .order_by(SprintModel.start_date.asc(), SprintModel.created_at.asc())
        )
        rows = self._session.scalars(stmt).all()
        return [
            BacklogSprintSummary(id=r.id, project_id=r.project_id, name=r.name, status=r.status)
            for r in rows
        ]

    def list_story_titles(self, project_id: str) -> list[BacklogStorySummary]:
        stmt = select(UserStoryModel).where(UserStoryModel.project_id == project_id)
        rows = self._session.scalars(stmt).all()
        return [
            BacklogStorySummary(id=r.id, epic_id=r.epic_id, project_id=r.project_id, title=r.title)
            for r in rows
        ]

    def find_similar_stories(
        self,
        project_id: str,
        title: str,
        threshold: float,
    ) -> list[SimilarStoryMatch]:
        clean_title = title.strip()
        if not clean_title:
            return []

        bind = self._session.get_bind()
        dialect_name = bind.dialect.name if bind is not None else "sqlite"

        if dialect_name == "postgresql":
            try:
                sql = text(
                    """
                    SELECT id, title, similarity(title, :q) AS sim
                    FROM user_stories
                    WHERE project_id = :project_id
                      AND similarity(title, :q) >= :threshold
                    ORDER BY sim DESC
                    LIMIT 10
                    """
                )
                rows = self._session.execute(
                    sql, {"project_id": project_id, "q": clean_title, "threshold": threshold}
                ).all()
                return [
                    SimilarStoryMatch(story_id=str(r[0]), title=str(r[1]), similarity=float(r[2]))
                    for r in rows
                ]
            except Exception as exc:
                # Fallback if pg_trgm extension not yet installed in ephemeral DB
                logging.getLogger(__name__).debug("pg_trgm query fallback: %s", exc)

        # Dialect-independent pg_trgm-equivalent trigram Jaccard similarity
        stories = self.list_story_titles(project_id)
        matches: list[SimilarStoryMatch] = []
        for st in stories:
            sim = _python_trgm_similarity(clean_title, st.title)
            if sim >= threshold:
                matches.append(SimilarStoryMatch(story_id=st.id, title=st.title, similarity=sim))
        matches.sort(key=lambda m: m.similarity, reverse=True)
        return matches[:10]

    def get_epic(self, project_id: str, epic_id: str) -> BacklogEpicSummary | None:
        row = self._session.get(EpicModel, epic_id)
        if row is None or row.project_id != project_id:
            return None
        return BacklogEpicSummary(
            id=row.id, project_id=row.project_id, name=row.name, sort_order=int(row.sort_order)
        )

    def get_sprint(self, project_id: str, sprint_id: str) -> BacklogSprintSummary | None:
        row = self._session.get(SprintModel, sprint_id)
        if row is None or row.project_id != project_id:
            return None
        return BacklogSprintSummary(
            id=row.id, project_id=row.project_id, name=row.name, status=row.status
        )

    @contextmanager
    def savepoint(self) -> Iterator[None]:
        bind = self._session.get_bind()
        is_sqlite = bind is None or bind.dialect.name == "sqlite"
        if is_sqlite:
            with _NUMBERING_LOCK:
                with self._session.begin_nested():
                    yield
                self._session.commit()
        else:
            with self._session.begin_nested():
                yield

    def _allocate_story_code(self, project_id: str, epic_id: str) -> str:
        """DIS-05: Concurrency-safe server assignment of HU_DN_{epic_num}_{seq}."""
        bind = self._session.get_bind()
        dialect_name = bind.dialect.name if bind is not None else "sqlite"

        if dialect_name == "postgresql":
            # Lock the project row so concurrent imports serialize sequence allocation
            self._session.execute(
                select(ProjectModel.id).where(ProjectModel.id == project_id).with_for_update()
            ).first()

        epics_stmt = (
            select(EpicModel.id)
            .where(EpicModel.project_id == project_id)
            .order_by(EpicModel.sort_order.asc(), EpicModel.created_at.asc(), EpicModel.id.asc())
        )
        epic_ids = [str(eid) for eid in self._session.scalars(epics_stmt).all()]
        try:
            epic_num = epic_ids.index(epic_id) + 1
        except ValueError:
            epic_num = max(1, len(epic_ids))

        story_count = (
            self._session.scalar(
                select(func.count(UserStoryModel.id)).where(UserStoryModel.project_id == project_id)
            )
            or 0
        )
        seq = int(story_count) + 1
        return format_story_code(epic_num, seq)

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
    ) -> ImportedStoryResult:
        backlog_repo = SqlAlchemyBacklogRepository(self._session)
        proj_lookup = BacklogProjectLookup(self._session)
        flush_uow = _FlushOnlyUnitOfWork(self._session)

        # 1. Create epic if requested new, else verify existing
        target_epic_id = epic_id
        if target_epic_id is None:
            epic_uc = CreateEpicUseCase(
                backlog=backlog_repo,
                projects=proj_lookup,
                id_gen=self._id_gen,
                clock=self._clock,
                uow=flush_uow,
            )
            epic_dto, _ = epic_uc.execute(
                project_id,
                CreateEpicCommand(
                    name=(new_epic_name or "Diseño a historias")[:100],
                    description="Épica creada desde Diseño a historias (EP-17).",
                    color="#3B82F6",
                ),
                actor,
            )
            target_epic_id = epic_dto.id

        # 2. Allocate server-side HU_DN_{epic}_{seq} under concurrency lock
        with _NUMBERING_LOCK:
            story_code = self._allocate_story_code(project_id, target_epic_id)

            # 3. Create user story via existing CreateUserStoryUseCase
            story_uc = CreateUserStoryUseCase(
                backlog=backlog_repo,
                projects=proj_lookup,
                id_gen=self._id_gen,
                clock=self._clock,
                uow=flush_uow,
            )
            moscow_enum = MoscowPriority(moscow_priority)
            story_dto, _ = story_uc.execute(
                target_epic_id,
                CreateUserStoryCommand(
                    title=title[:200],
                    user_role=user_role[:200],
                    reason=reason[:2000],
                    acceptance_criteria=acceptance_criteria[:8000],
                    definition_of_ready=definition_of_ready[:16000],
                    definition_of_done=definition_of_done[:16000],
                    moscow_priority=moscow_enum,
                    estimation_mode=EstimationMode.STORY,
                ),
                actor,
            )

            # Persist server-assigned code in story.label and optional sprint assignment
            story_row = self._session.get(UserStoryModel, story_dto.id)
            if story_row is not None:
                story_row.label = story_code
                if sprint_id is not None:
                    sprint_row = self._session.get(SprintModel, sprint_id)
                    if sprint_row is None or sprint_row.project_id != project_id:
                        raise AppError(
                            "SPRINT_CLOSED", messages.IMPORT_SPRINT_CLOSED, ErrorKind.CONFLICT
                        )
                    if sprint_row.status.upper() == "CLOSED":
                        raise AppError(
                            "SPRINT_CLOSED", messages.IMPORT_SPRINT_CLOSED, ErrorKind.CONFLICT
                        )
                    story_row.sprint_id = sprint_id
                self._session.flush()

        # 4. Assign Fibonacci story points via existing AssignStoryPointsUseCase
        if story_points is not None:
            pts_uc = AssignStoryPointsUseCase(
                backlog=backlog_repo,
                projects=proj_lookup,
                clock=self._clock,
                uow=flush_uow,
            )
            pts_uc.execute(
                story_dto.id,
                AssignStoryPointsCommand(story_points=story_points),
                actor,
            )

        # 5. Create technical tasks via existing CreateStoryTaskUseCase
        task_uc = CreateStoryTaskUseCase(
            backlog=backlog_repo,
            projects=proj_lookup,
            id_gen=self._id_gen,
            clock=self._clock,
            uow=flush_uow,
        )
        tasks_created = 0
        for task_name, task_type_raw in tasks:
            try:
                t_type = StoryTaskType(task_type_raw)
            except ValueError:
                t_type = StoryTaskType.BACKEND
            task_uc.execute(
                story_dto.id,
                CreateStoryTaskCommand(
                    name=task_name[:200],
                    task_type=t_type,
                    notes=f"Generada desde EP-17 ({story_code})",
                ),
                actor,
            )
            tasks_created += 1

        return ImportedStoryResult(
            story_id=story_dto.id,
            story_code=story_code,
            epic_id=target_epic_id,
            tasks_created=tasks_created,
        )
