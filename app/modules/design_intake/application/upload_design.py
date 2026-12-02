"""HU_DN_10_134: Upload 1-8 UI mockup images, validate securely, strip EXIF, private storage."""

from __future__ import annotations

import logging
from datetime import timedelta

from app.modules.design_intake.api.schemas import (
    DesignImageDTO,
    DesignUploadListItemDTO,
    DesignUploadListResponse,
    UploadDesignResponse,
)
from app.modules.design_intake.domain import messages
from app.modules.design_intake.domain.design_analysis import (
    DesignImage,
    DesignUpload,
    DesignUploadStatus,
)
from app.modules.design_intake.domain.rules import (
    MAX_IMAGES_PER_UPLOAD,
    MAX_TOTAL_UPLOAD_BYTES,
    MIN_IMAGES_PER_UPLOAD,
    CleanedImage,
    validate_and_clean_image,
    validate_upload_title,
)
from app.modules.design_intake.ports.backlog_gateway import ProjectAccessPort
from app.modules.design_intake.ports.design_storage import DesignSignedUrlPort, DesignStoragePort
from app.modules.design_intake.ports.draft_repository import DesignIntakeRepository
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind

logger = logging.getLogger(__name__)


def _require_project_member(
    projects: ProjectAccessPort, project_id: str, actor: CurrentUser
) -> None:
    if not projects.project_exists(project_id):
        raise AppError("PROJECT_NOT_FOUND", messages.PROJECT_NOT_FOUND, ErrorKind.NOT_FOUND)
    if not projects.is_active_member(project_id, actor.id):
        raise AppError("NOT_PROJECT_MEMBER", messages.NOT_PROJECT_MEMBER, ErrorKind.FORBIDDEN)


def build_image_dto(
    image: DesignImage,
    *,
    project_id: str,
    signed_urls: DesignSignedUrlPort,
    ttl_seconds: int = 300,
) -> DesignImageDTO:
    signed_url = signed_urls.generate_url(
        project_id=project_id,
        image_id=image.id,
        variant="full",
        ttl_seconds=ttl_seconds,
    )
    thumb_url = (
        signed_urls.generate_url(
            project_id=project_id,
            image_id=image.id,
            variant="thumb",
            ttl_seconds=ttl_seconds,
        )
        if image.thumb_key
        else None
    )
    return DesignImageDTO(
        id=image.id,
        seq=image.seq,
        width=image.width,
        height=image.height,
        mime_type=image.mime_type,
        size_bytes=image.size_bytes,
        sha256=image.sha256,
        signed_url=signed_url,
        thumb_url=thumb_url,
    )


