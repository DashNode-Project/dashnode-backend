"""Time logs, task status and personal task list (HU_DN_04_56, 57, 61)."""

from decimal import Decimal

from app.modules.backlog.application.access import can_manage_story_tasks, can_view_backlog
from app.modules.backlog.application.dtos import (
    ChangeTaskStatusCommand,
    ChangeTaskStatusResponse,
    LogTaskHoursCommand,
    LogTaskHoursResponse,
    MyTaskItemDTO,
    MyTasksResponse,
)
from app.modules.backlog.application.ports import (
    FeatureCompletedNotifierPort,
    MyTaskItemsQueryPort,
    ProjectLookupPort,
)
from app.modules.backlog.application.use_cases import _require_project
from app.modules.backlog.domain import messages
from app.modules.backlog.domain.entities import (
    MANUAL_TASK_STATUSES,
    StoryTaskStatus,
    parse_story_task_status,
)
from app.modules.backlog.domain.ports import BacklogRepository
from app.modules.sprints.domain.ports import SprintRepository
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.authorization import AccessDeniedError
from app.shared.domain.errors import AppError, ErrorKind


def _hours_error(hours: Decimal) -> str | None:
    if not hours.is_finite():
        return messages.HOURS_MUST_BE_POSITIVE
    exponent = hours.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        return messages.HOURS_DECIMALS
    if hours <= 0:
        return messages.HOURS_MUST_BE_POSITIVE
    if hours > Decimal("24"):
        return messages.HOURS_MAX_PER_ENTRY
    return None


class LogStoryTaskHoursUseCase:
    def __init__(
        self,
        backlog: BacklogRepository,
        projects: ProjectLookupPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._backlog = backlog
        self._projects = projects
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self, project_id: str, task_id: str, cmd: LogTaskHoursCommand, actor: CurrentUser
    ) -> LogTaskHoursResponse:
        task = self._backlog.get_story_task(task_id)
        if task is None or task.project_id != project_id:
            raise AppError(
                "STORY_TASK_NOT_FOUND", messages.STORY_TASK_NOT_FOUND, ErrorKind.NOT_FOUND
            )
        project = _require_project(self._projects, project_id)
        if not can_manage_story_tasks(actor, project, self._projects):
            raise AppError("NOT_PROJECT_MEMBER", messages.NOT_PROJECT_MEMBER, ErrorKind.FORBIDDEN)
        problem = _hours_error(cmd.hours_spent)
        comment = (cmd.comment or "").strip()
        if comment and len(comment) > 500:
            problem = messages.HOURS_COMMENT_TOO_LONG
        if problem:
            raise AppError("HOURS_INVALID", problem, ErrorKind.VALIDATION, {"hours_spent": problem})
        now = self._clock.now()
        task.logged_hours = (task.logged_hours or Decimal("0")) + cmd.hours_spent
        task.updated_at = now
        with self._uow:
            self._backlog.add_time_log(
                log_id=self._id_gen.generate(),
                task_id=task.id,
                user_id=actor.id,
                hours=cmd.hours_spent,
                comment=comment or None,
                when=now,
            )
            self._backlog.update_story_task(task)
            self._uow.commit()
        return LogTaskHoursResponse(
            message=messages.HOURS_LOGGED, total_logged_hours=task.logged_hours
        )


