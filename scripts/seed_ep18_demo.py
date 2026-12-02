"""Idempotent local test-data seeder for EP-18 Marketing Advisor (HU_DN_11_140..147).

Populates the active development database with:
- 3 completed user stories (all tasks DONE) ready for PROJECT_CONTEXT selection
- 1 in-progress user story with 1 remaining task (move to DONE as developer to test HU_DN_11_147)
- 3 realistic Marketing Advisor queries (ES suggested w/ compliance findings, EN acknowledged,
  and a fresh DRAFT ready for step-by-step testing) plus real PNG/MP4 assets on disk
- 1 unread FEATURE_COMPLETED notification for the project manager linking to `?story=`

Refuses to run when APP_ENV=production.
"""

from __future__ import annotations

import hashlib
import io
import struct
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import settings
from app.modules.ai_metrics.infrastructure.models import AiInteractionModel
from app.modules.auth.infrastructure.models import UserModel
from app.modules.backlog.infrastructure.models import EpicModel, StoryTaskModel, UserStoryModel
from app.modules.marketing_advisor.adapters.local_storage import LocalMarketingStorage
from app.modules.marketing_advisor.infrastructure.models import (
    MarketingAssetAnalysisModel,
    MarketingAssetModel,
    MarketingComplianceAckModel,
    MarketingContextSnapshotModel,
    MarketingQueryModel,
    MarketingSuggestionModel,
)
from app.modules.notifications.infrastructure.models import NotificationModel
from app.modules.projects.infrastructure.models import ProjectMemberModel, ProjectModel
from app.modules.sprints.infrastructure.models import SprintModel
from app.shared.infrastructure import database as db_runtime
from app.shared.infrastructure.database import initialize_database

# Deterministic UUIDs so re-running the script is 100% idempotent
EPIC_ID = "ep180001-0000-4000-8000-000000000001"
SPRINT_ID = "ep180002-0000-4000-8000-000000000001"
STORY_DONE_1 = "ep180003-0000-4000-8000-000000000001"
STORY_DONE_2 = "ep180003-0000-4000-8000-000000000002"
STORY_DONE_3 = "ep180003-0000-4000-8000-000000000003"
STORY_ALMOST = "ep180003-0000-4000-8000-000000000004"

QUERY_ES_SUGGESTED = "ep180010-0000-4000-8000-000000000001"
QUERY_EN_READY = "ep180010-0000-4000-8000-000000000002"
QUERY_ES_DRAFT = "ep180010-0000-4000-8000-000000000003"

ASSET_ES_IMG = "ep180020-0000-4000-8000-000000000001"
ASSET_ES_VID = "ep180020-0000-4000-8000-000000000002"
ASSET_EN_IMG = "ep180020-0000-4000-8000-000000000003"
ASSET_DRAFT_IMG = "ep180020-0000-4000-8000-000000000004"


def _make_banner_png(
    title: str, subtitle: str, accent: tuple[int, int, int]
) -> tuple[bytes, bytes]:
    img = Image.new("RGB", (800, 420), color=(18, 19, 28))
    draw = ImageDraw.Draw(img)
    draw.rectangle([24, 24, 776, 396], outline=accent, width=3)
    draw.rectangle([48, 56, 210, 88], fill=accent)
    draw.text((64, 66), "DASHNODE EP-18", fill=(255, 255, 255))
    draw.text((48, 130), title, fill=(249, 250, 251))
    draw.text((48, 175), subtitle, fill=(156, 163, 175))
    for i, bar_w in enumerate((420, 290, 180)):
        y = 240 + i * 38
        draw.rectangle([48, y, 48 + bar_w, y + 20], fill=accent)

    full_buf = io.BytesIO()
    img.save(full_buf, format="PNG", optimize=True)
    thumb = img.copy()
    thumb.thumbnail((360, 360), Image.Resampling.LANCZOS)
    thumb_buf = io.BytesIO()
    thumb.save(thumb_buf, format="PNG")
    return full_buf.getvalue(), thumb_buf.getvalue()


