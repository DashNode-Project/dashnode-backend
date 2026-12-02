"""Comprehensive API integration, security, concurrency, and E2E tests for EP-17 (HU 134..139)."""

from __future__ import annotations

import io
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.main import app
from app.modules.ai.infrastructure.models import SystemConfigModel
from app.modules.ai_metrics.infrastructure.models import (
    AiInteractionModel,
    AiInteractionStepModel,
)
from app.modules.backlog.infrastructure.models import EpicModel, StoryTaskModel, UserStoryModel
from app.modules.design_intake.adapters.local_design_storage import LocalDesignStorage
from app.modules.design_intake.application.upload_design import PurgeExpiredUploadsUseCase
from app.modules.design_intake.domain import messages
from app.modules.design_intake.infrastructure.models import (
    DesignUploadModel,
    DraftImportModel,
    StoryDraftHistoryModel,
    StoryDraftModel,
)
from app.modules.design_intake.infrastructure.repositories import SqlAlchemyDesignIntakeRepository
from app.modules.design_intake.ports.design_vision_provider import (
    DesignVisionTimeoutError,
    VisionAnalysisOutput,
)
from app.modules.sprints.infrastructure.models import SprintModel
from app.orchestration.design_intake_routes import get_design_vision_provider
from app.shared.infrastructure.clock import SystemClock
from app.shared.infrastructure.database import SqlAlchemyUnitOfWork
from tests.support import DEFAULT_PASSWORD, create_user, login_as


def _make_png(
    color: tuple[int, int, int] = (25, 45, 90), size: tuple[int, int] = (160, 90)
) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_with_exif(color: tuple[int, int, int] = (80, 40, 20)) -> bytes:
    img = Image.new("RGB", (140, 90), color)
    exif = img.getexif()
    exif[271] = "CameraSecretXYZ"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _switch_user(client: TestClient, email: str) -> None:
    client.cookies.clear()
    res = client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    assert res.status_code == 200, res.text


def _setup_two_projects(client: TestClient, db_engine: Engine) -> dict[str, str]:
    mgr_id = login_as(client, db_engine, email="mgr-ep17@dashnode.io", role="manager")
    dev1_id = create_user(db_engine, email="dev1-ep17@dashnode.io", role="developer")
    dev2_id = create_user(db_engine, email="dev2-ep17@dashnode.io", role="developer")
    outsider_id = create_user(db_engine, email="outsider-ep17@dashnode.io", role="manager")

    p1 = client.post(
        "/api/v1/projects",
        json={
            "name": "EP17 Project Alpha",
            "description": "Design intake testing",
            "priority": "alta",
            "manager_id": mgr_id,
        },
    )
    assert p1.status_code == 201, p1.text
    project_a = str(p1.json()["id"])
    assert (
        client.post(f"/api/v1/projects/{project_a}/members", json={"user_id": dev1_id}).status_code
        == 201
    )
    assert (
        client.post(f"/api/v1/projects/{project_a}/members", json={"user_id": dev2_id}).status_code
        == 201
    )

    _switch_user(client, "outsider-ep17@dashnode.io")
    p2 = client.post(
        "/api/v1/projects",
        json={
            "name": "EP17 Project Secret Beta",
            "description": "Isolated project",
            "priority": "media",
            "manager_id": outsider_id,
        },
    )
    assert p2.status_code == 201, p2.text
    project_b = str(p2.json()["id"])

    _switch_user(client, "mgr-ep17@dashnode.io")
    return {
        "project_a": project_a,
        "project_b": project_b,
        "mgr_id": mgr_id,
        "dev1_id": dev1_id,
        "dev2_id": dev2_id,
        "outsider_id": outsider_id,
    }


def _upload_sample(
    client: TestClient,
    project_id: str,
    images: list[tuple[str, bytes, str]] | None = None,
    title: str = "Flujo de Login",
    confirmed: str = "true",
) -> Any:
    if images is None:
        images = [
            ("screen1.png", _make_png((20, 40, 80)), "image/png"),
            ("screen2.jpg", _make_jpeg_with_exif((40, 80, 120)), "image/jpeg"),
        ]
    files = [("files", (name, io.BytesIO(content), mime)) for name, content, mime in images]
    return client.post(
        f"/api/v1/projects/{project_id}/design-intake/uploads",
        data={"title": title, "user_confirmed_no_sensitive_data": confirmed},
        files=files,
    )


