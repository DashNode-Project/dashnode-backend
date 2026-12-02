"""FastAPI HTTP routes for EP-18 Marketing Advisor (HU_DN_11_140 .. HU_DN_11_146)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import Response as RawResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.modules.marketing_advisor.adapters.gemini_marketing import (
    GeminiMarketingAssetAnalyzer,
    GeminiMarketingSuggestionProvider,
)
from app.modules.marketing_advisor.adapters.local_storage import (
    HmacMarketingSignedUrlGenerator,
    LocalMarketingStorage,
)
from app.modules.marketing_advisor.adapters.reference_search import (
    SafeMarketReferenceSearchAdapter,
)
from app.modules.marketing_advisor.api.schemas import (
    AcknowledgeComplianceRequest,
    AcknowledgeComplianceResponse,
    AnalyzeAssetsResponse,
    CompletedFeatureListResponse,
    ConfirmContextResponse,
    ContextPreviewRequest,
    ContextPreviewResponse,
    CreateMarketingQueryResponse,
    DeleteMarketingQueryResponse,
    GenerateSuggestionRequest,
    GenerateSuggestionResponse,
    MarketingHistoryListResponse,
    MarketingQueryDetailResponse,
)
from app.modules.marketing_advisor.application.analyze_assets import AnalyzeMarketingAssetsUseCase
from app.modules.marketing_advisor.application.compliance_export import (
    AcknowledgeComplianceUseCase,
    ExportMarketingMarkdownUseCase,
)
from app.modules.marketing_advisor.application.confirm_context import (
    ConfirmContextSnapshotUseCase,
    ListCompletedFeaturesUseCase,
    PreviewContextSnapshotUseCase,
)
from app.modules.marketing_advisor.application.create_query import (
    CreateMarketingQueryUseCase,
    DeleteMarketingQueryUseCase,
    GetMarketingAssetContentUseCase,
    GetMarketingQueryUseCase,
    ListMarketingHistoryUseCase,
)
from app.modules.marketing_advisor.application.generate_suggestion import (
    GenerateMarketingSuggestionUseCase,
)
from app.modules.marketing_advisor.infrastructure.repositories import SqlAlchemyMarketingRepository
from app.orchestration.marketing_adapters import (
    SqlAlchemyMarketingAuditAdapter,
    SqlAlchemyMarketingBacklogContext,
    SqlAlchemyMarketingInteractionAdapter,
    SqlAlchemyMarketingProjectAccess,
    SqlAlchemyMarketingQuotaAdapter,
)
from app.orchestration.security import get_current_user
from app.shared.application.identity import CurrentUser
from app.shared.infrastructure.clock import SystemClock
from app.shared.infrastructure.database import SqlAlchemyUnitOfWork, get_db_session
from app.shared.infrastructure.id_generator import UuidGenerator

router = APIRouter(prefix="/projects/{project_id}/marketing", tags=["marketing-advisor"])

_clock = SystemClock()
_id_gen = UuidGenerator()
_storage = LocalMarketingStorage()
_signed_urls = HmacMarketingSignedUrlGenerator()
_asset_analyzer = GeminiMarketingAssetAnalyzer()
_suggestion_provider = GeminiMarketingSuggestionProvider()
_reference_search = SafeMarketReferenceSearchAdapter()


def get_marketing_storage() -> LocalMarketingStorage:
    return _storage


def get_marketing_asset_analyzer() -> GeminiMarketingAssetAnalyzer:
    return _asset_analyzer


def get_marketing_suggestion_provider() -> GeminiMarketingSuggestionProvider:
    return _suggestion_provider


def get_marketing_reference_search() -> SafeMarketReferenceSearchAdapter:
    return _reference_search


def _parse_bool(raw: str | bool) -> bool:
    if isinstance(raw, bool):
        return raw
    return raw.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


@router.post(
    "/queries",
    response_model=CreateMarketingQueryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear consulta de marketing con 1-3 adjuntos y brief (HU_DN_11_140)",
)
async def create_marketing_query(
    project_id: str,
    files: list[UploadFile] = File(default=[]),
    brief: str = Form(default=""),
    mode: str = Form(default="IMAGE_ONLY"),
    language: str = Form(default="es"),
    confirmed_sensitive_check: str = Form(default="false"),
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    storage: LocalMarketingStorage = Depends(get_marketing_storage),
) -> CreateMarketingQueryResponse:
    raw_files: list[tuple[str, bytes]] = []
    for f in files:
        raw_files.append((f.filename or "asset", await f.read()))

    uc = CreateMarketingQueryUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
        storage=storage,
        signed_urls=_signed_urls,
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
        video_retention_days=settings.MARKETING_VIDEO_RETENTION_DAYS,
        query_retention_days=settings.MARKETING_QUERY_RETENTION_DAYS,
        signed_url_ttl_seconds=settings.MARKETING_SIGNED_URL_TTL_SECONDS,
    )
    return uc.execute(
        project_id=project_id,
        raw_files=raw_files,
        brief=brief,
        mode=mode,
        language=language,
        confirmed_sensitive_check=_parse_bool(confirmed_sensitive_check),
        actor=actor,
    )


@router.get(
    "/queries",
    response_model=MarketingHistoryListResponse,
    summary="Historial paginado de consultas de marketing del proyecto (HU_DN_11_146)",
)
def list_marketing_history(
    project_id: str,
    author_id: str | None = Query(default=None),
    language: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=20),
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> MarketingHistoryListResponse:
    uc = ListMarketingHistoryUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
    )
    return uc.execute(
        project_id=project_id,
        actor=actor,
        author_id=author_id,
        language=language,
        status=status_filter,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/queries/{query_id}",
    response_model=MarketingQueryDetailResponse,
    summary="Detalle completo de una consulta de marketing (solo lectura)",
)
def get_marketing_query(
    project_id: str,
    query_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> MarketingQueryDetailResponse:
    uc = GetMarketingQueryUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
        signed_urls=_signed_urls,
        signed_url_ttl_seconds=settings.MARKETING_SIGNED_URL_TTL_SECONDS,
    )
    return uc.execute(project_id=project_id, query_id=query_id, actor=actor)


@router.delete(
    "/queries/{query_id}",
    response_model=DeleteMarketingQueryResponse,
    summary="Eliminar consulta de marketing (autor o Admin) (HU_DN_11_146)",
)
def delete_marketing_query(
    project_id: str,
    query_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    storage: LocalMarketingStorage = Depends(get_marketing_storage),
) -> DeleteMarketingQueryResponse:
    uc = DeleteMarketingQueryUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
        storage=storage,
        audit=SqlAlchemyMarketingAuditAdapter(db, id_gen=_id_gen, clock=_clock),
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, query_id=query_id, actor=actor)


@router.get(
    "/assets/{asset_id}/content",
    summary="Servir adjunto privado con firma HMAC (HU_DN_11_140)",
)
def get_marketing_asset_content(
    project_id: str,
    asset_id: str,
    variant: str = Query(default="full"),
    expires: int = Query(...),
    signature: str = Query(...),
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    storage: LocalMarketingStorage = Depends(get_marketing_storage),
) -> RawResponse:
    uc = GetMarketingAssetContentUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
        storage=storage,
        signed_urls=_signed_urls,
    )
    data, mime = uc.execute(
        project_id=project_id,
        asset_id=asset_id,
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


@router.get(
    "/completed-features",
    response_model=CompletedFeatureListResponse,
    summary="Listar funcionalidades terminadas elegibles para contexto (HU_DN_11_141)",
)
def list_completed_features(
    project_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> CompletedFeatureListResponse:
    uc = ListCompletedFeaturesUseCase(
        projects=SqlAlchemyMarketingProjectAccess(db),
        backlog=SqlAlchemyMarketingBacklogContext(db),
    )
    return uc.execute(project_id=project_id, actor=actor)


@router.post(
    "/queries/{query_id}/context/preview",
    response_model=ContextPreviewResponse,
    summary="Vista previa exacta del texto de contexto y conteo de caracteres (HU_DN_11_141)",
)
def preview_context_snapshot(
    project_id: str,
    query_id: str,
    body: ContextPreviewRequest,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ContextPreviewResponse:
    uc = PreviewContextSnapshotUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
        backlog=SqlAlchemyMarketingBacklogContext(db),
    )
    return uc.execute(project_id=project_id, query_id=query_id, cmd=body, actor=actor)


@router.post(
    "/queries/{query_id}/context/confirm",
    response_model=ConfirmContextResponse,
    summary="Confirmar y congelar snapshot inmutable de contexto (HU_DN_11_141)",
)
def confirm_context_snapshot(
    project_id: str,
    query_id: str,
    body: ContextPreviewRequest,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ConfirmContextResponse:
    uc = ConfirmContextSnapshotUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
        backlog=SqlAlchemyMarketingBacklogContext(db),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, query_id=query_id, cmd=body, actor=actor)


@router.post(
    "/queries/{query_id}/analyze-assets",
    response_model=AnalyzeAssetsResponse,
    summary="Analizar adjuntos de imagen/video (mkt-asset-v1) con reuso por hash (HU_DN_11_142)",
)
def analyze_marketing_assets(
    project_id: str,
    query_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    storage: LocalMarketingStorage = Depends(get_marketing_storage),
    analyzer: GeminiMarketingAssetAnalyzer = Depends(get_marketing_asset_analyzer),
) -> AnalyzeAssetsResponse:
    uc = AnalyzeMarketingAssetsUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
        storage=storage,
        analyzer=analyzer,
        quota=SqlAlchemyMarketingQuotaAdapter(db, clock=_clock),
        interactions=SqlAlchemyMarketingInteractionAdapter(db),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, query_id=query_id, actor=actor)


@router.post(
    "/queries/{query_id}/suggest",
    response_model=GenerateSuggestionResponse,
    summary="Generar sugerencia bilingüe + referencias + cumplimiento (HU_DN_11_143..145)",
)
def generate_marketing_suggestion(
    project_id: str,
    query_id: str,
    body: GenerateSuggestionRequest | None = None,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
    suggestion_provider: GeminiMarketingSuggestionProvider = Depends(
        get_marketing_suggestion_provider
    ),
    reference_search: SafeMarketReferenceSearchAdapter = Depends(get_marketing_reference_search),
) -> GenerateSuggestionResponse:
    uc = GenerateMarketingSuggestionUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
        suggestion_provider=suggestion_provider,
        reference_search=reference_search,
        quota=SqlAlchemyMarketingQuotaAdapter(db, clock=_clock),
        interactions=SqlAlchemyMarketingInteractionAdapter(db),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(
        project_id=project_id,
        query_id=query_id,
        cmd=body or GenerateSuggestionRequest(),
        actor=actor,
    )


@router.post(
    "/queries/{query_id}/acknowledge",
    response_model=AcknowledgeComplianceResponse,
    summary="Registrar reconocimiento obligatorio de hallazgos de cumplimiento (HU_DN_11_145)",
)
def acknowledge_compliance(
    project_id: str,
    query_id: str,
    body: AcknowledgeComplianceRequest,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> AcknowledgeComplianceResponse:
    uc = AcknowledgeComplianceUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
        id_gen=_id_gen,
        clock=_clock,
        uow=SqlAlchemyUnitOfWork(db),
    )
    return uc.execute(project_id=project_id, query_id=query_id, cmd=body, actor=actor)


@router.get(
    "/queries/{query_id}/markdown",
    summary="Exportar sugerencia en Markdown con cabecera no verificada (HU_DN_11_145)",
)
def export_marketing_markdown(
    project_id: str,
    query_id: str,
    actor: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> RawResponse:
    uc = ExportMarketingMarkdownUseCase(
        repo=SqlAlchemyMarketingRepository(db),
        projects=SqlAlchemyMarketingProjectAccess(db),
    )
    markdown, filename = uc.execute(project_id=project_id, query_id=query_id, actor=actor)
    return RawResponse(
        content=markdown.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