def _make_sample_mp4(duration_seconds: int = 15) -> bytes:
    ftyp = struct.pack(">I4s4sI", 16, b"ftyp", b"isom", 512)
    mvhd_body = struct.pack(">IIIII", 0, 0, 0, 1000, duration_seconds * 1000) + b"\x00" * 80
    mvhd = struct.pack(">I4s", 8 + len(mvhd_body), b"mvhd") + mvhd_body
    moov = struct.pack(">I4s", 8 + len(mvhd), b"moov") + mvhd
    return ftyp + moov + b"\x00" * 256


def main() -> int:
    if settings.APP_ENV == "production":
        print("Refusing to seed demo data in production.")
        return 1

    initialize_database()
    assert db_runtime.SessionLocal is not None
    session = db_runtime.SessionLocal()
    storage = LocalMarketingStorage(base_dir=settings.MARKETING_STORAGE_DIR)
    now = datetime.now(UTC)

    try:
        admin = session.scalar(select(UserModel).where(UserModel.role == "admin"))
        manager = session.scalar(
            select(UserModel).where(UserModel.role == "manager", UserModel.is_active.is_(True))
        )
        developer = session.scalar(
            select(UserModel).where(UserModel.role == "developer", UserModel.is_active.is_(True))
        )
        project = session.scalar(select(ProjectModel).where(ProjectModel.deleted_at.is_(None)))

        if not (admin and manager and developer and project):
            print("Base seed users or project missing. Run `python -m app.cli.seed` first.")
            return 1

        pid = project.id

        # Ensure manager & developer are active project members
        for uid, role in ((manager.id, "manager"), (developer.id, "developer")):
            exists = session.scalar(
                select(ProjectMemberModel).where(
                    ProjectMemberModel.project_id == pid,
                    ProjectMemberModel.user_id == uid,
                )
            )
            if exists is None:
                session.add(
                    ProjectMemberModel(project_id=pid, user_id=uid, role=role, joined_at=now)
                )

        # 1. Sprint + Epic + Completed & Almost-Completed User Stories
        if session.get(SprintModel, SPRINT_ID) is None:
            session.add(
                SprintModel(
                    id=SPRINT_ID,
                    project_id=pid,
                    name="Sprint 4 — Lanzamiento Comercial",
                    goal="Entregar capacidades clave de trazabilidad e IA listas para campaña",
                    start_date=(now - timedelta(days=14)).date(),
                    end_date=(now - timedelta(days=1)).date(),
                    status="CLOSED",
                    closed_at=now - timedelta(days=1),
                    created_at=now - timedelta(days=15),
                )
            )

        if session.get(EpicModel, EPIC_ID) is None:
            session.add(
                EpicModel(
                    id=EPIC_ID,
                    project_id=pid,
                    name="EP-18 Demo: Capacidades Listas para Mercado",
                    description="Funcionalidades terminadas para pruebas del Asesor de Marketing",
                    color="#3B82F6",
                    sort_order=99,
                    created_by=manager.id,
                    created_at=now - timedelta(days=14),
                    updated_at=now,
                )
            )
        session.flush()

        stories_spec = [
            (
                STORY_DONE_1,
                "Panel ejecutivo de trazabilidad por sprint",
                "gerente de proyecto",
                "visualizar avances y entregas en tiempo real desde un solo tablero",
                "Muestra avance por sprint, tareas completadas y salud del proyecto",
                SPRINT_ID,
                1,
            ),
            (
                STORY_DONE_2,
                "Generación asistida de historias desde mockups UI",
                "líder técnico",
                "acelerar el refinamiento del backlog manteniendo trazabilidad visual",
                "Analiza capturas UI y produce borradores editables con criterios de aceptación",
                SPRINT_ID,
                2,
            ),
            (
                STORY_DONE_3,
                "Alertas en tiempo real de hitos terminados",
                "equipo de producto",
                "coordinar lanzamientos comerciales apenas finaliza una funcionalidad",
                "Notifica a los gerentes del proyecto cuando todas las tareas pasan a DONE",
                SPRINT_ID,
                3,
            ),
            (
                STORY_ALMOST,
                "Exportación automatizada de reportes de campaña",
                "gerente de marketing",
                "compartir propuestas validadas en Markdown con el equipo comercial",
                "Permite exportar propuesta verificada en Markdown bilingüe",
                None,
                4,
            ),
        ]
        for sid, title, role, reason, ac, sp_id, order in stories_spec:
            if session.get(UserStoryModel, sid) is None:
                session.add(
                    UserStoryModel(
                        id=sid,
                        epic_id=EPIC_ID,
                        project_id=pid,
                        title=title,
                        user_role=role,
                        reason=reason,
                        acceptance_criteria=ac,
                        moscow_priority="MUST",
                        sprint_id=sp_id,
                        sort_order=order,
                        created_by=manager.id,
                        created_at=now - timedelta(days=10),
                        updated_at=now - timedelta(days=1),
                    )
                )
        session.flush()

        tasks_spec = [
            (
                "ep18t001-0000-4000-8000-000000000001",
                STORY_DONE_1,
                "Construir KPIs del tablero",
                "DONE",
            ),
            (
                "ep18t001-0000-4000-8000-000000000002",
                STORY_DONE_1,
                "Conectar métricas de sprint",
                "DONE",
            ),
            (
                "ep18t002-0000-4000-8000-000000000001",
                STORY_DONE_2,
                "Pipeline de visión de mockups",
                "DONE",
            ),
            ("ep18t002-0000-4000-8000-000000000002", STORY_DONE_2, "Importador al backlog", "DONE"),
            (
                "ep18t003-0000-4000-8000-000000000001",
                STORY_DONE_3,
                "Bandeja de notificaciones en vivo",
                "DONE",
            ),
            (
                "ep18t004-0000-4000-8000-000000000001",
                STORY_ALMOST,
                "Plantilla Markdown bilingüe",
                "DONE",
            ),
            (
                "ep18t004-0000-4000-8000-000000000002",
                STORY_ALMOST,
                "Validar descarga final (mover a DONE para probar notificación HU_DN_11_147)",
                "IN_PROGRESS",
            ),
        ]
        for tid, sid, name, st in tasks_spec:
            if session.get(StoryTaskModel, tid) is None:
                session.add(
                    StoryTaskModel(
                        id=tid,
                        user_story_id=sid,
                        project_id=pid,
                        name=name,
                        task_type="FEATURE",
                        status=st,
                        assignee_id=developer.id,
                        created_by=manager.id,
                        created_at=now - timedelta(days=7),
                        updated_at=now - timedelta(days=1),
                    )
                )

        # 2. Save real PNG + MP4 files to local storage
        es_img, es_thumb = _make_banner_png(
            "DashNode: Trazabilidad Real por Sprint",
            "Planifica, supervisa entregas y lanza campañas con contexto real",
            (59, 130, 246),
        )
        en_img, en_thumb = _make_banner_png(
            "DashNode: Ship Software with Clarity",
            "Unified sprint tracking, mockups-to-stories AI, and team alignment",
            (139, 92, 246),
        )
        draft_img, draft_thumb = _make_banner_png(
            "Nueva Funcionalidad: Alertas en Vivo",
            "Borrador listo para confirmar contexto y generar campaña",
            (16, 185, 129),
        )
        es_vid = _make_sample_mp4(15)

        asset_files = [
            (f"{pid}/{QUERY_ES_SUGGESTED}/{ASSET_ES_IMG}.png", es_img),
            (f"{pid}/{QUERY_ES_SUGGESTED}/{ASSET_ES_IMG}_thumb.png", es_thumb),
            (f"{pid}/{QUERY_ES_SUGGESTED}/{ASSET_ES_VID}.mp4", es_vid),
            (f"{pid}/{QUERY_EN_READY}/{ASSET_EN_IMG}.png", en_img),
            (f"{pid}/{QUERY_EN_READY}/{ASSET_EN_IMG}_thumb.png", en_thumb),
            (f"{pid}/{QUERY_ES_DRAFT}/{ASSET_DRAFT_IMG}.png", draft_img),
            (f"{pid}/{QUERY_ES_DRAFT}/{ASSET_DRAFT_IMG}_thumb.png", draft_thumb),
        ]
        for key, raw in asset_files:
            storage.save_bytes(key, raw)

        # 3. Query 1: Spanish PROJECT_CONTEXT SUGGESTED (pending compliance ack w/ findings)
        if session.get(MarketingQueryModel, QUERY_ES_SUGGESTED) is None:
            session.add(
                MarketingQueryModel(
                    id=QUERY_ES_SUGGESTED,
                    project_id=pid,
                    created_by=manager.id,
                    mode="PROJECT_CONTEXT",
                    language="es",
                    brief=(
                        "Campaña de lanzamiento B2B para líderes técnicos y gerentes de ingeniería "
                        "destacando el panel de trazabilidad en tiempo real y el flujo de diseño "
                        "a historias de usuario en DashNode."
                    ),
                    brief_pii_redacted=False,
                    confirmed_sensitive_check=True,
                    status="SUGGESTED",
                    created_at=now - timedelta(hours=4),
                    updated_at=now - timedelta(hours=3),
                    expires_at=now + timedelta(days=365),
                )
            )
            session.flush()
            session.add_all(
                [
                    MarketingAssetModel(
                        id=ASSET_ES_IMG,
                        query_id=QUERY_ES_SUGGESTED,
                        project_id=pid,
                        seq=1,
                        asset_kind="IMAGE",
                        filename="dashnode-launch-banner.png",
                        storage_key=f"{pid}/{QUERY_ES_SUGGESTED}/{ASSET_ES_IMG}.png",
                        thumb_key=f"{pid}/{QUERY_ES_SUGGESTED}/{ASSET_ES_IMG}_thumb.png",
                        mime_type="image/png",
                        size_bytes=len(es_img),
                        sha256=hashlib.sha256(es_img).hexdigest(),
                        width=800,
                        height=420,
                        frame_count=1,
                        created_at=now - timedelta(hours=4),
                        expires_at=now + timedelta(days=365),
                    ),
                    MarketingAssetModel(
                        id=ASSET_ES_VID,
                        query_id=QUERY_ES_SUGGESTED,
                        project_id=pid,
                        seq=2,
                        asset_kind="VIDEO",
                        filename="dashnode-demo-clip.mp4",
                        storage_key=f"{pid}/{QUERY_ES_SUGGESTED}/{ASSET_ES_VID}.mp4",
                        thumb_key=None,
                        mime_type="video/mp4",
                        size_bytes=len(es_vid),
                        sha256=hashlib.sha256(es_vid).hexdigest(),
                        duration_seconds=15.0,
                        frame_count=15,
                        created_at=now - timedelta(hours=4),
                        expires_at=now + timedelta(days=90),
                    ),
                ]
            )
            ctx_text = (
                "1. Panel ejecutivo de trazabilidad por sprint\n"
                "   Como gerente de proyecto, quiero visualizar avances y entregas en tiempo real.\n"
                "2. Generación asistida de historias desde mockups UI\n"
                "   Como líder técnico, quiero acelerar el refinamiento del backlog."
            )
            session.add(
                MarketingContextSnapshotModel(
                    id="ep180030-0000-4000-8000-000000000001",
                    query_id=QUERY_ES_SUGGESTED,
                    project_id=pid,
                    story_ids=[STORY_DONE_1, STORY_DONE_2],
                    rendered_text=ctx_text,
                    char_count=len(ctx_text),
                    pii_redacted=False,
                    confirmed_by=manager.id,
                    confirmed_at=now - timedelta(hours=3, minutes=50),
                )
            )
            session.flush()
            session.add_all(
                [
                    MarketingAssetAnalysisModel(
                        id="ep180040-0000-4000-8000-000000000001",
                        query_id=QUERY_ES_SUGGESTED,
                        asset_id=ASSET_ES_IMG,
                        project_id=pid,
                        asset_sha256=hashlib.sha256(es_img).hexdigest(),
                        prompt_version="mkt-asset-v1",
                        reused=False,
                        injection_flagged=False,
                        result={
                            "analyzable": True,
                            "description": "Banner oscuro con acentos azules y barras de progreso.",
                            "implicit_message": "Visibilidad ejecutiva y control ágil de entregas.",
                            "tone": "técnico, sobrio y confiable",
                            "apparent_audience": {
                                "description": "Gerentes de proyecto y líderes de ingeniería",
                                "is_hypothesis": True,
                            },
                            "visible_text": ["DASHNODE EP-18", "Trazabilidad Real por Sprint"],
                            "quality_observations": ["Contraste alto y lectura directa."],
                            "frame_references": [],
                        },
                        model_id="gemini-3.1-flash-lite",
                        input_tokens=260,
                        output_tokens=145,
                        latency_ms=410,
                        created_at=now - timedelta(hours=3, minutes=40),
                    ),
                    MarketingAssetAnalysisModel(
                        id="ep180040-0000-4000-8000-000000000002",
                        query_id=QUERY_ES_SUGGESTED,
                        asset_id=ASSET_ES_VID,
                        project_id=pid,
                        asset_sha256=hashlib.sha256(es_vid).hexdigest(),
                        prompt_version="mkt-asset-v1",
                        reused=False,
                        injection_flagged=False,
                        result={
                            "analyzable": True,
                            "description": "Clip demostrativo de 15 s mostrando tablero de sprint.",
                            "implicit_message": "Seguimiento ágil sin fricción operativa.",
                            "tone": "dinámico y demostrativo",
                            "apparent_audience": {
                                "description": "Equipos de desarrollo y product owners",
                                "is_hypothesis": True,
                            },
                            "visible_text": ["DashNode"],
                            "quality_observations": ["Duración óptima para formato corto."],
                            "frame_references": [
                                {"second": 0, "note": "Apertura con tablero oscuro de sprint."},
                                {"second": 5, "note": "Transición a historias generadas con IA."},
                                {"second": 12, "note": "Cierre con llamado a la acción."},
                            ],
                        },
                        model_id="gemini-3.1-flash-lite",
                        input_tokens=340,
                        output_tokens=170,
                        latency_ms=620,
                        created_at=now - timedelta(hours=3, minutes=39),
                    ),
                ]
            )
            int_es_id = "ep180050-0000-4000-8000-000000000001"
            session.add(
                AiInteractionModel(
                    id=int_es_id,
                    user_id=manager.id,
                    project_id=pid,
                    source="MARKETING_QUERY",
                    status="SUCCESS",
                    request_text="EP-18 demo Spanish campaign suggestion",
                    response_text="mkt-suggestion-v1",
                    model_id="gemini-3.1-flash-lite",
                    input_tokens=510,
                    output_tokens=430,
                    total_latency_ms=890,
                    audio_duration_ms=0,
                    counts_as_usage=True,
                    created_at=now - timedelta(hours=3, minutes=30),
                    completed_at=now - timedelta(hours=3, minutes=29),
                    expires_at=now + timedelta(days=730),
                )
            )
            session.flush()
            session.add(
                MarketingSuggestionModel(
                    id="ep180060-0000-4000-8000-000000000001",
                    query_id=QUERY_ES_SUGGESTED,
                    project_id=pid,
                    language="es",
                    prompt_version="mkt-suggestion-v1",
                    content={
                        "language": "es",
                        "summary": (
                            "Propuesta de campaña B2B basada en el panel de trazabilidad por "
                            "sprint y la generación asistida desde mockups para equipos de "
                            "ingeniería que buscan visibilidad clara en cada entrega."
                        ),
                        "value_proposition": {
                            "central_statement": (
                                "Unifica planificación, trazabilidad de sprint y documentación "
                                "técnica desde una misma plataforma."
                            ),
                            "arguments": [
                                {
                                    "text": "Panel ejecutivo de trazabilidad por sprint verificado.",
                                    "status": "verified",
                                },
                                {
                                    "text": "Generación asistida de historias desde mockups UI.",
                                    "status": "verified",
                                },
                                {
                                    "text": "Narrativa visual oscura lista para formatos cortos B2B.",
                                    "status": "hypothesis",
                                },
                            ],
                        },
                        "audiences": [
                            {
                                "segment": "Gerentes de proyecto y líderes de ingeniería",
                                "rationale": "Evalúan visibilidad real de avances por sprint.",
                                "is_hypothesis": True,
                            },
                            {
                                "segment": "Product Owners y equipos ágiles",
                                "rationale": "Buscan reducir fricción al transformar mockups.",
                                "is_hypothesis": True,
                            },
                        ],
                        "channels": [
                            {
                                "channel": "LinkedIn",
                                "rationale": "Alcance B2B directo.",
                                "share_percent": 50,
                            },
                            {
                                "channel": "YouTube Shorts",
                                "rationale": "Recorridos de 15 s.",
                                "share_percent": 30,
                            },
                            {
                                "channel": "Correo informativo",
                                "rationale": "Novedades a leads.",
                                "share_percent": 20,
                            },
                        ],
                        "channel_messages": [
                            {
                                "channel": "LinkedIn",
                                "headline": "Visibilidad real para cada sprint de tu equipo",
                                "body": (
                                    "Centraliza trazabilidad y convierte mockups en historias "
                                    "estructuradas sin salir del espacio del proyecto."
                                ),
                                "cta": "Conoce el flujo",
                            },
                            {
                                "channel": "YouTube Shorts",
                                "headline": "De mockup a backlog en minutos",
                                "body": "Recorrido breve por las capacidades reales de DashNode.",
                                "cta": "Ver demo",
                            },
                        ],
                        "creative_pieces": [
                            {
                                "format": "Video demostrativo vertical",
                                "max_duration_seconds": 30,
                                "scenes_or_content": "Reto de visibilidad, tablero real y CTA.",
                                "on_screen_text": "Trazabilidad clara en cada sprint",
                            },
                            {
                                "format": "Carrusel estático (4 láminas)",
                                "max_duration_seconds": None,
                                "scenes_or_content": "Problema, captura de tablero, mockups IA, cierre.",
                                "on_screen_text": "Planifica y entrega con evidencia",
                            },
                        ],
                        "relative_calendar": [
                            {
                                "phase": "Expectativa",
                                "offset": "T-14 días",
                                "activities": ["Publicar carrusel adelanto"],
                            },
                            {
                                "phase": "Lanzamiento",
                                "offset": "T0",
                                "activities": ["Publicar video en LinkedIn", "Enviar correo"],
                            },
                            {
                                "phase": "Seguimiento",
                                "offset": "T+30 días",
                                "activities": ["Evaluar CTR frente a línea base"],
                            },
                        ],
                        "kpis": [
                            {
                                "metric": "Tasa de clics (CTR)",
                                "definition": "Clics sobre impresiones totales por canal.",
                                "measurement_method": "Enlaces UTM en analítica web.",
                                "baseline": "línea base a medir",
                            },
                            {
                                "metric": "Activación de demo",
                                "definition": "Visitantes que solicitan recorrido guiado.",
                                "measurement_method": "Embudo UTM por campaña.",
                                "baseline": "línea base a medir",
                            },
                        ],
                        "risks": [
                            "Confirmar que las capturas reflejen la versión desplegada.",
                            "Revisar límites de caracteres por plataforma antes de pautar.",
                        ],
                    },
                    references=[
                        {
                            "title": "B2B SaaS Launch Messaging Playbook",
                            "url": "https://www.linkedin.com/business/marketing/blog",
                            "source": "LinkedIn Marketing Blog",
                            "published_at": "2026-02",
                            "summary": "Buenas prácticas para destacar capacidades verificables en B2B.",
                            "section": "mensajes_por_canal",
                        }
                    ],
                    references_requested=True,
                    references_status="FOUND",
                    compliance_findings=[
                        {
                            "severity": "HIGH",
                            "section": "mensajes_por_canal",
                            "excerpt": "Ejemplo de revisión previa: evitar promesas absolutas sin fuente.",
                            "rule_code": "GUARANTEE_OR_SUPERLATIVE",
                            "rule_label": "Garantía o superlativo sin fuente (Severidad Alta)",
                        },
                        {
                            "severity": "MEDIUM",
                            "section": "kpis",
                            "excerpt": "Confirmar atribución UTM antes de reportar variaciones.",
                            "rule_code": "UNSOURCED_FIGURE",
                            "rule_label": "Cifra sin fuente verificable (Severidad Media)",
                        },
                    ],
                    compliance_rules_version="mkt-compliance-v1",
                    high_severity_count=1,
                    model_id="gemini-3.1-flash-lite",
                    input_tokens=510,
                    output_tokens=430,
                    latency_ms=890,
                    interaction_id=int_es_id,
                    created_at=now - timedelta(hours=3, minutes=29),
                )
            )

        # 4. Query 2: English IMAGE_ONLY SUGGESTED + already acknowledged (ready to copy/download)
        if session.get(MarketingQueryModel, QUERY_EN_READY) is None:
            session.add(
                MarketingQueryModel(
                    id=QUERY_EN_READY,
                    project_id=pid,
                    created_by=manager.id,
                    mode="IMAGE_ONLY",
                    language="en",
                    brief=(
                        "English B2B awareness campaign for software engineering leads focusing on "
                        "sprint clarity and structured agile workflows shown in the hero banner."
                    ),
                    brief_pii_redacted=False,
                    confirmed_sensitive_check=True,
                    status="SUGGESTED",
                    created_at=now - timedelta(days=1),
                    updated_at=now - timedelta(hours=20),
                    expires_at=now + timedelta(days=364),
                )
            )
            session.flush()
            session.add(
                MarketingAssetModel(
                    id=ASSET_EN_IMG,
                    query_id=QUERY_EN_READY,
                    project_id=pid,
                    seq=1,
                    asset_kind="IMAGE",
                    filename="dashnode-en-campaign.png",
                    storage_key=f"{pid}/{QUERY_EN_READY}/{ASSET_EN_IMG}.png",
                    thumb_key=f"{pid}/{QUERY_EN_READY}/{ASSET_EN_IMG}_thumb.png",
                    mime_type="image/png",
                    size_bytes=len(en_img),
                    sha256=hashlib.sha256(en_img).hexdigest(),
                    width=800,
                    height=420,
                    frame_count=1,
                    created_at=now - timedelta(days=1),
                    expires_at=now + timedelta(days=364),
                )
            )
            session.flush()
            sugg_en_id = "ep180060-0000-4000-8000-000000000002"
            session.add(
                MarketingSuggestionModel(
                    id=sugg_en_id,
                    query_id=QUERY_EN_READY,
                    project_id=pid,
                    language="en",
                    prompt_version="mkt-suggestion-v1",
                    content={
                        "language": "en",
                        "summary": (
                            "Focused English B2B campaign highlighting unified sprint visibility "
                            "and engineering alignment across LinkedIn and newsletter channels."
                        ),
                        "value_proposition": {
                            "central_statement": "Ship software with clear cross-team visibility.",
                            "arguments": [
                                {
                                    "text": "Aligned with the dark-mode product visual.",
                                    "status": "hypothesis",
                                },
                                {
                                    "text": "Concise narrative for technical decision-makers.",
                                    "status": "hypothesis",
                                },
                            ],
                        },
                        "audiences": [
                            {
                                "segment": "Engineering Managers",
                                "rationale": "Evaluating sprint traceability platforms.",
                                "is_hypothesis": True,
                            }
                        ],
                        "channels": [
                            {
                                "channel": "LinkedIn",
                                "rationale": "Primary B2B audience.",
                                "share_percent": 65,
                            },
                            {
                                "channel": "Newsletter",
                                "rationale": "Direct product updates.",
                                "share_percent": 35,
                            },
                        ],
                        "channel_messages": [
                            {
                                "channel": "LinkedIn",
                                "headline": "Bring clarity to every sprint delivery",
                                "body": "Keep backlog, sprints, and docs aligned in one workspace.",
                                "cta": "Explore workflow",
                            }
                        ],
                        "creative_pieces": [
                            {
                                "format": "Static hero card",
                                "max_duration_seconds": None,
                                "scenes_or_content": "Interface highlight with clear value headline.",
                                "on_screen_text": "Ship Software with Clarity",
                            }
                        ],
                        "relative_calendar": [
                            {
                                "phase": "Launch",
                                "offset": "T0",
                                "activities": ["Publish LinkedIn campaign"],
                            },
                            {
                                "phase": "Review",
                                "offset": "T+30 days",
                                "activities": ["Review CTR vs baseline"],
                            },
                        ],
                        "kpis": [
                            {
                                "metric": "Click-through rate (CTR)",
                                "definition": "Clicks divided by total impressions.",
                                "measurement_method": "UTM analytics.",
                                "baseline": "baseline to measure",
                            }
                        ],
                        "risks": ["Verify platform character limits prior to scheduling."],
                    },
                    references=[],
                    references_requested=False,
                    references_status="NOT_REQUESTED",
                    compliance_findings=[],
                    compliance_rules_version="mkt-compliance-v1",
                    high_severity_count=0,
                    model_id="gemini-3.1-flash-lite",
                    input_tokens=390,
                    output_tokens=310,
                    latency_ms=710,
                    interaction_id=None,
                    created_at=now - timedelta(hours=22),
                )
            )
            session.flush()
            session.add(
                MarketingComplianceAckModel(
                    id="ep180070-0000-4000-8000-000000000001",
                    query_id=QUERY_EN_READY,
                    suggestion_id=sugg_en_id,
                    user_id=manager.id,
                    rules_version="mkt-compliance-v1",
                    had_high_severity=False,
                    acknowledged_at=now - timedelta(hours=20),
                )
            )

        # 5. Query 3: Fresh DRAFT by developer (ready for interactive step-by-step walkthrough)
        if session.get(MarketingQueryModel, QUERY_ES_DRAFT) is None:
            session.add(
                MarketingQueryModel(
                    id=QUERY_ES_DRAFT,
                    project_id=pid,
                    created_by=developer.id,
                    mode="PROJECT_CONTEXT",
                    language="es",
                    brief=(
                        "Borrador interactivo listo para seleccionar funcionalidades terminadas, "
                        "confirmar el snapshot inmutable, analizar la pieza visual y generar la "
                        "sugerencia en vivo."
                    ),
                    brief_pii_redacted=False,
                    confirmed_sensitive_check=True,
                    status="DRAFT",
                    created_at=now - timedelta(minutes=30),
                    updated_at=now - timedelta(minutes=30),
                    expires_at=now + timedelta(days=365),
                )
            )
            session.flush()
            session.add(
                MarketingAssetModel(
                    id=ASSET_DRAFT_IMG,
                    query_id=QUERY_ES_DRAFT,
                    project_id=pid,
                    seq=1,
                    asset_kind="IMAGE",
                    filename="dashnode-draft-alertas.png",
                    storage_key=f"{pid}/{QUERY_ES_DRAFT}/{ASSET_DRAFT_IMG}.png",
                    thumb_key=f"{pid}/{QUERY_ES_DRAFT}/{ASSET_DRAFT_IMG}_thumb.png",
                    mime_type="image/png",
                    size_bytes=len(draft_img),
                    sha256=hashlib.sha256(draft_img).hexdigest(),
                    width=800,
                    height=420,
                    frame_count=1,
                    created_at=now - timedelta(minutes=30),
                    expires_at=now + timedelta(days=365),
                )
            )

        # 6. Pre-seeded FEATURE_COMPLETED notification for manager (HU_DN_11_147 deep-link)
        notif_event_key = f"FEATURE_COMPLETED:{STORY_DONE_1}:seed-demo"
        existing_notif = session.scalar(
            select(NotificationModel).where(
                NotificationModel.event_key == notif_event_key,
                NotificationModel.recipient_id == manager.id,
            )
        )
        if existing_notif is None:
            session.add(
                NotificationModel(
                    id="ep180080-0000-4000-8000-000000000001",
                    recipient_id=manager.id,
                    actor_id=developer.id,
                    type="FEATURE_COMPLETED",
                    event_key=notif_event_key,
                    project_id=pid,
                    entity_type="user_story",
                    entity_id=STORY_DONE_1,
                    title="Funcionalidad terminada",
                    message=(
                        f"“Panel ejecutivo de trazabilidad por sprint” quedó terminada en "
                        f"{project.name}. Puede planear su campaña."
                    ),
                    created_at=now - timedelta(minutes=15),
                    read_at=None,
                    expires_at=now + timedelta(days=180),
                )
            )

        session.commit()
        print("EP-18 demo test data seeded successfully!")
        print(f"  Project : {project.name} ({pid})")
        print(f"  Users   : admin={admin.email}, manager={manager.email}, dev={developer.email}")
        print("  Stories : 3 completed (DONE) + 1 almost-done (1 task IN_PROGRESS for HU 147)")
        print("  Queries : 3 marketing queries (ES suggested, EN acknowledged, ES draft)")
        print("  Notif   : 1 unread FEATURE_COMPLETED notification for manager")
        return 0
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