# =============================================================================
# HU_DN_10_134: Upload validation, security, EXIF, signed URLs
# =============================================================================


def test_hu_134_upload_validations_security_and_signed_urls(
    client: TestClient, db_engine: Engine
) -> None:
    ctx = _setup_two_projects(client, db_engine)
    pa = ctx["project_a"]

    # 1. Missing sensitive data confirmation -> 422
    res_no_conf = _upload_sample(client, pa, confirmed="false")
    assert res_no_conf.status_code == 422
    assert res_no_conf.json()["error"]["fields"]["user_confirmed_no_sensitive_data"] == (
        messages.SENSITIVE_CONFIRMATION_REQUIRED
    )

    # 2. More than 8 images -> 422 TOO_MANY_IMAGES
    nine = [(f"img{i}.png", _make_png((i * 10, 20, 30)), "image/png") for i in range(9)]
    res_nine = _upload_sample(client, pa, images=nine)
    assert res_nine.status_code == 422
    assert res_nine.json()["error"]["code"] == "TOO_MANY_IMAGES"
    assert res_nine.json()["error"]["message"] == messages.TOO_MANY_IMAGES

    # 3. Spoofed file (HTML disguised as PNG) -> 415 UNSUPPORTED_FORMAT
    res_fake = _upload_sample(
        client, pa, images=[("fake.png", b"<html>not a png</html>", "image/png")]
    )
    assert res_fake.status_code == 415
    assert res_fake.json()["error"]["code"] == "UNSUPPORTED_FORMAT"
    assert res_fake.json()["error"]["message"] == messages.UNSUPPORTED_FORMAT

    # 4. File > 5 MB -> 413 FILE_TOO_LARGE
    huge = _make_png() + b"\x00" * (5 * 1024 * 1024 + 10)
    res_big = _upload_sample(client, pa, images=[("huge.png", huge, "image/png")])
    assert res_big.status_code == 413
    assert res_big.json()["error"]["code"] == "FILE_TOO_LARGE"

    # 5. Outsider (non-member) -> 403 Forbidden
    _switch_user(client, "outsider-ep17@dashnode.io")
    res_out = _upload_sample(client, pa)
    assert res_out.status_code == 403

    # 6. Developer member uploads 2 valid images (PNG + EXIF JPEG) -> 201
    _switch_user(client, "dev1-ep17@dashnode.io")
    res_ok = _upload_sample(client, pa, title="Pantallas Onboarding")
    assert res_ok.status_code == 201, res_ok.text
    body = res_ok.json()
    assert body["message"] == messages.UPLOAD_SUCCESS
    assert len(body["images"]) == 2
    assert [img["seq"] for img in body["images"]] == [1, 2]

    # 7. Signed URL serves cleaned image without EXIF; tampered signature fails 403
    jpg_url = body["images"][1]["signed_url"]
    img_res = client.get(jpg_url)
    assert img_res.status_code == 200
    assert img_res.headers["cache-control"] == "no-store"
    assert b"CameraSecretXYZ" not in img_res.content

    tampered = jpg_url[:-4] + "0000"
    assert client.get(tampered).status_code == 403

    # 8. Outsider cannot access signed URL even with valid signature (IDOR protection)
    _switch_user(client, "outsider-ep17@dashnode.io")
    assert client.get(jpg_url).status_code == 403


# =============================================================================
# HU_DN_10_135: Analysis, reuse, fail-closed ai_interactions, retry, errors, RBAC
# =============================================================================


