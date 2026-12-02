"""Storage and signed URL ports for private mockup image persistence."""

from __future__ import annotations

from typing import Protocol


class DesignStoragePort(Protocol):
    def save_bytes(self, key: str, data: bytes) -> str: ...

    def read_bytes(self, key: str) -> bytes: ...

    def delete_key(self, key: str) -> None: ...


class DesignSignedUrlPort(Protocol):
    def generate_url(
        self,
        *,
        project_id: str,
        image_id: str,
        variant: str = "full",
        ttl_seconds: int = 300,
    ) -> str: ...

    def verify(
        self,
        *,
        image_id: str,
        variant: str,
        expires: int,
        signature: str,
    ) -> bool: ...
