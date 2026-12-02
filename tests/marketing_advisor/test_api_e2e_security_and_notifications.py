"""EP-18 Full-Stack Backend E2E, Security, Quotas, Retention, and HU_DN_11_147 Tests."""

from __future__ import annotations

import io
import logging
import struct
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.modules.ai_metrics.infrastructure.models import AiInteractionModel
from app.modules.auth.infrastructure.models import UserModel
from app.modules.backlog.infrastructure.models import EpicModel, StoryTaskModel, UserStoryModel
from app.modules.marketing_advisor.adapters.local_storage import LocalMarketingStorage
from app.modules.marketing_advisor.application.create_query import PurgeExpiredMarketingDataUseCase
from app.modules.marketing_advisor.infrastructure.models import (
    MarketingAssetModel,
    MarketingQueryModel,
)
from app.modules.marketing_advisor.infrastructure.repositories import SqlAlchemyMarketingRepository
from app.modules.notifications.infrastructure.models import NotificationModel
from app.modules.projects.infrastructure.models import (
    AuditLogModel,
    ProjectMemberModel,
    ProjectModel,
)
from app.orchestration.notification_adapters import SqlAlchemyDomainNotificationBridge
from app.shared.infrastructure.clock import SystemClock
from app.shared.infrastructure.database import SqlAlchemyUnitOfWork
from app.shared.infrastructure.hasher import Argon2PasswordHasher

_hasher = Argon2PasswordHasher()
_PASSWORD = "MarketingTest!2026"


def _png_bytes(color: tuple[int, int, int] = (24, 36, 68), size: int = 40) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (size, size), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _mp4_bytes(duration_seconds: int = 12) -> bytes:
    ftyp = struct.pack(">I4s4sI", 16, b"ftyp", b"isom", 512)
    mvhd_body = struct.pack(">IIIII", 0, 0, 0, 1000, duration_seconds * 1000) + b"\x00" * 80
    mvhd = struct.pack(">I4s", 8 + len(mvhd_body), b"mvhd") + mvhd_body
    moov = struct.pack(">I4s", 8 + len(mvhd), b"moov") + mvhd
    return ftyp + moov + b"\x00" * 64


