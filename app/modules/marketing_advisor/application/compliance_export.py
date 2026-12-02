"""HU_DN_11_145: Mandatory compliance acknowledgement and deterministic Markdown export."""

from __future__ import annotations

from app.modules.marketing_advisor.api.schemas import (
    AcknowledgeComplianceRequest,
    AcknowledgeComplianceResponse,
    ComplianceAckDTO,
)
from app.modules.marketing_advisor.application.create_query import require_marketing_project_member
from app.modules.marketing_advisor.domain import messages
from app.modules.marketing_advisor.domain.entities import ComplianceAcknowledgement
from app.modules.marketing_advisor.domain.schemas import render_suggestion_markdown
from app.modules.marketing_advisor.ports.providers import MarketingProjectAccessPort
from app.modules.marketing_advisor.ports.storage import MarketingRepositoryPort
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind


class AcknowledgeComplianceUseCase:
    """HU_DN_11_145: Record user, timestamp, and rules version before copy/download."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow

    def execute(
        self,
        *,
        project_id: str,
        query_id: str,
        cmd: AcknowledgeComplianceRequest,
        actor: CurrentUser,
    ) -> AcknowledgeComplianceResponse:
        require_marketing_project_member(self._projects, project_id, actor)
        if not cmd.confirmed:
            raise AppError(
                "COMPLIANCE_ACK_REQUIRED",
                messages.COMPLIANCE_ACK_REQUIRED,
                ErrorKind.UNPROCESSABLE,
                {"confirmed": messages.COMPLIANCE_ACK_REQUIRED},
            )

        query = self._repo.get_query(query_id)
        if query is None or query.project_id != project_id:
            raise AppError("QUERY_NOT_FOUND", messages.QUERY_NOT_FOUND, ErrorKind.NOT_FOUND)
        if query.suggestion is None:
            raise AppError(
                "SUGGESTION_NOT_FOUND", messages.SUGGESTION_NOT_FOUND, ErrorKind.CONFLICT
            )

        now = self._clock.now()
        ack = ComplianceAcknowledgement(
            id=self._id_gen.generate(),
            query_id=query.id,
            suggestion_id=query.suggestion.id,
            user_id=actor.id,
            rules_version=query.suggestion.compliance_rules_version,
            had_high_severity=query.suggestion.high_severity_count > 0,
            acknowledged_at=now,
        )
        with self._uow:
            self._repo.save_acknowledgement(ack)
            self._uow.commit()

        names = self._projects.get_user_names({actor.id})
        return AcknowledgeComplianceResponse(
            acknowledgement=ComplianceAckDTO(
                id=ack.id,
                user_id=ack.user_id,
                user_name=names.get(actor.id, "Usuario"),
                rules_version=ack.rules_version,
                had_high_severity=ack.had_high_severity,
                acknowledged_at=ack.acknowledged_at,
            ),
            message=messages.SUGGESTION_READY_FOR_EXPORT,
        )


class ExportMarketingMarkdownUseCase:
    """HU_DN_11_145: Export deterministic Markdown ONLY after compliance acknowledgement."""

    def __init__(
        self,
        *,
        repo: MarketingRepositoryPort,
        projects: MarketingProjectAccessPort,
    ) -> None:
        self._repo = repo
        self._projects = projects

    def execute(self, *, project_id: str, query_id: str, actor: CurrentUser) -> tuple[str, str]:
        require_marketing_project_member(self._projects, project_id, actor)
        query = self._repo.get_query(query_id)
        if query is None or query.project_id != project_id:
            raise AppError("QUERY_NOT_FOUND", messages.QUERY_NOT_FOUND, ErrorKind.NOT_FOUND)
        if query.suggestion is None:
            raise AppError(
                "SUGGESTION_NOT_FOUND", messages.SUGGESTION_NOT_FOUND, ErrorKind.CONFLICT
            )
        if not self._repo.has_user_acknowledged(query.suggestion.id, actor.id):
            raise AppError(
                "COMPLIANCE_ACK_REQUIRED",
                messages.COMPLIANCE_ACK_REQUIRED,
                ErrorKind.CONFLICT,
            )

        project_name = self._projects.get_project_name(project_id)
        markdown = render_suggestion_markdown(
            query.suggestion.content,
            compliance_findings=query.suggestion.compliance_findings,
            references=query.suggestion.references,
            project_name=project_name,
        )
        filename = f"marketing-{query.id[:8]}-{query.language.value}.md"
        return markdown, filename