def test_hu_135_analysis_reuse_interactions_and_validation_rbac(
    client: TestClient, db_engine: Engine
) -> None:
    ctx = _setup_two_projects(client, db_engine)
    pa = ctx["project_a"]
    _switch_user(client, "dev1-ep17@dashnode.io")

    up = _upload_sample(client, pa)
    assert up.status_code == 201
    upload_id = up.json()["upload_id"]

    # 1. Start analysis -> 202 PENDING (background executes in TestClient)
    an_res = client.post(f"/api/v1/projects/{pa}/design-intake/uploads/{upload_id}/analyses")
    assert an_res.status_code == 202, an_res.text
    analysis_id = an_res.json()["analysis_id"]
    assert an_res.json()["reused"] is False

    # 2. Poll detail -> DONE with screens, components, flows, states, accessibility
    det_res = client.get(f"/api/v1/projects/{pa}/design-intake/analyses/{analysis_id}")
    assert det_res.status_code == 200
    detail = det_res.json()
    assert detail["status"] == "DONE"
    assert detail["validation_status"] == "PENDING_VALIDATION"
    assert detail["interaction_id"] is not None
    assert len(detail["result"]["screens"]) == 2
    assert len(detail["result"]["flows"]) == 1

    # Verify fail-closed ai_interactions + ai_interaction_steps recorded in DB
    with Session(db_engine) as s:
        inter = s.get(AiInteractionModel, detail["interaction_id"])
        assert inter is not None
        assert inter.source == "DESIGN_ANALYSIS"
        assert inter.status == "SUCCESS"
        steps = list(
            s.scalars(
                select(AiInteractionStepModel).where(
                    AiInteractionStepModel.interaction_id == inter.id
                )
            ).all()
        )
        assert len(steps) == 1

    # 3. Content reuse (DIS-10): second upload with identical images returns 200 reused=True
    an_reuse = client.post(f"/api/v1/projects/{pa}/design-intake/uploads/{upload_id}/analyses")
    assert an_reuse.status_code == 200
    assert an_reuse.json()["reused"] is True
    assert an_reuse.json()["analysis_id"] == analysis_id

    # 4. Developer cannot validate (RN-IAG-03 -> 403)
    dev_val = client.post(f"/api/v1/projects/{pa}/design-intake/analyses/{analysis_id}/validate")
    assert dev_val.status_code == 403
    assert dev_val.json()["error"]["message"] == messages.ANALYSIS_VALIDATE_FORBIDDEN

    # 5. Cannot generate drafts before validation -> 409 ANALYSIS_NOT_VALIDATED
    gen_early = client.post(f"/api/v1/projects/{pa}/design-intake/analyses/{analysis_id}/drafts")
    assert gen_early.status_code == 409
    assert gen_early.json()["error"]["code"] == "ANALYSIS_NOT_VALIDATED"

    # 6. Manager validates -> 200 VALIDATED
    _switch_user(client, "mgr-ep17@dashnode.io")
    mgr_val = client.post(f"/api/v1/projects/{pa}/design-intake/analyses/{analysis_id}/validate")
    assert mgr_val.status_code == 200
    assert mgr_val.json()["validation_status"] == "VALIDATED"

    # 7. IDOR: Outsider manager cannot read analysis from Project A
    _switch_user(client, "outsider-ep17@dashnode.io")
    idor_res = client.get(f"/api/v1/projects/{pa}/design-intake/analyses/{analysis_id}")
    assert idor_res.status_code == 403
    cross_res = client.get(
        f"/api/v1/projects/{ctx['project_b']}/design-intake/analyses/{analysis_id}"
    )
    assert cross_res.status_code == 404


