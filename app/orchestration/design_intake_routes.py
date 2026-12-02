"""FastAPI HTTP routes for EP-17 Design Intake (HU_DN_10_134 .. HU_DN_10_139)."""

from __future__ import annotations

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Header,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import Response as RawResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.modules.design_intake.adapters.gemini_design_vision import GeminiDesignVisionProvider
from app.modules.design_intake.adapters.gemini_draft_text import GeminiDraftTextProvider
from app.modules.design_intake.adapters.local_design_storage import (
    HmacDesignSignedUrlGenerator,
    LocalDesignStorage,
)
from app.modules.design_intake.api.schemas import (
    ConfirmDraftRequest,
    DesignAnalysisDetailResponse,
    DesignUploadListResponse,
    DraftHistoryListResponse,
    DraftStatusActionResponse,
    EditDraftRequest,
    GenerateDraftsResponse,
    ImportDraftsRequest,
    ImportDraftsResponse,
    PlacementSuggestionResponse,
    StartAnalysisRequest,
    StartAnalysisResponse,
    StoryDraftDTO,
    StoryDraftListResponse,
    UploadDesignResponse,
    ValidateAnalysisRequest,
    ValidateAnalysisResponse,
)
from app.modules.design_intake.application.analyze_design import (
    AnalyzeDesignUseCase,
    GetDesignAnalysisUseCase,
    ValidateDesignAnalysisUseCase,
)
from app.modules.design_intake.application.generate_drafts import (
    GenerateStoryDraftsUseCase,
    ListStoryDraftsUseCase,
)
from app.modules.design_intake.application.import_drafts import (
    ExportDraftMarkdownUseCase,
    ImportDraftsUseCase,
)
from app.modules.design_intake.application.review_draft import (
    CloneDraftVersionUseCase,
    ConfirmDraftUseCase,
    DiscardDraftUseCase,
    EditDraftUseCase,
    GetDraftHistoryUseCase,
)
from app.modules.design_intake.application.suggest_placement import SuggestPlacementUseCase
from app.modules.design_intake.application.upload_design import (
    GetDesignImageContentUseCase,
    ListDesignUploadsUseCase,
    UploadDesignUseCase,
)
from app.modules.design_intake.infrastructure.repositories import SqlAlchemyDesignIntakeRepository
from app.orchestration.design_intake_adapters import (
    SqlAlchemyBacklogGateway,
    SqlAlchemyDesignInteractionRecorder,
    SqlAlchemyDesignProjectAccess,
    SqlAlchemyDesignQuotaAdapter,
)
from app.orchestration.security import get_current_user
from app.shared.application.identity import CurrentUser
from app.shared.infrastructure.clock import SystemClock
from app.shared.infrastructure.database import SqlAlchemyUnitOfWork, get_db_session
from app.shared.infrastructure.id_generator import UuidGenerator

router = APIRouter(prefix="/projects/{project_id}/design-intake", tags=["design-intake"])

_clock = SystemClock()
_id_gen = UuidGenerator()
_storage = LocalDesignStorage()
_signed_urls = HmacDesignSignedUrlGenerator()
_vision_provider = GeminiDesignVisionProvider()
_draft_text_provider = GeminiDraftTextProvider()


def get_design_vision_provider() -> GeminiDesignVisionProvider:
    return _vision_provider


def get_draft_text_provider() -> GeminiDraftTextProvider:
    return _draft_text_provider


def get_design_storage() -> LocalDesignStorage:
    return _storage


def _parse_bool(raw: str | bool) -> bool:
    if isinstance(raw, bool):
        return raw
    return raw.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


@router.post(
    "/uploads",
    response_model=UploadDesignResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Subir 1-8 imágenes de interfaz para análisis (HU_DN_10_134)",
)
async def upload_design_images(
    project_id: str,
    files: list[UploadFile] = File(default=[]),
    title: str | None = Form(default=None),
    user_confirmed_no_sensitive_data: str = Form(default="false"),
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    storage: LocalDesignStorage = Depends(get_design_storage),
) -> UploadDesignResponse:
    raw_files: list[bytes] = []
    for upload_file in files:
        raw_files.append(await upload_file.read())

    uc = UploadDesignUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        storage=storage,
        signed_urls=_signed_urls,
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
        retention_days=settings.DESIGN_RETENTION_DAYS,
        signed_url_ttl_seconds=settings.DESIGN_SIGNED_URL_TTL_SECONDS,
    )
    return uc.execute(
        project_id=project_id,
        raw_files=raw_files,
        title=title,
        user_confirmed_no_sensitive_data=_parse_bool(user_confirmed_no_sensitive_data),
        actor=actor,
    )