def _seed_workspace(session: Session) -> dict[str, str]:
    now = datetime.now(UTC)
    pwd_hash = _hasher.hash(_PASSWORD)

    admin = UserModel(
        id="u-mkt-admin",
        name="Admin MKT",
        email="admin.mkt@dashnode.test",
        hashed_password=pwd_hash,
        role="admin",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    manager = UserModel(
        id="u-mkt-mgr",
        name="Gerente MKT",
        email="manager.mkt@dashnode.test",
        hashed_password=pwd_hash,
        role="manager",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    dev1 = UserModel(
        id="u-mkt-dev1",
        name="Dev Uno",
        email="dev1.mkt@dashnode.test",
        hashed_password=pwd_hash,
        role="developer",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    dev2 = UserModel(
        id="u-mkt-dev2",
        name="Dev Dos",
        email="dev2.mkt@dashnode.test",
        hashed_password=pwd_hash,
        role="developer",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    outsider = UserModel(
        id="u-mkt-out",
        name="Externo MKT",
        email="outsider.mkt@dashnode.test",
        hashed_password=pwd_hash,
        role="developer",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    session.add_all([admin, manager, dev1, dev2, outsider])
    session.flush()

    proj1 = ProjectModel(
        id="proj-mkt-1",
        name="DashNode Analytics",
        description="Proyecto principal de marketing",
        status="activo",
        owner_id=admin.id,
        manager_id=manager.id,
        created_at=now,
        updated_at=now,
    )
    proj2 = ProjectModel(
        id="proj-mkt-2",
        name="Otro Proyecto Privado",
        description="Proyecto aislado",
        status="activo",
        owner_id=admin.id,
        manager_id=outsider.id,
        created_at=now,
        updated_at=now,
    )
    session.add_all([proj1, proj2])
    session.flush()

    session.add_all(
        [
            ProjectMemberModel(
                project_id=proj1.id, user_id=manager.id, role="manager", joined_at=now
            ),
            ProjectMemberModel(
                project_id=proj1.id, user_id=dev1.id, role="developer", joined_at=now
            ),
            ProjectMemberModel(
                project_id=proj1.id, user_id=dev2.id, role="developer", joined_at=now
            ),
            ProjectMemberModel(
                project_id=proj2.id, user_id=outsider.id, role="manager", joined_at=now
            ),
        ]
    )

    epic = EpicModel(
        id="epic-mkt-1",
        project_id=proj1.id,
        name="Lanzamiento Q4",
        description="Funcionalidades listas para mercado",
        sort_order=1,
        created_by=manager.id,
        created_at=now,
        updated_at=now,
    )
    session.add(epic)
    session.flush()

    done_story = UserStoryModel(
        id="story-done-1",
        project_id=proj1.id,
        epic_id=epic.id,
        title="Panel de trazabilidad en tiempo real",
        user_role="gerente de proyecto",
        reason="visualizar entregas sin salir del tablero",
        acceptance_criteria="Muestra progreso consolidado por sprint",
        moscow_priority="MUST",
        sort_order=1,
        created_by=manager.id,
        created_at=now,
        updated_at=now,
    )
    wip_story = UserStoryModel(
        id="story-wip-1",
        project_id=proj1.id,
        epic_id=epic.id,
        title="Integración pendiente en progreso",
        user_role="desarrollador",
        reason="automatizar alertas",
        acceptance_criteria="Aún no terminada",
        moscow_priority="SHOULD",
        sort_order=2,
        created_by=manager.id,
        created_at=now,
        updated_at=now,
    )
    session.add_all([done_story, wip_story])
    session.flush()

    session.add_all(
        [
            StoryTaskModel(
                id="task-done-1",
                project_id=proj1.id,
                user_story_id=done_story.id,
                name="Implementar vista consolidada",
                task_type="FEATURE",
                status="DONE",
                assignee_id=dev1.id,
                created_by=manager.id,
                created_at=now,
                updated_at=now,
            ),
            StoryTaskModel(
                id="task-wip-1",
                project_id=proj1.id,
                user_story_id=wip_story.id,
                name="Cerrar webhook interno",
                task_type="FEATURE",
                status="IN_PROGRESS",
                assignee_id=dev1.id,
                created_by=manager.id,
                created_at=now,
                updated_at=now,
            ),
        ]
    )
    session.commit()
    return {
        "project_id": proj1.id,
        "other_project_id": proj2.id,
        "done_story_id": done_story.id,
        "wip_story_id": wip_story.id,
        "wip_task_id": "task-wip-1",
        "manager_id": manager.id,
        "dev1_id": dev1.id,
        "dev2_id": dev2.id,
        "admin_id": admin.id,
    }


def _login(client: TestClient, email: str) -> None:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": _PASSWORD})
    assert res.status_code == 200, res.text


def test_full_e2e_flow_hu140_to_hu146_context_bilingual_compliance_export_and_delete(
    client: TestClient,
    db_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "MARKETING_STORAGE_DIR", str(tmp_path / "mkt_store"))
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    with factory() as session:
        ids = _seed_workspace(session)

    pid = ids["project_id"]
    _login(client, "dev1.mkt@dashnode.test")

    # 1) HU_DN_11_140 validation: sensitive checkbox mandatory
    bad = client.post(
        f"/api/v1/projects/{pid}/marketing/queries",
        data={
            "mode": "PROJECT_CONTEXT",
            "language": "es",
            "brief": "Lanzamiento B2B para equipos técnicos de ingeniería de software.",
            "confirmed_sensitive_check": "false",
        },
        files=[("files", ("banner.png", _png_bytes(), "image/png"))],
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "SENSITIVE_CHECK_REQUIRED"

    # 2) Create query with PII in brief + 1 image + 1 video
    create_res = client.post(
        f"/api/v1/projects/{pid}/marketing/queries",
        data={
            "mode": "PROJECT_CONTEXT",
            "language": "en",
            "brief": (
                "Launch campaign for engineering managers showcasing live sprint tracking. "
                "Contact owner@client.com before publishing."
            ),
            "confirmed_sensitive_check": "true",
        },
        files=[
            ("files", ("hero.png", _png_bytes((20, 40, 80)), "image/png")),
            ("files", ("walkthrough.mp4", _mp4_bytes(14), "video/mp4")),
        ],
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    query_id = created["query_id"]
    assert created["brief_pii_redacted"] is True
    assert "owner@client.com" not in created["brief"]
    assert len(created["assets"]) == 2
    assert created["assets"][0]["asset_kind"] == "IMAGE"
    assert created["assets"][1]["asset_kind"] == "VIDEO"
    assert created["assets"][1]["frame_count"] == 14

    # Signed URL works for project member, rejects tampered signature, and rejects outsider (IDOR)
    signed_url = created["assets"][0]["signed_url"]
    img_ok = client.get(signed_url)
    assert img_ok.status_code == 200
    assert img_ok.headers["content-type"].startswith("image/png")

    tampered = client.get(signed_url + "tamper")
    assert tampered.status_code == 403

    # 3) HU_DN_11_141: Only completed stories listed; preview + immutable confirmation
    comp = client.get(f"/api/v1/projects/{pid}/marketing/completed-features")
    assert comp.status_code == 200
    comp_items = comp.json()["items"]
    assert [i["story_id"] for i in comp_items] == [ids["done_story_id"]]

    # Attempting to generate suggestion before confirming context -> 409
    no_ctx = client.post(
        f"/api/v1/projects/{pid}/marketing/queries/{query_id}/suggest",
        json={"language": "en", "include_references": False},
    )
    assert no_ctx.status_code == 409
    assert no_ctx.json()["error"]["code"] == "CONTEXT_CONFIRMATION_REQUIRED"

    # Preview context
    prev = client.post(
        f"/api/v1/projects/{pid}/marketing/queries/{query_id}/context/preview",
        json={"story_ids": [ids["done_story_id"]]},
    )
    assert prev.status_code == 200
    assert "Panel de trazabilidad" in prev.json()["rendered_text"]

    # Attempting to include WIP story fails validation
    bad_story = client.post(
        f"/api/v1/projects/{pid}/marketing/queries/{query_id}/context/confirm",
        json={"story_ids": [ids["wip_story_id"]]},
    )
    assert bad_story.status_code in (400, 422)

    # Confirm immutable snapshot
    conf = client.post(
        f"/api/v1/projects/{pid}/marketing/queries/{query_id}/context/confirm",
        json={"story_ids": [ids["done_story_id"]]},
    )
    assert conf.status_code in (200, 201)
    # Re-confirming must fail (immutable!)
    reconf = client.post(
        f"/api/v1/projects/{pid}/marketing/queries/{query_id}/context/confirm",
        json={"story_ids": [ids["done_story_id"]]},
    )
    assert reconf.status_code == 409

    # 4) HU_DN_11_142: Analyze assets
    an_res = client.post(f"/api/v1/projects/{pid}/marketing/queries/{query_id}/analyze-assets")
    assert an_res.status_code == 200, an_res.text
    an_data = an_res.json()
    assert len(an_data["analyses"]) == 2
    assert an_data["analyses"][0]["reused"] is False

    # Hash reuse (MKT-13): second query with same image reuses analysis
    q2_res = client.post(
        f"/api/v1/projects/{pid}/marketing/queries",
        data={
            "mode": "IMAGE_ONLY",
            "language": "es",
            "brief": "Segunda consulta rápida usando exactamente la misma imagen visual.",
            "confirmed_sensitive_check": "true",
        },
        files=[("files", ("hero_copy.png", _png_bytes((20, 40, 80)), "image/png"))],
    )
    assert q2_res.status_code == 201
    q2_id = q2_res.json()["query_id"]
    an2 = client.post(f"/api/v1/projects/{pid}/marketing/queries/{q2_id}/analyze-assets")
    assert an2.status_code == 200
    assert an2.json()["analyses"][0]["reused"] is True

    # 5) HU_DN_11_143 & 144: Generate bilingual suggestion (EN) with references requested
    sugg_res = client.post(
        f"/api/v1/projects/{pid}/marketing/queries/{query_id}/suggest",
        json={"language": "en", "include_references": True},
    )
    assert sugg_res.status_code == 200, sugg_res.text
    sugg_data = sugg_res.json()["suggestion"]
    assert sugg_data["language"] == "en"
    assert sum(c["share_percent"] for c in sugg_data["content"]["channels"]) == 100
    assert sugg_data["references_requested"] is True
    assert sugg_data["references_status"] in ("FOUND", "UNAVAILABLE", "EMPTY")

    # Verify fail-closed EP-13 ai_interactions row with source=MARKETING_QUERY
    with factory() as session:
        interaction = session.scalar(
            select(AiInteractionModel).where(AiInteractionModel.source == "MARKETING_QUERY")
        )
        assert interaction is not None
        assert interaction.status == "SUCCESS"
        assert interaction.project_id == pid

    # 6) HU_DN_11_145: Export BEFORE compliance ack -> 409; Ack -> Export Markdown succeeds
    exp_blocked = client.get(f"/api/v1/projects/{pid}/marketing/queries/{query_id}/markdown")
    assert exp_blocked.status_code == 409

    ack_res = client.post(
        f"/api/v1/projects/{pid}/marketing/queries/{query_id}/acknowledge",
        json={"confirmed": True},
    )
    assert ack_res.status_code in (200, 201)

    exp_ok = client.get(f"/api/v1/projects/{pid}/marketing/queries/{query_id}/markdown")
    assert exp_ok.status_code == 200
    assert "text/markdown" in exp_ok.headers["content-type"]
    assert "## Summary" in exp_ok.text
    assert "## Risks & Compliance" in exp_ok.text

    # 7) HU_DN_11_146: History pagination + filters + RBAC delete + contentless audit
    hist = client.get(f"/api/v1/projects/{pid}/marketing/queries?language=en&page=1&page_size=20")
    assert hist.status_code == 200
    assert hist.json()["total"] == 1
    assert hist.json()["items"][0]["id"] == query_id

    # Another developer cannot delete dev1's query (403)
    _login(client, "dev2.mkt@dashnode.test")
    del_forbidden = client.delete(f"/api/v1/projects/{pid}/marketing/queries/{query_id}")
    assert del_forbidden.status_code == 403

    # Cross-project outsider cannot read query (IDOR -> 403)
    _login(client, "outsider.mkt@dashnode.test")
    idor = client.get(f"/api/v1/projects/{pid}/marketing/queries/{query_id}")
    assert idor.status_code == 403

    # Admin can delete query -> cascades and writes contentless audit entry
    _login(client, "admin.mkt@dashnode.test")
    del_ok = client.delete(f"/api/v1/projects/{pid}/marketing/queries/{query_id}")
    assert del_ok.status_code == 200

    gone = client.get(f"/api/v1/projects/{pid}/marketing/queries/{query_id}")
    assert gone.status_code == 404

    with factory() as session:
        audit = session.scalar(
            select(AuditLogModel).where(
                AuditLogModel.resource_id == query_id,
                AuditLogModel.action == "marketing_query.deleted",
            )
        )
        assert audit is not None
        assert audit.resource_type == "marketing_query"
        assert audit.user_id == ids["admin_id"]


def test_hu147_feature_completed_notification_idempotency_deep_link_rollback_and_command_palette(
    client: TestClient,
    db_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    with factory() as session:
        ids = _seed_workspace(session)

    pid = ids["project_id"]
    wip_task_id = ids["wip_task_id"]
    wip_story_id = ids["wip_story_id"]

    # Command palette exposes CMD-PRJ-MARKETING for project members
    _login(client, "dev1.mkt@dashnode.test")
    cmd_res = client.get("/api/v1/commands")
    assert cmd_res.status_code == 200
    cmd_ids = {item["id"] for item in cmd_res.json()["commands"]}
    assert f"CMD-PRJ-MARKETING:{pid}" in cmd_ids

    # 1) Rollback test (DN-14-01): if notification raises, task status change rolls back
    def _boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("simulated notification db failure")

    monkeypatch.setattr(SqlAlchemyDomainNotificationBridge, "notify_feature_completed_in_tx", _boom)
    with pytest.raises(RuntimeError, match="simulated notification db failure"):
        client.patch(
            f"/api/v1/projects/{pid}/tasks/{wip_task_id}/status",
            json={"status": "DONE"},
        )
    with factory() as session:
        task_row = session.get(StoryTaskModel, wip_task_id)
        assert task_row is not None
        assert task_row.status == "IN_PROGRESS"

    # Restore real method
    monkeypatch.undo()

    # 2) Developer completes the last task -> manager receives FEATURE_COMPLETED notification
    done_res = client.patch(
        f"/api/v1/projects/{pid}/tasks/{wip_task_id}/status",
        json={"status": "DONE"},
    )
    assert done_res.status_code == 200

    # Reopen and re-close same day -> idempotent (no duplicate notification!)
    assert (
        client.patch(
            f"/api/v1/projects/{pid}/tasks/{wip_task_id}/status",
            json={"status": "IN_PROGRESS"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/projects/{pid}/tasks/{wip_task_id}/status",
            json={"status": "DONE"},
        ).status_code
        == 200
    )

    _login(client, "manager.mkt@dashnode.test")
    notifs = client.get("/api/v1/notifications").json()["items"]
    feature_notifs = [n for n in notifs if n["type"] == "FEATURE_COMPLETED"]
    assert len(feature_notifs) == 1
    notif = feature_notifs[0]
    assert notif["title"] == "Funcionalidad terminada"
    assert notif["message"] == (
        "“Integración pendiente en progreso” quedó terminada en DashNode Analytics. "
        "Puede planear su campaña."
    )

    # Opening notification deep-links to /proyectos/{p}/marketing?story={id}
    opened = client.post(f"/api/v1/notifications/{notif['id']}/open")
    assert opened.status_code == 200
    assert opened.json()["route"] == f"/proyectos/{pid}/marketing?story={wip_story_id}"

    # 3) No-active-manager edge case logs warning and still completes task cleanly
    with factory() as session:
        mgr_user = session.get(UserModel, ids["manager_id"])
        assert mgr_user is not None
        mgr_user.is_active = False
        # Create a brand new story+task so event_key is distinct
        s_new = UserStoryModel(
            id="story-nomgr",
            project_id=pid,
            epic_id="epic-mkt-1",
            title="Historia sin gerente",
            user_role="dev",
            reason="probar sin gerente",
            acceptance_criteria="ok",
            moscow_priority="COULD",
            sort_order=9,
            created_by=ids["dev1_id"],
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        t_new = StoryTaskModel(
            id="task-nomgr",
            project_id=pid,
            user_story_id="story-nomgr",
            name="Unica tarea",
            task_type="FEATURE",
            status="IN_PROGRESS",
            assignee_id=ids["dev1_id"],
            created_by=ids["dev1_id"],
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add_all([s_new, t_new])
        session.commit()

    _login(client, "dev1.mkt@dashnode.test")
    with caplog.at_level(logging.WARNING, logger="dashnode.notifications"):
        res_nomgr = client.patch(
            f"/api/v1/projects/{pid}/tasks/task-nomgr/status",
            json={"status": "DONE"},
        )
    assert res_nomgr.status_code == 200
    assert any("notification_no_managers" in rec.message for rec in caplog.records)
    with factory() as session:
        count = session.scalars(
            select(NotificationModel).where(NotificationModel.entity_id == "story-nomgr")
        ).all()
        assert count == []


def test_retention_purge_deletes_expired_videos_and_queries(
    db_engine: Engine,
    tmp_path: Path,
) -> None:
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    storage = LocalMarketingStorage(base_dir=str(tmp_path / "purge_store"))
    now = datetime.now(UTC)

    with factory() as session:
        ids = _seed_workspace(session)
        pid = ids["project_id"]

        vid_key = f"{pid}/q-active/a-vid-exp.mp4"
        storage.save_bytes(vid_key, _mp4_bytes(10))
        old_img_key = f"{pid}/q-expired/a-img-exp.png"
        storage.save_bytes(old_img_key, _png_bytes())

        session.add_all(
            [
                MarketingQueryModel(
                    id="q-active",
                    project_id=pid,
                    created_by=ids["dev1_id"],
                    mode="IMAGE_ONLY",
                    language="es",
                    brief="Consulta activa con video vencido para purga de 90 días.",
                    brief_pii_redacted=False,
                    confirmed_sensitive_check=True,
                    status="SUGGESTED",
                    created_at=now - timedelta(days=95),
                    updated_at=now - timedelta(days=95),
                    expires_at=now + timedelta(days=270),
                ),
                MarketingQueryModel(
                    id="q-expired",
                    project_id=pid,
                    created_by=ids["dev1_id"],
                    mode="IMAGE_ONLY",
                    language="es",
                    brief="Consulta vencida de más de 365 días para purga completa.",
                    brief_pii_redacted=False,
                    confirmed_sensitive_check=True,
                    status="SUGGESTED",
                    created_at=now - timedelta(days=370),
                    updated_at=now - timedelta(days=370),
                    expires_at=now - timedelta(days=5),
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                MarketingAssetModel(
                    id="a-vid-exp",
                    query_id="q-active",
                    project_id=pid,
                    seq=1,
                    asset_kind="VIDEO",
                    filename="old.mp4",
                    mime_type="video/mp4",
                    size_bytes=200,
                    sha256="a" * 64,
                    storage_key=vid_key,
                    duration_seconds=10.0,
                    frame_count=10,
                    created_at=now - timedelta(days=95),
                    expires_at=now - timedelta(days=5),
                ),
                MarketingAssetModel(
                    id="a-img-exp",
                    query_id="q-expired",
                    project_id=pid,
                    seq=1,
                    asset_kind="IMAGE",
                    filename="old.png",
                    mime_type="image/png",
                    size_bytes=200,
                    sha256="b" * 64,
                    storage_key=old_img_key,
                    created_at=now - timedelta(days=370),
                    expires_at=now - timedelta(days=5),
                ),
            ]
        )
        session.commit()

        uc = PurgeExpiredMarketingDataUseCase(
            repo=SqlAlchemyMarketingRepository(session),
            storage=storage,
            clock=SystemClock(),
            uow=SqlAlchemyUnitOfWork(session),
        )
        purged_queries, purged_assets = uc.execute()
        assert purged_queries == 1
        assert purged_assets == 1
        assert session.get(MarketingQueryModel, "q-active") is not None
        assert session.get(MarketingQueryModel, "q-expired") is None
        assert session.get(MarketingAssetModel, "a-vid-exp") is None


def test_daily_quotas_es_image_only_flow_and_unavailable_references_fallback(
    client: TestClient,
    db_engine: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.marketing_advisor.adapters.reference_search import (
        SafeMarketReferenceSearchAdapter,
    )

    monkeypatch.setattr(settings, "MARKETING_STORAGE_DIR", str(tmp_path / "quota_store"))
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    with factory() as session:
        ids = _seed_workspace(session)

    pid = ids["project_id"]
    _login(client, "dev1.mkt@dashnode.test")

    # Simulate market references provider outage (HU_DN_11_144 graceful fallback)
    def _ref_down(self: object, **_kwargs: object) -> tuple[list[dict[str, object]], str]:
        raise RuntimeError("upstream search unreachable")

    monkeypatch.setattr(SafeMarketReferenceSearchAdapter, "search_references", _ref_down)

    q_res = client.post(
        f"/api/v1/projects/{pid}/marketing/queries",
        data={
            "mode": "IMAGE_ONLY",
            "language": "es",
            "brief": "Campaña en español solo con piezas visuales para equipos de producto.",
            "confirmed_sensitive_check": "true",
        },
        files=[("files", ("poster.png", _png_bytes((15, 25, 45)), "image/png"))],
    )
    assert q_res.status_code == 201
    qid = q_res.json()["query_id"]

    # Enforce daily analysis limit = 1 -> 1st succeeds, 2nd on fresh asset returns 429
    monkeypatch.setattr(settings, "MARKETING_ANALYSIS_DAILY_LIMIT_USER", 1)
    assert (
        client.post(f"/api/v1/projects/{pid}/marketing/queries/{qid}/analyze-assets").status_code
        == 200
    )

    q2 = client.post(
        f"/api/v1/projects/{pid}/marketing/queries",
        data={
            "mode": "IMAGE_ONLY",
            "language": "es",
            "brief": "Segunda pieza diferente para verificar el límite diario de análisis.",
            "confirmed_sensitive_check": "true",
        },
        files=[("files", ("poster2.png", _png_bytes((90, 20, 40)), "image/png"))],
    )
    assert q2.status_code == 201
    q2_id = q2.json()["query_id"]
    over_an = client.post(f"/api/v1/projects/{pid}/marketing/queries/{q2_id}/analyze-assets")
    assert over_an.status_code == 429

    # Enforce daily suggestion limit = 1 -> 1st succeeds (refs unavailable); 2nd -> 429
    monkeypatch.setattr(settings, "MARKETING_SUGGESTION_DAILY_LIMIT_USER", 1)
    s1 = client.post(
        f"/api/v1/projects/{pid}/marketing/queries/{qid}/suggest",
        json={"language": "es", "include_references": True},
    )
    assert s1.status_code == 200, s1.text
    sugg = s1.json()["suggestion"]
    assert sugg["language"] == "es"
    assert sugg["references_status"] == "UNAVAILABLE"
    assert sugg["references"] == []

    # Detail endpoint returns complete read-only view
    detail = client.get(f"/api/v1/projects/{pid}/marketing/queries/{qid}")
    assert detail.status_code == 200
    assert detail.json()["acknowledged_by_current_user"] is False

    # Acknowledge + Spanish Markdown export
    assert (
        client.post(
            f"/api/v1/projects/{pid}/marketing/queries/{qid}/acknowledge",
            json={"confirmed": True},
        ).status_code
        == 200
    )
    md_es = client.get(f"/api/v1/projects/{pid}/marketing/queries/{qid}/markdown")
    assert md_es.status_code == 200
    assert "## Resumen" in md_es.text
    assert "## Riesgos y cumplimiento" in md_es.text

    # Second suggestion hits daily limit (429)
    over_sugg = client.post(
        f"/api/v1/projects/{pid}/marketing/queries/{q2_id}/suggest",
        json={"language": "es", "include_references": False},
    )
    assert over_sugg.status_code == 429