def test_hu_135_not_a_ui_retry_timeout_and_quota(client: TestClient, db_engine: Engine) -> None:
    ctx = _setup_two_projects(client, db_engine)
    pa = ctx["project_a"]

    class _NotUiProvider:
        def analyze_images(self, **_kwargs: Any) -> VisionAnalysisOutput:
            return VisionAnalysisOutput(
                raw_result={
                    "is_ui": False,
                    "screens": [],
                    "flows": [],
                    "questions": [],
                    "assumptions": [],
                    "accessibility_observations": [],
                },
                model_id="sim",
                input_tokens=10,
                output_tokens=10,
                latency_ms=5,
            )

    class _RetryOnceThenSuccessProvider:
        def __init__(self) -> None:
            self.calls = 0

        def analyze_images(self, **_kwargs: Any) -> VisionAnalysisOutput:
            self.calls += 1
            if self.calls == 1:
                return VisionAnalysisOutput(
                    raw_result={"invalid_key": True},
                    model_id="sim",
                    input_tokens=10,
                    output_tokens=10,
                    latency_ms=5,
                )
            return VisionAnalysisOutput(
                raw_result={
                    "is_ui": True,
                    "screens": [
                        {
                            "screen_id": "screen:home",
                            "name": "Inicio",
                            "purpose": "Vista inicial",
                            "components": [
                                {"component_id": "component:cta", "kind": "button", "label": "Ir"}
                            ],
                            "states": [],
                        }
                    ],
                    "flows": [],
                    "questions": [],
                    "assumptions": [],
                    "accessibility_observations": [],
                },
                model_id="sim",
                input_tokens=20,
                output_tokens=20,
                latency_ms=8,
            )

    class _TimeoutProvider:
        def analyze_images(self, **_kwargs: Any) -> VisionAnalysisOutput:
            raise DesignVisionTimeoutError(messages.AI_TIMEOUT)

    up = _upload_sample(client, pa, images=[("cat.png", _make_png((9, 9, 9)), "image/png")])
    uid = up.json()["upload_id"]

    # Case 1: NOT_A_UI
    app.dependency_overrides[get_design_vision_provider] = lambda: _NotUiProvider()
    try:
        r1 = client.post(
            f"/api/v1/projects/{pa}/design-intake/uploads/{uid}/analyses",
            json={"force_new": True},
        )
        assert r1.status_code == 202
        d1 = client.get(
            f"/api/v1/projects/{pa}/design-intake/analyses/{r1.json()['analysis_id']}"
        ).json()
        assert d1["status"] == "FAILED"
        assert d1["error_code"] == "NOT_A_UI"
        assert d1["error_message"] == messages.NOT_A_UI

        # Case 2: Single retry recovers invalid output
        retry_prov = _RetryOnceThenSuccessProvider()
        app.dependency_overrides[get_design_vision_provider] = lambda: retry_prov
        r2 = client.post(
            f"/api/v1/projects/{pa}/design-intake/uploads/{uid}/analyses",
            json={"force_new": True},
        )
        assert r2.status_code == 202
        assert retry_prov.calls == 2
        d2 = client.get(
            f"/api/v1/projects/{pa}/design-intake/analyses/{r2.json()['analysis_id']}"
        ).json()
        assert d2["status"] == "DONE"

        # Case 3: Timeout -> FAILED AI_TIMEOUT
        app.dependency_overrides[get_design_vision_provider] = lambda: _TimeoutProvider()
        r3 = client.post(
            f"/api/v1/projects/{pa}/design-intake/uploads/{uid}/analyses",
            json={"force_new": True},
        )
        d3 = client.get(
            f"/api/v1/projects/{pa}/design-intake/analyses/{r3.json()['analysis_id']}"
        ).json()
        assert d3["status"] == "FAILED"
        assert d3["error_code"] == "AI_TIMEOUT"
        assert d3["error_message"] == messages.AI_TIMEOUT

        # Case 4: Daily quota exhausted -> 429 DAILY_LIMIT_REACHED
        with Session(db_engine) as s:
            s.merge(SystemConfigModel(key="design_daily_limit_user", value="3"))
            s.commit()
        r4 = client.post(
            f"/api/v1/projects/{pa}/design-intake/uploads/{uid}/analyses",
            json={"force_new": True},
        )
        assert r4.status_code == 429
        assert r4.json()["error"]["code"] == "DAILY_LIMIT_REACHED"
    finally:
        app.dependency_overrides.pop(get_design_vision_provider, None)


# =============================================================================
# Full E2E: HU 136 -> 137 -> 138 -> 139 (Drafts, Edit/Conflict, Placement/Duplicates,
# Partial + Idempotent + Concurrent Import, Markdown Export, 30-day Purge)
# =============================================================================