@router.get(
    "/uploads",
    response_model=DesignUploadListResponse,
    summary="Listar cargas de diseño del proyecto",
)
def list_design_uploads(
    project_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> DesignUploadListResponse:
    uc = ListDesignUploadsUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        signed_urls=_signed_urls,
        signed_url_ttl_seconds=settings.DESIGN_SIGNED_URL_TTL_SECONDS,
    )
    return uc.execute(project_id, actor)


@router.get(
    "/images/{image_id}/content",
    summary="Servir imagen de diseño privada con URL firmada HMAC (HU_DN_10_134)",
)
def get_design_image_content(
    project_id: str,
    image_id: str,
    variant: str = Query(default="full"),
    expires: int = Query(...),
    signature: str = Query(...),
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    storage: LocalDesignStorage = Depends(get_design_storage),
) -> RawResponse:
    uc = GetDesignImageContentUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        storage=storage,
        signed_urls=_signed_urls,
    )
    data, mime = uc.execute(
        project_id=project_id,
        image_id=image_id,
        variant=variant,
        expires=expires,
        signature=signature,
        actor=actor,
    )
    return RawResponse(
        content=data,
        media_type=mime,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post(
    "/uploads/{upload_id}/analyses",
    response_model=StartAnalysisResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Iniciar análisis estructurado visual de la interfaz (HU_DN_10_135)",
)
def start_design_analysis(
    project_id: str,
    upload_id: str,
    response: Response,
    background_tasks: BackgroundTasks,
    body: StartAnalysisRequest | None = None,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    vision_provider: GeminiDesignVisionProvider = Depends(get_design_vision_provider),
    storage: LocalDesignStorage = Depends(get_design_storage),
) -> StartAnalysisResponse:
    uc = AnalyzeDesignUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        quota=SqlAlchemyDesignQuotaAdapter(db, clock=_clock),
        storage=storage,
        vision_provider=vision_provider,
        interactions=SqlAlchemyDesignInteractionRecorder(db),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
        background_runner=background_tasks.add_task,
    )
    result, http_status = uc.execute(
        project_id=project_id,
        upload_id=upload_id,
        actor=actor,
        force_new=body.force_new if body else False,
    )
    response.status_code = http_status
    return result


@router.get(
    "/analyses/{analysis_id}",
    response_model=DesignAnalysisDetailResponse,
    summary="Consultar estado y resultado estructurado del análisis (HU_DN_10_135)",
)
def get_design_analysis(
    project_id: str,
    analysis_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> DesignAnalysisDetailResponse:
    uc = GetDesignAnalysisUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        signed_urls=_signed_urls,
        signed_url_ttl_seconds=settings.DESIGN_SIGNED_URL_TTL_SECONDS,
    )
    return uc.execute(project_id=project_id, analysis_id=analysis_id, actor=actor)


@router.post(
    "/analyses/{analysis_id}/validate",
    response_model=ValidateAnalysisResponse,
    summary="Validar análisis visual (solo Admin o Gerente) (HU_DN_10_135)",
)
def validate_design_analysis(
    project_id: str,
    analysis_id: str,
    _body: ValidateAnalysisRequest | None = None,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ValidateAnalysisResponse:
    uc = ValidateDesignAnalysisUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, analysis_id=analysis_id, actor=actor, approve=True)


@router.post(
    "/analyses/{analysis_id}/reject",
    response_model=ValidateAnalysisResponse,
    summary="Rechazar análisis visual (solo Admin o Gerente) (HU_DN_10_135)",
)
def reject_design_analysis(
    project_id: str,
    analysis_id: str,
    _body: ValidateAnalysisRequest | None = None,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ValidateAnalysisResponse:
    uc = ValidateDesignAnalysisUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, analysis_id=analysis_id, actor=actor, approve=False)


@router.post(
    "/analyses/{analysis_id}/drafts",
    response_model=GenerateDraftsResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Generar borradores de historias de usuario desde análisis validado (HU_DN_10_136)",
)
def generate_story_drafts(
    project_id: str,
    analysis_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    text_provider: GeminiDraftTextProvider = Depends(get_draft_text_provider),
) -> GenerateDraftsResponse:
    uc = GenerateStoryDraftsUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        backlog=SqlAlchemyBacklogGateway(db, id_gen=_id_gen, clock=_clock),
        quota=SqlAlchemyDesignQuotaAdapter(db, clock=_clock),
        text_provider=text_provider,
        interactions=SqlAlchemyDesignInteractionRecorder(db),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, analysis_id=analysis_id, actor=actor)


