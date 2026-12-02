"""Private local file storage and short-lived HMAC-SHA256 signed URLs for mockup images."""

from __future__ import annotations

import hashlib
import hmac
import time
from pathlib import Path

from app.config import settings


class LocalDesignStorage:
    """Stores re-encoded mockup images and thumbnails in a private local root."""

    def __init__(self, base_dir: Path | None = None) -> None:
        if base_dir is not None:
            self._base_dir = base_dir.resolve()
        else:
            raw = Path(settings.DESIGN_STORAGE_DIR)
            if raw.is_absolute():
                self._base_dir = raw.resolve()
            else:
                repo_root = Path(__file__).resolve().parent.parent.parent.parent.parent
                self._base_dir = (repo_root / raw).resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        clean_key = key.lstrip("/\\").replace("..", "")
        target = (self._base_dir / clean_key).resolve()
        if not str(target).startswith(str(self._base_dir)):
            raise ValueError("Invalid storage key outside private root.")
        return target

    def save_bytes(self, key: str, data: bytes) -> str:
        target = self._safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return key

    def read_bytes(self, key: str) -> bytes:
        target = self._safe_path(key)
        if not target.exists():
            raise FileNotFoundError(key)
        return target.read_bytes()

    def delete_key(self, key: str) -> None:
        target = self._safe_path(key)
        if target.exists():
            target.unlink()


class HmacDesignSignedUrlGenerator:
    """Generates and validates short-TTL HMAC-SHA256 signed URLs for design images."""

    def __init__(self, secret_key: str | None = None) -> None:
        raw = secret_key if secret_key is not None else settings.SECRET_KEY.get_secret_value()
        self._secret = raw.encode("utf-8")

    def generate_url(
        self,
        *,
        project_id: str,
        image_id: str,
        variant: str = "full",
        ttl_seconds: int = 300,
    ) -> str:
        expires = int(time.time()) + ttl_seconds
        msg = f"dis:{image_id}:{variant}:{expires}".encode()
        sig = hmac.new(self._secret, msg, hashlib.sha256).hexdigest()
        return (
            f"/api/v1/projects/{project_id}/design-intake/images/{image_id}/content"
            f"?variant={variant}&expires={expires}&signature={sig}"
        )

    def verify(
        self,
        *,
        image_id: str,
        variant: str,
        expires: int,
        signature: str,
    ) -> bool:
        if expires < int(time.time()):
            return False
        msg = f"dis:{image_id}:{variant}:{expires}".encode()
        expected = hmac.new(self._secret, msg, hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature, expected)
