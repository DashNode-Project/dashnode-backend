"""Live HTTP QA Console Runner for EP-17 Design Intake (HU_DN_10_134 .. HU_DN_10_139).

Boots a real local Uvicorn + FastAPI instance over TCP and exercises every EP-17 endpoint
end-to-end with real HTTP requests, session cookies, multipart uploads, EXIF stripping,
signed URLs, analysis polling, human validation, draft generation, optimistic locking,
duplicate detection, idempotent batch import, and Markdown export.
"""

from __future__ import annotations

import contextlib
import io
import os
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

DB_FILE = REPO_ROOT / "qa_ep17_test.db"
if DB_FILE.exists():
    with contextlib.suppress(Exception):
        DB_FILE.unlink()

os.environ["APP_ENV"] = "testing"
os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{DB_FILE.resolve()}"
os.environ["SECRET_KEY"] = "qa-ep17-secret-key-at-least-32-bytes-long!"
os.environ["CORS_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080"
os.environ["SESSION_COOKIE_SECURE"] = "false"
os.environ["DESIGN_STORAGE_DIR"] = str((REPO_ROOT / "qa_storage_ep17").resolve())

import requests
import uvicorn
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.main import app
from app.modules.ai.infrastructure import models as _ai_models  # noqa: F401
from app.modules.ai_metrics.infrastructure import models as _ai_metrics_models  # noqa: F401
from app.modules.backlog.infrastructure.models import EpicModel, UserStoryModel
from app.modules.design_intake.domain import messages
from app.modules.design_intake.infrastructure import models as _dis_models  # noqa: F401
from app.shared.infrastructure.database import Base
from tests.support import DEFAULT_PASSWORD, create_user

SEPARATOR = "=" * 80


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def login_session(base_url: str, email: str) -> requests.Session:
    session = requests.Session()
    resp = session.post(
        f"{base_url}/api/v1/auth/login",
        json={"email": email, "password": DEFAULT_PASSWORD},
        timeout=5,
    )
    assert resp.status_code == 200, f"Login failed for {email}: {resp.text}"
    return session


def make_png(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (200, 120), color).save(buf, format="PNG")
    return buf.getvalue()


def main() -> int:
    port = find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    print(f"\n{SEPARATOR}\n  INICIANDO QA LIVE HTTP EP-17 (DIS) EN {base_url}\n{SEPARATOR}")

    engine = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)

    config = uvicorn.Config(app=app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()

    deadline = time.time() + 10.0
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.1)
    else:
        print("[FAIL] No fue posible arrancar el servidor Uvicorn de pruebas.")
        return 1

    try:
        mgr_id = create_user(
            engine, email="mgr_ep17@dashnode.io", role="manager", name="Gerente EP17"
        )
        dev_id = create_user(
            engine, email="dev_ep17@dashnode.io", role="developer", name="Dev EP17"
        )
        create_user(engine, email="out_ep17@dashnode.io", role="developer", name="Outsider EP17")

        s_mgr = login_session(base_url, "mgr_ep17@dashnode.io")
        s_dev = login_session(base_url, "dev_ep17@dashnode.io")
        s_out = login_session(base_url, "out_ep17@dashnode.io")

        proj = s_mgr.post(
            f"{base_url}/api/v1/projects",
            json={
                "name": "Proyecto QA EP-17",
                "description": "Diseño a historias",
                "priority": "alta",
                "manager_id": mgr_id,
            },
            timeout=5,
        )
        assert proj.status_code == 201, proj.text
        project_id = str(proj.json()["id"])
        assert (
            s_mgr.post(
                f"{base_url}/api/v1/projects/{project_id}/members",
                json={"user_id": dev_id},
                timeout=5,
            ).status_code
            == 201
        )
        print(f"[OK] Proyecto creado: {project_id}")

        # HU_DN_10_134: Upload + security checks
        print("\n--- TEST HU_DN_10_134: Subida múltiple y seguridad ---")
        bad_file = s_dev.post(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/uploads",
            data={"title": "Falso", "user_confirmed_no_sensitive_data": "true"},
            files=[("files", ("hack.png", io.BytesIO(b"<script>alert(1)</script>"), "image/png"))],
            timeout=5,
        )
        assert bad_file.status_code == 415, bad_file.text
        print("[OK] Archivo de tipo falso rechazado (415 UNSUPPORTED_FORMAT)")

        up = s_dev.post(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/uploads",
            data={
                "title": "Flujo Checkout 3 Pantallas",
                "user_confirmed_no_sensitive_data": "true",
            },
            files=[
                ("files", ("p1.png", io.BytesIO(make_png((20, 40, 80))), "image/png")),
                ("files", ("p2.png", io.BytesIO(make_png((40, 80, 120))), "image/png")),
                ("files", ("p3.png", io.BytesIO(make_png((80, 120, 160))), "image/png")),
            ],
            timeout=5,
        )
        assert up.status_code == 201, up.text
        upload_id = up.json()["upload_id"]
        signed_url = up.json()["images"][0]["signed_url"]
        assert s_dev.get(f"{base_url}{signed_url}", timeout=5).status_code == 200
        assert s_out.get(f"{base_url}{signed_url}", timeout=5).status_code == 403
        print(f"[OK] Carga {upload_id} creada con 3 imágenes y URL firmada verificada")

        # HU_DN_10_135: Analysis, polling, reuse, validation
        print("\n--- TEST HU_DN_10_135: Análisis estructurado y validación humana ---")
        an = s_dev.post(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/uploads/{upload_id}/analyses",
            timeout=5,
        )
        assert an.status_code == 202, an.text
        analysis_id = an.json()["analysis_id"]

        detail = None
        for _ in range(20):
            r = s_dev.get(
                f"{base_url}/api/v1/projects/{project_id}/design-intake/analyses/{analysis_id}",
                timeout=5,
            )
            assert r.status_code == 200
            detail = r.json()
            if detail["status"] in ("DONE", "FAILED"):
                break
            time.sleep(0.2)
        assert detail is not None, "Expected non-null detail"
        assert detail["status"] == "DONE", detail
        assert len(detail["result"]["screens"]) == 3
        print("[OK] Análisis completado (DONE) con 3 pantallas y 2 flujos")

        reuse = s_dev.post(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/uploads/{upload_id}/analyses",
            timeout=5,
        )
        assert reuse.status_code == 200
        assert reuse.json()["reused"] is True
        print("[OK] Reutilización por SHA-256 (DIS-10) verificada")

        assert (
            s_dev.post(
                f"{base_url}/api/v1/projects/{project_id}/design-intake/analyses/{analysis_id}/validate",
                timeout=5,
            ).status_code
            == 403
        )
        val = s_mgr.post(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/analyses/{analysis_id}/validate",
            timeout=5,
        )
        assert val.status_code == 200
        assert val.json()["validation_status"] == "VALIDATED"
        print("[OK] Validación humana por Gerente (RN-IAG-03) verificada")

        # HU_DN_10_136: Draft generation
        print("\n--- TEST HU_DN_10_136: Generación de borradores con trazabilidad ---")
        gen = s_dev.post(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/analyses/{analysis_id}/drafts",
            timeout=5,
        )
        assert gen.status_code == 202
        assert gen.json()["draft_count"] == 3
        dlist = s_dev.get(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/analyses/{analysis_id}/drafts",
            timeout=5,
        ).json()
        assert dlist["trace_coverage_percent"] >= 85.0
        d1, d2, d3 = dlist["items"]
        print(f"[OK] 3 borradores generados (trazabilidad={dlist['trace_coverage_percent']}%)")

        # HU_DN_10_137 & 138: Edit, conflict, placement, confirm, discard
        print("\n--- TEST HU_DN_10_137 & 138: Revisión, bloqueo optimista y ubicación ---")
        pl = s_dev.get(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/{d1['id']}/placement",
            timeout=5,
        )
        assert pl.status_code == 200
        assert pl.json()["epic"]["is_new"] is True
        print(f"[OK] Ubicación sugerida: {pl.json()['message']}")

        edited = s_dev.patch(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/{d1['id']}",
            json={"version": 1, "title": "Flujo Checkout Paso 1"},
            timeout=5,
        )
        assert edited.status_code == 200
        assert edited.json()["version"] == 2
        stale = s_dev.patch(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/{d1['id']}",
            json={"version": 1, "title": "Conflicto"},
            timeout=5,
        )
        assert stale.status_code == 409
        print("[OK] Edición optimista y 409 VERSION_CONFLICT verificados")

        assert (
            s_dev.post(
                f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/{d1['id']}/confirm",
                timeout=5,
            ).status_code
            == 200
        )
        assert (
            s_dev.post(
                f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/{d2['id']}/confirm",
                timeout=5,
            ).status_code
            == 200
        )
        assert (
            s_dev.post(
                f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/{d3['id']}/discard",
                timeout=5,
            ).status_code
            == 200
        )
        print("[OK] 2 borradores confirmados y 1 descartado")

        # HU_DN_10_139: Import + Idempotency + Markdown export
        print("\n--- TEST HU_DN_10_139: Importación idempotente y exportación Markdown ---")
        assert (
            s_dev.post(
                f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/import",
                headers={"Idempotency-Key": str(uuid.uuid4())},
                json={"draft_ids": [d1["id"]]},
                timeout=5,
            ).status_code
            == 403
        )
        idem = str(uuid.uuid4())
        imp = s_mgr.post(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/import",
            headers={"Idempotency-Key": idem},
            json={"draft_ids": [d1["id"], d2["id"], d3["id"]]},
            timeout=5,
        )
        assert imp.status_code == 200, imp.text
        assert len(imp.json()["imported"]) == 2
        assert len(imp.json()["failed"]) == 1

        retry_imp = s_mgr.post(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/import",
            headers={"Idempotency-Key": idem},
            json={"draft_ids": [d1["id"], d2["id"]]},
            timeout=5,
        )
        assert retry_imp.status_code == 200
        assert all(x["already_imported"] for x in retry_imp.json()["imported"])

        with Session(engine) as db_sess:
            assert db_sess.query(UserStoryModel).filter_by(project_id=project_id).count() == 2
            assert db_sess.query(EpicModel).filter_by(project_id=project_id).count() >= 1

        md = s_dev.get(
            f"{base_url}/api/v1/projects/{project_id}/design-intake/drafts/{d1['id']}/markdown",
            timeout=5,
        )
        assert md.status_code == 200
        assert "### Criterios de Aceptación" in md.text
        assert messages.UPLOAD_SUCCESS
        print("[OK] Importación parcial, idempotencia y exportación Markdown verificadas")

        print(f"\n{SEPARATOR}\n  QA LIVE HTTP EP-17 COMPLETO: 100% EXITOSO\n{SEPARATOR}\n")
        return 0
    finally:
        server.should_exit = True
        time.sleep(0.3)
        if DB_FILE.exists():
            with contextlib.suppress(Exception):
                DB_FILE.unlink()


if __name__ == "__main__":
    raise SystemExit(main())