def test_hu_136_to_139_full_lifecycle_placement_duplicates_import_and_export(
    client: TestClient, db_engine: Engine
) -> None:
    ctx = _setup_two_projects(client, db_engine)
    pa = ctx["project_a"]
    pb = ctx["project_b"]

    # Seed an existing sprint (CLOSED + ACTIVE) in Project A, and a secret story in Project B
    with Session(db_engine) as s:
        now = datetime.now(UTC)
        closed_sprint_id = str(uuid.uuid4())
        active_sprint_id = str(uuid.uuid4())
        s.add(
            SprintModel(
                id=closed_sprint_id,
                project_id=pa,
                name="Sprint 0 Cerrado",
                goal="Cerrado",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 1, 14),
                status="CLOSED",
                created_at=now,
                closed_at=now,
            )
        )
        s.add(
            SprintModel(
                id=active_sprint_id,
                project_id=pa,
                name="Sprint 1 Activo",
                goal="Activo",
                start_date=date(2026, 11, 1),
                end_date=date(2026, 11, 15),
                status="ACTIVE",
                created_at=now,
            )
        )
        # Project B story with identical title must NEVER appear in Project A duplicates!
        secret_epic_id = str(uuid.uuid4())
        s.add(
            EpicModel(
                id=secret_epic_id,
                project_id=pb,
                name="Épica Secreta B",
                description="",
                color="#000000",
                sort_order=1,
                created_by=ctx["outsider_id"],
                created_at=now,
                updated_at=now,
            )
        )
        s.add(
            UserStoryModel(
                id=str(uuid.uuid4()),
                epic_id=secret_epic_id,
                project_id=pb,
                title="Gestionar flujo de Pantalla principal 1",
                user_role="usuario",
                reason="secreto",
                acceptance_criteria="",
                moscow_priority="must_have",
                story_points=3,
                estimation_mode="story",
                sprint_id=None,
                sort_order=1,
                created_by=ctx["outsider_id"],
                created_at=now,
                updated_at=now,
            )
        )
        s.commit()

    # 1. Dev1 uploads 3 screens -> analyzes -> Manager validates -> Dev1 generates drafts
    _switch_user(client, "dev1-ep17@dashnode.io")
    three_imgs = [
        ("s1.png", _make_png((10, 20, 30)), "image/png"),
        ("s2.png", _make_png((40, 50, 60)), "image/png"),
        ("s3.png", _make_png((70, 80, 90)), "image/png"),
    ]
    up = _upload_sample(client, pa, images=three_imgs, title="Tres Pantallas E2E")
    assert up.status_code == 201
    upload_id = up.json()["upload_id"]

    an = client.post(f"/api/v1/projects/{pa}/design-intake/uploads/{upload_id}/analyses")
    assert an.status_code == 202
    analysis_id = an.json()["analysis_id"]

    _switch_user(client, "mgr-ep17@dashnode.io")
    assert (
        client.post(
            f"/api/v1/projects/{pa}/design-intake/analyses/{analysis_id}/validate"
        ).status_code
        == 200
    )

    _switch_user(client, "dev1-ep17@dashnode.io")
    gen = client.post(f"/api/v1/projects/{pa}/design-intake/analyses/{analysis_id}/drafts")
    assert gen.status_code == 202, gen.text
    assert gen.json()["draft_count"] == 3

    drafts_res = client.get(f"/api/v1/projects/{pa}/design-intake/analyses/{analysis_id}/drafts")
    assert drafts_res.status_code == 200
    drafts_data = drafts_res.json()
    assert drafts_data["total_count"] == 3
    assert drafts_data["trace_coverage_percent"] >= 85.0
    d1, d2, d3 = drafts_data["items"]

    # 2. HU_DN_10_138: Placement with 0 epics -> suggests new epic + ACTIVE sprint (never CLOSED),
    # and does NOT leak Project B story!
    pl1 = client.get(f"/api/v1/projects/{pa}/design-intake/drafts/{d1['id']}/placement")
    assert pl1.status_code == 200, pl1.text
    pl1_data = pl1.json()
    assert pl1_data["epic"]["is_new"] is True
    assert pl1_data["message"] == messages.NO_EPICS_FOUND
    assert pl1_data["sprint"]["id"] == active_sprint_id
    assert pl1_data["duplicates"] == []  # Project B's identical story did NOT leak!

    # 3. HU_DN_10_137: Edit draft 1 with optimistic locking & manual criterion
    new_criteria = [
        *d1["content"]["criteria"],
        {
            "id": "c_manual_1",
            "where": "Pantalla 1, footer",
            "fields": "Enlace ayuda",
            "validation": "Siempre visible",
            "restriction": "Ninguna",
            "success": "Abre ayuda",
            "failure": "Error de carga",
            "technical_failure": "Reintentar",
            "source_ref": None,
        },
    ]
    patch_ok = client.patch(
        f"/api/v1/projects/{pa}/design-intake/drafts/{d1['id']}",
        json={"version": 1, "title": "Autenticación de usuarios E2E", "criteria": new_criteria},
    )
    assert patch_ok.status_code == 200, patch_ok.text
    patched = patch_ok.json()
    assert patched["version"] == 2
    assert "title" in patched["edited_fields"]
    assert patched["original_content"]["title"] != patched["content"]["title"]
    assert patched["content"]["criteria"][-1]["origin"] == "manual"

    # Stale version -> 409 VERSION_CONFLICT
    patch_conflict = client.patch(
        f"/api/v1/projects/{pa}/design-intake/drafts/{d1['id']}",
        json={"version": 1, "title": "Edición concurrente vieja"},
    )
    assert patch_conflict.status_code == 409
    assert patch_conflict.json()["error"]["code"] == "VERSION_CONFLICT"

    # Non-author developer (dev2) cannot confirm or discard dev1's draft -> 403
    _switch_user(client, "dev2-ep17@dashnode.io")
    assert (
        client.post(f"/api/v1/projects/{pa}/design-intake/drafts/{d1['id']}/confirm").status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/projects/{pa}/design-intake/drafts/{d3['id']}/discard").status_code
        == 403
    )

    # Author (dev1) confirms d1 & d2, discards d3
    _switch_user(client, "dev1-ep17@dashnode.io")
    c1 = client.post(f"/api/v1/projects/{pa}/design-intake/drafts/{d1['id']}/confirm")
    assert c1.status_code == 200
    assert c1.json()["message"] == messages.DRAFT_CONFIRMED
    c2 = client.post(f"/api/v1/projects/{pa}/design-intake/drafts/{d2['id']}/confirm")
    assert c2.status_code == 200
    disc3 = client.post(f"/api/v1/projects/{pa}/design-intake/drafts/{d3['id']}/discard")
    assert disc3.status_code == 200
    assert disc3.json()["status"] == "DISCARDED"

    # Confirmed draft cannot be edited directly -> 409; clone creates editable version -> 201
    edit_conf = client.patch(
        f"/api/v1/projects/{pa}/design-intake/drafts/{d1['id']}",
        json={"version": c1.json()["version"], "title": "Cambio directo"},
    )
    assert edit_conf.status_code == 409
    clone_res = client.post(f"/api/v1/projects/{pa}/design-intake/drafts/{d1['id']}/clone")
    assert clone_res.status_code == 201
    assert clone_res.json()["status"] == "DRAFT"

    # 4. HU_DN_10_139: Developer cannot import (PA-DIS-04 -> 403)
    dev_imp = client.post(
        f"/api/v1/projects/{pa}/design-intake/drafts/import",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        json={"draft_ids": [d1["id"]]},
    )
    assert dev_imp.status_code == 403
    assert dev_imp.json()["error"]["message"] == messages.IMPORT_FORBIDDEN

    # 5. Manager imports batch with partial failure (d1 confirmed + d2 confirmed + d3 discarded)
    _switch_user(client, "mgr-ep17@dashnode.io")
    idem_key = str(uuid.uuid4())
    imp_res = client.post(
        f"/api/v1/projects/{pa}/design-intake/drafts/import",
        headers={"Idempotency-Key": idem_key},
        json={"draft_ids": [d1["id"], d2["id"], d3["id"]]},
    )
    assert imp_res.status_code == 200, imp_res.text
    imp_data = imp_res.json()
    assert len(imp_data["imported"]) == 2
    assert len(imp_data["failed"]) == 1
    assert imp_data["failed"][0]["draft_id"] == d3["id"]
    assert imp_data["failed"][0]["code"] == "DRAFT_NOT_CONFIRMED"
    codes = [item["code"] for item in imp_data["imported"]]
    assert all(code.startswith("HU_DN_") for code in codes)
    assert len(set(codes)) == 2

    # 6. Idempotent retry (DIS-09): re-sending same batch does NOT duplicate stories!
    imp_retry = client.post(
        f"/api/v1/projects/{pa}/design-intake/drafts/import",
        headers={"Idempotency-Key": idem_key},
        json={"draft_ids": [d1["id"], d2["id"]]},
    )
    assert imp_retry.status_code == 200
    assert all(it["already_imported"] is True for it in imp_retry.json()["imported"])

    with Session(db_engine) as s:
        stories_in_a = list(
            s.scalars(select(UserStoryModel).where(UserStoryModel.project_id == pa)).all()
        )
        assert len(stories_in_a) == 2
        tasks_in_a = list(
            s.scalars(select(StoryTaskModel).where(StoryTaskModel.project_id == pa)).all()
        )
        assert len(tasks_in_a) >= 6  # 3 tasks per story
        imports = list(s.scalars(select(DraftImportModel)).all())
        assert len(imports) == 2
        hist = list(
            s.scalars(
                select(StoryDraftHistoryModel).where(StoryDraftHistoryModel.draft_id == d1["id"])
            ).all()
        )
        actions = {h.action for h in hist}
        assert {"EDITED", "CONFIRMED", "IMPORTED"}.issubset(actions)

    # 7. Imported draft is immutable (409 DRAFT_IMPORTED)
    edit_imp = client.patch(
        f"/api/v1/projects/{pa}/design-intake/drafts/{d1['id']}",
        json={"version": 1, "title": "Intento post import"},
    )
    assert edit_imp.status_code == 409
    assert edit_imp.json()["error"]["code"] == "DRAFT_IMPORTED"
    assert edit_imp.json()["error"]["message"] == messages.DRAFT_IMPORTED

    # 8. Duplicate detection (>= 0.9 blocks confirmation until override!) on cloned draft
    cloned_id = clone_res.json()["id"]
    # Edit cloned draft title to match imported d1 ("Autenticación de usuarios E2E") -> sim = 1.0
    pl_dup = client.get(f"/api/v1/projects/{pa}/design-intake/drafts/{cloned_id}/placement")
    assert pl_dup.status_code == 200
    pl_dup_data = pl_dup.json()
    assert pl_dup_data["blocked_by_duplicate"] is True
    assert pl_dup_data["duplicates"][0]["similarity"] >= 0.9

    blocked_conf = client.post(
        f"/api/v1/projects/{pa}/design-intake/drafts/{cloned_id}/confirm",
        json={"duplicate_override": False},
    )
    assert blocked_conf.status_code == 409
    assert blocked_conf.json()["error"]["code"] == "DUPLICATE_UNRESOLVED"

    # Explicit "Importar de todos modos" override unlocks confirmation
    override_conf = client.post(
        f"/api/v1/projects/{pa}/design-intake/drafts/{cloned_id}/confirm",
        json={"duplicate_override": True},
    )
    assert override_conf.status_code == 200

    # 9. Markdown export (read-only for any active member)
    _switch_user(client, "dev2-ep17@dashnode.io")
    md_res = client.get(f"/api/v1/projects/{pa}/design-intake/drafts/{d1['id']}/markdown")
    assert md_res.status_code == 200
    assert md_res.headers["content-type"].startswith("text/markdown")
    assert "attachment;" in md_res.headers["content-disposition"]
    assert "### Criterios de Aceptación" in md_res.text
    assert "### Tareas Técnicas" in md_res.text

    # 10. PA-DIS-05: 30-day retention purge deletes expired image files but preserves drafts
    with Session(db_engine) as s:
        up_row = s.get(DesignUploadModel, upload_id)
        assert up_row is not None
        up_row.expires_at = datetime.now(UTC) - timedelta(days=1)
        s.commit()

    with Session(db_engine) as s:
        purged = PurgeExpiredUploadsUseCase(
            repo=SqlAlchemyDesignIntakeRepository(s),
            storage=LocalDesignStorage(),
            clock=SystemClock(),
            uow=SqlAlchemyUnitOfWork(s),
        ).execute()
        assert purged >= 3
        # Confirmed/imported drafts remain intact
        assert s.get(StoryDraftModel, d1["id"]) is not None