class UploadDesignUseCase:
    """HU_DN_10_134: Validate, clean, store 1-8 mockup images atomically (no partial files)."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        storage: DesignStoragePort,
        signed_urls: DesignSignedUrlPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
        retention_days: int = 30,
        signed_url_ttl_seconds: int = 300,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._storage = storage
        self._signed_urls = signed_urls
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow
        self._retention_days = retention_days
        self._signed_url_ttl_seconds = signed_url_ttl_seconds

    def execute(
        self,
        *,
        project_id: str,
        raw_files: list[bytes],
        title: str | None,
        user_confirmed_no_sensitive_data: bool,
        actor: CurrentUser,
    ) -> UploadDesignResponse:
        _require_project_member(self._projects, project_id, actor)

        # DIS-08 mandatory checkbox
        if not user_confirmed_no_sensitive_data:
            raise AppError(
                "VALIDATION_ERROR",
                messages.VALIDATION_ERROR_MSG,
                ErrorKind.UNPROCESSABLE,
                {"user_confirmed_no_sensitive_data": messages.SENSITIVE_CONFIRMATION_REQUIRED},
            )

        cleaned_title = validate_upload_title(title)

        # Count bounds
        if len(raw_files) < MIN_IMAGES_PER_UPLOAD:
            raise AppError(
                "VALIDATION_ERROR",
                messages.VALIDATION_ERROR_MSG,
                ErrorKind.UNPROCESSABLE,
                {"files": messages.MIN_IMAGES_REQUIRED},
            )
        if len(raw_files) > MAX_IMAGES_PER_UPLOAD:
            raise AppError(
                "TOO_MANY_IMAGES",
                messages.TOO_MANY_IMAGES,
                ErrorKind.UNPROCESSABLE,
                {"files": messages.TOO_MANY_IMAGES},
            )

        # Total request payload size limit (30 MB)
        total_raw_size = sum(len(chunk) for chunk in raw_files)
        if total_raw_size > MAX_TOTAL_UPLOAD_BYTES:
            raise AppError(
                "FILE_TOO_LARGE",
                messages.FILE_TOO_LARGE,
                ErrorKind.PAYLOAD_TOO_LARGE,
            )

        # Validate & re-encode ALL images in memory BEFORE touching storage or DB
        cleaned_images: list[CleanedImage] = [validate_and_clean_image(raw) for raw in raw_files]

        now = self._clock.now()
        expires_at = now + timedelta(days=self._retention_days)
        upload_id = self._id_gen.generate()

        saved_storage_keys: list[str] = []
        image_entities: list[DesignImage] = []
        try:
            for seq, cleaned in enumerate(cleaned_images, start=1):
                img_id = self._id_gen.generate()
                # Original filename is intentionally discarded; UUID storage key only
                storage_key = f"{project_id}/{upload_id}/{img_id}{cleaned.extension}"
                thumb_key = f"{project_id}/{upload_id}/{img_id}_thumb.jpg"

                saved_full = self._storage.save_bytes(storage_key, cleaned.clean_bytes)
                saved_storage_keys.append(saved_full)
                saved_thumb = self._storage.save_bytes(thumb_key, cleaned.thumb_bytes)
                saved_storage_keys.append(saved_thumb)

                image_entities.append(
                    DesignImage(
                        id=img_id,
                        upload_id=upload_id,
                        seq=seq,
                        storage_key=saved_full,
                        thumb_key=saved_thumb,
                        mime_type=cleaned.mime_type,
                        size_bytes=len(cleaned.clean_bytes),
                        sha256=cleaned.sha256,
                        width=cleaned.width,
                        height=cleaned.height,
                    )
                )

            upload = DesignUpload(
                id=upload_id,
                project_id=project_id,
                uploaded_by=actor.id,
                title=cleaned_title,
                status=DesignUploadStatus.UPLOADED,
                confirmed_sensitive_check=True,
                created_at=now,
                expires_at=expires_at,
                images=image_entities,
            )
            with self._uow:
                self._repo.save_upload(upload)
                self._uow.commit()
        except AppError:
            self._cleanup_keys(saved_storage_keys)
            raise
        except Exception as exc:
            self._cleanup_keys(saved_storage_keys)
            logger.exception("Technical failure storing design upload: %s", exc)
            raise AppError(
                "INTERNAL_ERROR",
                messages.TECHNICAL_FAILURE,
                ErrorKind.UNAVAILABLE,
            ) from exc

        return UploadDesignResponse(
            upload_id=upload.id,
            title=upload.title,
            status=upload.status.value,
            images=[
                build_image_dto(
                    img,
                    project_id=project_id,
                    signed_urls=self._signed_urls,
                    ttl_seconds=self._signed_url_ttl_seconds,
                )
                for img in upload.images
            ],
            created_at=upload.created_at,
            expires_at=upload.expires_at,
            message=messages.UPLOAD_SUCCESS,
        )

    def _cleanup_keys(self, keys: list[str]) -> None:
        for key in keys:
            try:
                self._storage.delete_key(key)
            except Exception:
                logger.warning("Failed to rollback stored design file key=%s", key)


class ListDesignUploadsUseCase:
    """List uploads for a project with latest analysis summary and signed image URLs."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        signed_urls: DesignSignedUrlPort,
        signed_url_ttl_seconds: int = 300,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._signed_urls = signed_urls
        self._signed_url_ttl_seconds = signed_url_ttl_seconds

    def execute(self, project_id: str, actor: CurrentUser) -> DesignUploadListResponse:
        _require_project_member(self._projects, project_id, actor)
        uploads = self._repo.list_uploads_by_project(project_id)
        items: list[DesignUploadListItemDTO] = []
        for upload in uploads:
            analyses = self._repo.list_analyses_by_upload(upload.id)
            latest = analyses[0] if analyses else None
            items.append(
                DesignUploadListItemDTO(
                    upload_id=upload.id,
                    title=upload.title,
                    status=upload.status.value,
                    image_count=len(upload.images),
                    images=[
                        build_image_dto(
                            img,
                            project_id=project_id,
                            signed_urls=self._signed_urls,
                            ttl_seconds=self._signed_url_ttl_seconds,
                        )
                        for img in upload.images
                    ],
                    latest_analysis_id=latest.id if latest else None,
                    latest_analysis_status=latest.status.value if latest else None,
                    latest_validation_status=latest.validation_status.value if latest else None,
                    created_at=upload.created_at,
                    expires_at=upload.expires_at,
                )
            )
        return DesignUploadListResponse(items=items)