class ChangeStoryTaskStatusUseCase:
    def __init__(
        self,
        backlog: BacklogRepository,
        projects: ProjectLookupPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
        *,
        feature_completed_notifier: FeatureCompletedNotifierPort | None = None,
    ) -> None:
        self._backlog = backlog
        self._projects = projects
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow
        self._feature_completed_notifier = feature_completed_notifier

    def execute(
        self, project_id: str, task_id: str, cmd: ChangeTaskStatusCommand, actor: CurrentUser
    ) -> ChangeTaskStatusResponse:
        task = self._backlog.get_story_task(task_id)
        if task is None or task.project_id != project_id:
            raise AppError(
                "STORY_TASK_NOT_FOUND", messages.STORY_TASK_NOT_FOUND, ErrorKind.NOT_FOUND
            )
        project = _require_project(self._projects, project_id)
        if not can_view_backlog(actor, project, self._projects):
            raise AccessDeniedError()
        target = parse_story_task_status(cmd.status.strip())
        if target is None:
            raise AppError("STATUS_INVALID", messages.TASK_STATUS_INVALID, ErrorKind.VALIDATION)
        if task.status == StoryTaskStatus.CORRECTION or target == StoryTaskStatus.CORRECTION:
            raise AppError(
                "STATUS_CORRECTION", messages.TASK_STATUS_CORRECTION, ErrorKind.VALIDATION
            )
        if target not in MANUAL_TASK_STATUSES:
            raise AppError(
                "STATUS_CORRECTION", messages.TASK_STATUS_CORRECTION, ErrorKind.VALIDATION
            )
        if actor.role == "developer" and task.assignee_id != actor.id:
            raise AppError("STATUS_OWN_ONLY", messages.TASK_STATUS_OWN_ONLY, ErrorKind.FORBIDDEN)
        if actor.role == "manager" and project.manager_id != actor.id:
            raise AccessDeniedError()
        now = self._clock.now()
        previous = task.status.value
        story_tasks = self._backlog.list_tasks_by_story(task.user_story_id)
        was_story_done = bool(story_tasks) and all(
            item.status == StoryTaskStatus.DONE for item in story_tasks
        )
        will_be_story_done = (
            target == StoryTaskStatus.DONE
            and bool(story_tasks)
            and all(
                item.id == task.id or item.status == StoryTaskStatus.DONE for item in story_tasks
            )
        )
        task.status = target
        task.updated_at = now
        with self._uow:
            self._backlog.add_status_history(
                history_id=self._id_gen.generate(),
                task_id=task.id,
                user_id=actor.id,
                previous_status=previous,
                new_status=target.value,
                when=now,
            )
            self._backlog.update_story_task(task)
            if (
                will_be_story_done
                and not was_story_done
                and self._feature_completed_notifier is not None
            ):
                story = self._backlog.get_user_story(task.user_story_id)
                if story is not None:
                    self._feature_completed_notifier.notify_feature_completed_in_tx(
                        project_id=project_id,
                        story_id=story.id,
                        story_title=story.title,
                        project_name=project.name,
                        actor_id=actor.id,
                        completed_date=now.date().isoformat(),
                    )
            self._uow.commit()
        return ChangeTaskStatusResponse(message=messages.TASK_STATUS_UPDATED, status=target.value)


class ListMyTasksUseCase:
    def __init__(
        self,
        backlog: BacklogRepository,
        projects: ProjectLookupPort,
        *,
        sprint_lookup: SprintRepository | None = None,
        my_tasks_query: MyTaskItemsQueryPort | None = None,
    ) -> None:
        self._backlog = backlog
        self._projects = projects
        self._sprints = sprint_lookup
        self._my_tasks_query = my_tasks_query

    def execute(
        self, actor: CurrentUser, *, project_id: str | None, status: str | None
    ) -> MyTasksResponse:
        wanted_status = parse_story_task_status(status) if status else None
        if self._my_tasks_query is not None:
            fast_items = self._my_tasks_query.list_for_assignee(
                actor.id,
                project_id=project_id,
                status_filter=wanted_status.value if wanted_status else None,
            )
            if not fast_items:
                if wanted_status or project_id:
                    return MyTasksResponse(tasks=[], message=messages.MY_TASKS_FILTER_EMPTY)
                return MyTasksResponse(tasks=[], message=messages.MY_TASKS_EMPTY)
            return MyTasksResponse(tasks=fast_items)

        rows = self._backlog.list_tasks_for_assignee(actor.id)
        if not rows:
            return MyTasksResponse(tasks=[], message=messages.MY_TASKS_EMPTY)
        items: list[MyTaskItemDTO] = []
        for task in rows:
            if project_id and task.project_id != project_id:
                continue
            if wanted_status and task.status != wanted_status:
                continue
            project = self._projects.get_project(task.project_id)
            story = self._backlog.get_user_story(task.user_story_id)
            if project is None or story is None:
                continue
            epic_payload = None
            epic = self._backlog.get_epic(story.epic_id)
            if epic is not None:
                epic_payload = {"id": epic.id, "name": epic.name}
            sprint_payload = None
            if story.sprint_id and self._sprints is not None:
                sprint = self._sprints.get_by_id(story.sprint_id)
                if sprint is not None:
                    sprint_payload = {"id": sprint.id, "name": sprint.name}
            items.append(
                MyTaskItemDTO(
                    id=task.id,
                    name=task.name,
                    project={"id": project.id, "name": project.name},
                    user_story={"id": story.id, "title": story.title},
                    status=task.status.value,
                    estimated_hours=task.estimated_hours,
                    logged_hours=task.logged_hours,
                    epic=epic_payload,
                    sprint=sprint_payload,
                )
            )
        if not items:
            return MyTasksResponse(tasks=[], message=messages.MY_TASKS_FILTER_EMPTY)
        return MyTasksResponse(tasks=items)