def test_hu_139_concurrent_import_numbering_has_zero_collisions(tmp_path: Any) -> None:
    """Verify concurrent imports produce unique sequential HU_DN codes with zero gaps/collisions."""
    from sqlalchemy import create_engine

    from app.shared.infrastructure.database import Base, get_db_session

    db_file = tmp_path / "concurrent_ep17.db"
    engine = create_engine(
        f"sqlite+pysqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

    def _override_db() -> Any:
        s = factory()
        try:
            yield s
        finally:
            s.close()

    prev = dict(app.dependency_overrides)
    app.dependency_overrides[get_db_session] = _override_db
    try:
        with TestClient(app) as client:
            ctx = _setup_two_projects(client, engine)
            pa = ctx["project_a"]

            up = _upload_sample(
                client,
                pa,
                images=[
                    ("a.png", _make_png((11, 22, 33)), "image/png"),
                    ("b.png", _make_png((44, 55, 66)), "image/png"),
                    ("c.png", _make_png((77, 88, 99)), "image/png"),
                    ("d.png", _make_png((100, 110, 120)), "image/png"),
                ],
            )
            assert up.status_code == 201
            an = client.post(
                f"/api/v1/projects/{pa}/design-intake/uploads/{up.json()['upload_id']}/analyses"
            )
            aid = an.json()["analysis_id"]
            assert (
                client.post(
                    f"/api/v1/projects/{pa}/design-intake/analyses/{aid}/validate"
                ).status_code
                == 200
            )
            assert (
                client.post(
                    f"/api/v1/projects/{pa}/design-intake/analyses/{aid}/drafts"
                ).status_code
                == 202
            )

            drafts = client.get(
                f"/api/v1/projects/{pa}/design-intake/analyses/{aid}/drafts"
            ).json()["items"]
            assert len(drafts) == 4
            for d in drafts:
                assert (
                    client.post(
                        f"/api/v1/projects/{pa}/design-intake/drafts/{d['id']}/confirm"
                    ).status_code
                    == 200
                )

            from app.modules.design_intake.api.schemas import ImportDraftsRequest
            from app.modules.design_intake.application.import_drafts import ImportDraftsUseCase
            from app.orchestration.design_intake_adapters import (
                SqlAlchemyBacklogGateway,
                SqlAlchemyDesignProjectAccess,
                SqlAlchemyDesignQuotaAdapter,
            )
            from app.shared.application.identity import CurrentUser
            from app.shared.infrastructure.id_generator import UuidGenerator

            actor = CurrentUser(
                id=ctx["mgr_id"],
                email="mgr-ep17@dashnode.io",
                name="Manager",
                role="manager",
                is_active=True,
                created_at=datetime.now(UTC),
            )

            def _run_import(draft_id: str) -> str:
                with factory() as s:
                    uc = ImportDraftsUseCase(
                        repo=SqlAlchemyDesignIntakeRepository(s),
                        projects=SqlAlchemyDesignProjectAccess(s),
                        backlog=SqlAlchemyBacklogGateway(s),
                        quota=SqlAlchemyDesignQuotaAdapter(s),
                        id_gen=UuidGenerator(),
                        clock=SystemClock(),
                        uow=SqlAlchemyUnitOfWork(s),
                    )
                    res = uc.execute(
                        project_id=pa,
                        cmd=ImportDraftsRequest(draft_ids=[draft_id]),
                        idempotency_key=str(uuid.uuid4()),
                        actor=actor,
                    )
                    assert len(res.imported) == 1, res.failed
                    return res.imported[0].code

            with ThreadPoolExecutor(max_workers=4) as pool:
                codes = list(pool.map(_run_import, [d["id"] for d in drafts]))

            assert len(codes) == 4
            assert len(set(codes)) == 4
            seqs = sorted(int(c.split("_")[-1]) for c in codes)
            assert seqs == [1, 2, 3, 4]
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev)
        engine.dispose()