class GetDesignImageContentUseCase:
    """Serve private design image bytes strictly after validating HMAC signature + membership."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        storage: DesignStoragePort,
        signed_urls: DesignSignedUrlPort,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._storage = storage
        self._signed_urls = signed_urls

    def execute(
        self,
        *,
        project_id: str,
        image_id: str,
        variant: str,
        expires: int,
        signature: str,
        actor: CurrentUser,
    ) -> tuple[bytes, str]:
        _require_project_member(self._projects, project_id, actor)
        if variant not in ("full", "thumb"):
            raise AppError("INVALID_SIGNED_URL", messages.INVALID_SIGNED_URL, ErrorKind.FORBIDDEN)
        if not self._signed_urls.verify(
            image_id=image_id, variant=variant, expires=expires, signature=signature
        ):
            raise AppError("INVALID_SIGNED_URL", messages.INVALID_SIGNED_URL, ErrorKind.FORBIDDEN)

        image = self._repo.get_image(image_id)
        if image is None:
            raise AppError("IMAGE_NOT_FOUND", messages.IMAGE_NOT_FOUND, ErrorKind.NOT_FOUND)
        upload = self._repo.get_upload(image.upload_id)
        if upload is None or upload.project_id != project_id:
            raise AppError("IMAGE_NOT_FOUND", messages.IMAGE_NOT_FOUND, ErrorKind.NOT_FOUND)

        target_key = (
            image.thumb_key if (variant == "thumb" and image.thumb_key) else image.storage_key
        )
        mime = "image/jpeg" if variant == "thumb" and image.thumb_key else image.mime_type
        try:
            data = self._storage.read_bytes(target_key)
        except FileNotFoundError as exc:
            raise AppError(
                "IMAGE_NOT_FOUND", messages.IMAGE_NOT_FOUND, ErrorKind.NOT_FOUND
            ) from exc
        return data, mime


class PurgeExpiredUploadsUseCase:
    """PA-DIS-05: Purge expired upload image files after 30 days while keeping confirmed drafts."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        storage: DesignStoragePort,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._storage = storage
        self._clock = clock
        self._uow = uow

    def execute(self, batch_limit: int = 50) -> int:
        now = self._clock.now()
        expired = self._repo.list_expired_uploads(now, limit=batch_limit)
        purged_files = 0
        for upload in expired:
            for img in upload.images:
                for key in (img.storage_key, img.thumb_key):
                    if key:
                        try:
                            self._storage.delete_key(key)
                            purged_files += 1
                        except Exception:
                            logger.warning("Purge skipped missing file key=%s", key)
            with self._uow:
                self._repo.clear_upload_images(upload.id)
                self._uow.commit()
        return purged_files