@router.get(
    "/analyses/{analysis_id}/drafts",
    response_model=StoryDraftListResponse,
    summary="Listar borradores generados y cobertura de trazabilidad (HU_DN_10_136)",
)
def list_story_drafts(
    project_id: str,
    analysis_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> StoryDraftListResponse:
    uc = ListStoryDraftsUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        quota=SqlAlchemyDesignQuotaAdapter(db, clock=_clock),
    )
    return uc.execute(project_id=project_id, analysis_id=analysis_id, actor=actor)


@router.patch(
    "/drafts/{draft_id}",
    response_model=StoryDraftDTO,
    summary="Editar borrador con bloqueo optimista y registro de cambios (HU_DN_10_137)",
)
def edit_story_draft(
    project_id: str,
    draft_id: str,
    body: EditDraftRequest,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> StoryDraftDTO:
    uc = EditDraftUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        quota=SqlAlchemyDesignQuotaAdapter(db, clock=_clock),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, draft_id=draft_id, cmd=body, actor=actor)


@router.post(
    "/drafts/{draft_id}/confirm",
    response_model=DraftStatusActionResponse,
    summary="Confirmar borrador de historia (HU_DN_10_137)",
)
def confirm_story_draft(
    project_id: str,
    draft_id: str,
    body: ConfirmDraftRequest | None = None,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> DraftStatusActionResponse:
    uc = ConfirmDraftUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        quota=SqlAlchemyDesignQuotaAdapter(db, clock=_clock),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(
        project_id=project_id,
        draft_id=draft_id,
        cmd=body or ConfirmDraftRequest(),
        actor=actor,
    )


@router.post(
    "/drafts/{draft_id}/discard",
    response_model=DraftStatusActionResponse,
    summary="Descartar borrador sin borrar auditoría (HU_DN_10_137)",
)
def discard_story_draft(
    project_id: str,
    draft_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> DraftStatusActionResponse:
    uc = DiscardDraftUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, draft_id=draft_id, actor=actor)


@router.post(
    "/drafts/{draft_id}/clone",
    response_model=StoryDraftDTO,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una nueva versión editable de un borrador confirmado (HU_DN_10_137)",
)
def clone_story_draft(
    project_id: str,
    draft_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> StoryDraftDTO:
    uc = CloneDraftVersionUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        quota=SqlAlchemyDesignQuotaAdapter(db, clock=_clock),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, draft_id=draft_id, actor=actor)


@router.get(
    "/drafts/{draft_id}/history",
    response_model=DraftHistoryListResponse,
    summary="Historial de auditoría de un borrador (HU_DN_10_137)",
)
def get_story_draft_history(
    project_id: str,
    draft_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> DraftHistoryListResponse:
    uc = GetDraftHistoryUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
    )
    return uc.execute(project_id=project_id, draft_id=draft_id, actor=actor)


@router.get(
    "/drafts/{draft_id}/placement",
    response_model=PlacementSuggestionResponse,
    summary="Sugerir épica, sprint y detectar duplicados (HU_DN_10_138)",
)
def suggest_draft_placement(
    project_id: str,
    draft_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> PlacementSuggestionResponse:
    uc = SuggestPlacementUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        backlog=SqlAlchemyBacklogGateway(db, id_gen=_id_gen, clock=_clock),
        quota=SqlAlchemyDesignQuotaAdapter(db, clock=_clock),
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, draft_id=draft_id, actor=actor)


@router.post(
    "/drafts/import",
    response_model=ImportDraftsResponse,
    summary="Importar lote de borradores confirmados al backlog (HU_DN_10_139)",
)
def import_confirmed_drafts(
    project_id: str,
    body: ImportDraftsRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ImportDraftsResponse:
    uc = ImportDraftsUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        backlog=SqlAlchemyBacklogGateway(db, id_gen=_id_gen, clock=_clock),
        quota=SqlAlchemyDesignQuotaAdapter(db, clock=_clock),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(
        project_id=project_id,
        cmd=body,
        idempotency_key=idempotency_key,
        actor=actor,
    )


@router.get(
    "/drafts/{draft_id}/markdown",
    summary="Exportar borrador en Markdown determinista del proyecto (HU_DN_10_139)",
)
def export_draft_markdown(
    project_id: str,
    draft_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> RawResponse:
    uc = ExportDraftMarkdownUseCase(
        repo=SqlAlchemyDesignIntakeRepository(db),
        projects=SqlAlchemyDesignProjectAccess(db),
        backlog=SqlAlchemyBacklogGateway(db, id_gen=_id_gen, clock=_clock),
    )
    markdown, filename = uc.execute(project_id=project_id, draft_id=draft_id, actor=actor)
    return RawResponse(
        content=markdown.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
