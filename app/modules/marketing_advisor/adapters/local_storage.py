"""Private local media storage and HMAC-SHA256 signed URLs for EP-18 Marketing Advisor."""

from __future__ import annotations

import hashlib
import hmac
import time
from pathlib import Path

from app.config import settings


class LocalMarketingStorage:
    """Private filesystem storage under MARKETING_STORAGE_DIR with traversal protection."""

    def __init__(self, base_dir: str | None = None) -> None:
        self._base = Path(base_dir or settings.MARKETING_STORAGE_DIR).resolve()

    def _safe_path(self, storage_key: str) -> Path:
        clean = storage_key.lstrip("/\\").replace("\\", "/")
        candidate = (self._base / clean).resolve()
        if not candidate.is_relative_to(self._base):
            raise ValueError("Invalid marketing storage path.")
        return candidate

    def save_bytes(self, storage_key: str, data: bytes) -> None:
        path = self._safe_path(storage_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read_bytes(self, storage_key: str) -> bytes:
        path = self._safe_path(storage_key)
        return path.read_bytes()

    def delete_key(self, storage_key: str) -> None:
        path = self._safe_path(storage_key)
        if path.exists():
            path.unlink()


class HmacMarketingSignedUrlGenerator:
    """Short-lived HMAC-SHA256 signed URLs for private marketing media assets."""

    def _sign(self, project_id: str, asset_id: str, variant: str, expires: int) -> str:
        secret = settings.SECRET_KEY.get_secret_value().encode("utf-8")
        payload = f"mkt:{project_id}:{asset_id}:{variant}:{expires}".encode()
        return hmac.new(secret, payload, hashlib.sha256).hexdigest()

    def build_signed_url(
        self,
        *,
        project_id: str,
        asset_id: str,
        variant: str,
        ttl_seconds: int,
    ) -> str:
        expires = int(time.time()) + max(30, ttl_seconds)
        sig = self._sign(project_id, asset_id, variant, expires)
        return (
            f"/api/v1/projects/{project_id}/marketing/assets/{asset_id}/content"
            f"?variant={variant}&expires={expires}&signature={sig}"
        )

    def verify_signature(
        self,
        *,
        project_id: str,
        asset_id: str,
        variant: str,
        expires: int,
        signature: str,
    ) -> bool:
        if expires < int(time.time()):
            return False
        expected = self._sign(project_id, asset_id, variant, expires)
        return hmac.compare_digest(expected, signature)
