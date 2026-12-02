"""HU_DN_10_135: Visual analysis pipeline (BackgroundTasks, fail-closed registry, retry, reuse)."""

from __future__ import annotations

import json
import logging
import threading

from pydantic import ValidationError

from app.modules.design_intake.api.schemas import (
    DesignAnalysisDetailResponse,
    StartAnalysisResponse,
    ValidateAnalysisResponse,
)
from app.modules.design_intake.application.upload_design import (
    _require_project_member,
    build_image_dto,
)
from app.modules.design_intake.domain import messages
from app.modules.design_intake.domain.design_analysis import (
    ANALYSIS_PROMPT_VERSION,
    ANALYSIS_SCHEMA_VERSION,
    DesignAnalysis,
    DesignAnalysisStatus,
    DesignProgressStage,
    DesignUploadStatus,
    DesignValidationStatus,
    can_validate_analysis,
    compute_reuse_key,
)
from app.modules.design_intake.domain.schemas import sanitize_and_validate_analysis
from app.modules.design_intake.ports.backlog_gateway import (
    BackgroundRunner,
    DesignQuotaPort,
    InteractionRegistryPort,
    ProjectAccessPort,
)
from app.modules.design_intake.ports.design_storage import DesignSignedUrlPort, DesignStoragePort
from app.modules.design_intake.ports.design_vision_provider import (
    DesignVisionError,
    DesignVisionInvalidOutputError,
    DesignVisionProvider,
    DesignVisionTimeoutError,
)
from app.modules.design_intake.ports.draft_repository import DesignIntakeRepository
from app.shared.application.identity import CurrentUser
from app.shared.application.ports import Clock, IdGenerator, UnitOfWork
from app.shared.domain.errors import AppError, ErrorKind

logger = logging.getLogger(__name__)

# Bounded per-process concurrency semaphore for BackgroundTasks (no Celery/Redis)
_ANALYSIS_SEMAPHORE = threading.BoundedSemaphore(value=3)

_ERROR_MESSAGE_BY_CODE: dict[str, str] = {
    "NOT_A_UI": messages.NOT_A_UI,
    "AI_OUTPUT_INVALID": messages.AI_OUTPUT_INVALID,
    "AI_TIMEOUT": messages.AI_TIMEOUT,
    "DAILY_LIMIT_REACHED": messages.DAILY_LIMIT_ANALYSIS_REACHED,
    "INTERACTION_REGISTRY_FAILED": messages.INTERACTION_REGISTRY_FAILED,
}


class AnalyzeDesignUseCase:
    """HU_DN_10_135: Start visual analysis (reuse via SHA-256 or enqueue via BackgroundTasks)."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        quota: DesignQuotaPort,
        storage: DesignStoragePort,
        vision_provider: DesignVisionProvider,
        interactions: InteractionRegistryPort,
        id_gen: IdGenerator,
        clock: Clock,
        uow: UnitOfWork,
        background_runner: BackgroundRunner | None = None,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._quota = quota
        self._storage = storage
        self._vision_provider = vision_provider
        self._interactions = interactions
        self._id_gen = id_gen
        self._clock = clock
        self._uow = uow
        self._background_runner = background_runner

    def execute(
        self,
        *,
        project_id: str,
        upload_id: str,
        actor: CurrentUser,
        force_new: bool = False,
    ) -> tuple[StartAnalysisResponse, int]:
        _require_project_member(self._projects, project_id, actor)

        upload = self._repo.get_upload(upload_id)
        if upload is None or upload.project_id != project_id:
            raise AppError("UPLOAD_NOT_FOUND", messages.UPLOAD_NOT_FOUND, ErrorKind.NOT_FOUND)
        if not upload.images:
            raise AppError(
                "UPLOAD_NOT_FOUND",
                messages.MIN_IMAGES_REQUIRED,
                ErrorKind.UNPROCESSABLE,
            )

        ordered_hashes = [img.sha256 for img in sorted(upload.images, key=lambda x: x.seq)]
        reuse_key = compute_reuse_key(ordered_hashes, ANALYSIS_PROMPT_VERSION)

        # DIS-10: Content-based reuse (returns 200 without consuming quota)
        if not force_new:
            existing = self._repo.find_done_analysis_by_reuse_key(project_id, reuse_key)
            if existing is not None:
                return (
                    StartAnalysisResponse(
                        analysis_id=existing.id,
                        upload_id=existing.upload_id,
                        status=existing.status.value,
                        reused=True,
                        message=messages.ANALYSIS_REUSED,
                    ),
                    200,
                )

        # Check and consume atomic daily quota (user + project) BEFORE provider dispatch
        self._quota.check_and_consume_analysis_quota(user_id=actor.id, project_id=project_id)

        # Fail-closed interaction registry (DA-13-10): if registry fails, request fails cleanly
        try:
            interaction_id = self._interactions.start_pending(
                user_id=actor.id,
                project_id=project_id,
                source="DESIGN_ANALYSIS",
                request_text=(
                    f"design_upload:{upload_id} images:{len(upload.images)} "
                    f"prompt:{ANALYSIS_PROMPT_VERSION}"
                ),
            )
        except Exception as exc:
            logger.exception("Fail-closed interaction registration failed: %s", exc)
            raise AppError(
                "INTERACTION_REGISTRY_FAILED",
                messages.INTERACTION_REGISTRY_FAILED,
                ErrorKind.UNAVAILABLE,
            ) from exc

        now = self._clock.now()
        analysis_id = self._id_gen.generate()
        analysis = DesignAnalysis(
            id=analysis_id,
            upload_id=upload.id,
            project_id=project_id,
            requested_by=actor.id,
            status=DesignAnalysisStatus.PENDING,
            progress_stage=DesignProgressStage.PREPROCESSING,
            reuse_key=reuse_key,
            prompt_version=ANALYSIS_PROMPT_VERSION,
            schema_version=ANALYSIS_SCHEMA_VERSION,
            result=None,
            validation_status=DesignValidationStatus.PENDING_VALIDATION,
            validated_by=None,
            validated_at=None,
            error_code=None,
            interaction_id=interaction_id,
            created_at=now,
        )

        with self._uow:
            self._repo.save_analysis(analysis)
            self._repo.update_upload_status(upload.id, DesignUploadStatus.ANALYZING.value)
            self._uow.commit()

        if self._background_runner is not None:
            self._background_runner(lambda: self.run_worker(analysis_id))
        else:
            self.run_worker(analysis_id)

        return (
            StartAnalysisResponse(
                analysis_id=analysis_id,
                upload_id=upload.id,
                status=DesignAnalysisStatus.PENDING.value,
                reused=False,
                message=messages.ANALYSIS_ENQUEUED,
            ),
            202,
        )

    def run_worker(self, analysis_id: str) -> None:
        """Background pipeline: load images -> Gemini multimodal (1 retry) -> validate -> save."""
        with _ANALYSIS_SEMAPHORE:
            analysis = self._repo.get_analysis(analysis_id)
            if analysis is None:
                return
            upload = self._repo.get_upload(analysis.upload_id)
            if upload is None:
                self._mark_failed(analysis, "UPLOAD_NOT_FOUND", latency_ms=0)
                return

            try:
                analysis.status = DesignAnalysisStatus.PROCESSING
                analysis.progress_stage = DesignProgressStage.PREPROCESSING
                with self._uow:
                    self._repo.update_analysis(analysis)
                    self._uow.commit()

                # Load ONLY the uploaded images in sequence order (no extra project data!)
                ordered_images = sorted(upload.images, key=lambda x: x.seq)
                payload_images: list[tuple[int, bytes, str]] = []
                for img in ordered_images:
                    img_bytes = self._storage.read_bytes(img.storage_key)
                    payload_images.append((img.seq, img_bytes, img.mime_type))

                analysis.progress_stage = DesignProgressStage.ANALYZING
                with self._uow:
                    self._repo.update_analysis(analysis)
                    self._uow.commit()

                # Step 1: Call vision provider with single retry on invalid output (Part III.2)
                validated_result: dict[str, object] | None = None
                injection_flagged = False
                total_in_tokens = 0
                total_out_tokens = 0
                total_latency = 0
                last_model: str | None = None
                retry_hint: str | None = None

                for attempt in (1, 2):
                    output = self._vision_provider.analyze_images(
                        images=payload_images,
                        prompt_version=analysis.prompt_version,
                        retry_hint=retry_hint,
                    )
                    total_in_tokens += output.input_tokens
                    total_out_tokens += output.output_tokens
                    total_latency += output.latency_ms
                    last_model = output.model_id

                    try:
                        validated_result, injection_flagged = sanitize_and_validate_analysis(
                            output.raw_result
                        )
                        if analysis.interaction_id:
                            self._interactions.record_step(
                                interaction_id=analysis.interaction_id,
                                step_order=attempt,
                                step_type="DESIGN_VISION_ANALYSIS",
                                status="SUCCESS",
                                model_id=output.model_id,
                                input_tokens=output.input_tokens,
                                output_tokens=output.output_tokens,
                                latency_ms=output.latency_ms,
                            )
                        break
                    except ValidationError as verr:
                        if analysis.interaction_id:
                            self._interactions.record_step(
                                interaction_id=analysis.interaction_id,
                                step_order=attempt,
                                step_type="DESIGN_VISION_ANALYSIS",
                                status="ERROR",
                                model_id=output.model_id,
                                input_tokens=output.input_tokens,
                                output_tokens=output.output_tokens,
                                latency_ms=output.latency_ms,
                            )
                        if attempt == 1:
                            err_details = "; ".join(
                                f"{'.'.join(str(p) for p in e.get('loc', ()))}: {e.get('msg', '')}"
                                for e in verr.errors()[:5]
                            )
                            logger.warning(
                                "Design analysis attempt 1 schema error (%d): %s",
                                verr.error_count(),
                                err_details,
                            )
                            retry_hint = (
                                "La respuesta anterior no cumplió el esquema dis-analysis-v1 "
                                f"({verr.error_count()} errores: {err_details[:350]}). "
                                "Devuelve únicamente JSON válido respetando cada campo."
                            )
                            continue
                        logger.warning(
                            "Design analysis attempt 2 schema error (%d): %s",
                            verr.error_count(),
                            verr.errors()[:3],
                        )
                        raise DesignVisionInvalidOutputError(messages.AI_OUTPUT_INVALID) from verr

                assert validated_result is not None

                # Rule III.2.2: is_ui == False -> NOT_A_UI
                if not validated_result.get("is_ui", False):
                    self._mark_failed(
                        analysis,
                        "NOT_A_UI",
                        latency_ms=total_latency,
                        in_tokens=total_in_tokens,
                        out_tokens=total_out_tokens,
                        model_id=last_model,
                    )
                    return

                analysis.status = DesignAnalysisStatus.DONE
                analysis.progress_stage = None
                analysis.result = validated_result
                analysis.injection_flagged = injection_flagged
                analysis.error_code = None
                analysis.input_tokens = total_in_tokens
                analysis.output_tokens = total_out_tokens
                analysis.latency_ms = total_latency
                analysis.model_id = last_model

                if analysis.interaction_id:
                    self._interactions.complete_success(
                        interaction_id=analysis.interaction_id,
                        response_text=json.dumps(validated_result, ensure_ascii=False)[:8000],
                        model_id=last_model,
                        input_tokens=total_in_tokens,
                        output_tokens=total_out_tokens,
                        total_latency_ms=total_latency,
                    )

                with self._uow:
                    self._repo.update_analysis(analysis)
                    self._repo.update_upload_status(upload.id, DesignUploadStatus.ANALYZED.value)
                    self._uow.commit()

            except DesignVisionTimeoutError:
                self._mark_failed(analysis, "AI_TIMEOUT", latency_ms=0)
            except DesignVisionInvalidOutputError:
                self._mark_failed(analysis, "AI_OUTPUT_INVALID", latency_ms=0)
            except DesignVisionError as exc:
                self._mark_failed(analysis, exc.code, latency_ms=0)
            except Exception as exc:
                logger.exception("Unexpected error in design vision worker: %s", exc)
                self._mark_failed(analysis, "AI_OUTPUT_INVALID", latency_ms=0)

    def _mark_failed(
        self,
        analysis: DesignAnalysis,
        error_code: str,
        *,
        latency_ms: int,
        in_tokens: int = 0,
        out_tokens: int = 0,
        model_id: str | None = None,
    ) -> None:
        analysis.status = DesignAnalysisStatus.FAILED
        analysis.progress_stage = None
        analysis.error_code = error_code
        analysis.input_tokens = in_tokens
        analysis.output_tokens = out_tokens
        analysis.latency_ms = latency_ms
        if model_id is not None:
            analysis.model_id = model_id
        try:
            if analysis.interaction_id:
                self._interactions.complete_error(
                    interaction_id=analysis.interaction_id,
                    error_code=error_code,
                    total_latency_ms=latency_ms,
                )
            with self._uow:
                self._repo.update_analysis(analysis)
                self._repo.update_upload_status(analysis.upload_id, DesignUploadStatus.FAILED.value)
                self._uow.commit()
        except Exception:
            logger.exception("Failed persisting FAILED state for analysis=%s", analysis.id)


class GetDesignAnalysisUseCase:
    """HU_DN_10_135: Poll analysis status, screens/components/flows, and signed images."""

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

    def execute(
        self, *, project_id: str, analysis_id: str, actor: CurrentUser
    ) -> DesignAnalysisDetailResponse:
        _require_project_member(self._projects, project_id, actor)
        analysis = self._repo.get_analysis(analysis_id)
        if analysis is None or analysis.project_id != project_id:
            raise AppError("ANALYSIS_NOT_FOUND", messages.ANALYSIS_NOT_FOUND, ErrorKind.NOT_FOUND)
        upload = self._repo.get_upload(analysis.upload_id)
        images = (
            [
                build_image_dto(
                    img,
                    project_id=project_id,
                    signed_urls=self._signed_urls,
                    ttl_seconds=self._signed_url_ttl_seconds,
                )
                for img in upload.images
            ]
            if upload is not None
            else []
        )
        error_msg = (
            _ERROR_MESSAGE_BY_CODE.get(analysis.error_code, messages.TECHNICAL_FAILURE)
            if analysis.error_code
            else None
        )
        return DesignAnalysisDetailResponse(
            analysis_id=analysis.id,
            upload_id=analysis.upload_id,
            project_id=analysis.project_id,
            requested_by=analysis.requested_by,
            status=analysis.status.value,
            progress_stage=analysis.progress_stage.value if analysis.progress_stage else None,
            validation_status=analysis.validation_status.value,
            validated_by=analysis.validated_by,
            validated_at=analysis.validated_at,
            reuse_key=analysis.reuse_key,
            prompt_version=analysis.prompt_version,
            schema_version=analysis.schema_version,
            result=analysis.result,
            error_code=analysis.error_code,
            error_message=error_msg,
            interaction_id=analysis.interaction_id,
            injection_flagged=analysis.injection_flagged,
            input_tokens=analysis.input_tokens,
            output_tokens=analysis.output_tokens,
            latency_ms=analysis.latency_ms,
            model_id=analysis.model_id,
            created_at=analysis.created_at,
            images=images,
        )


class ValidateDesignAnalysisUseCase:
    """HU_DN_10_135: Admin or Manager validates (or rejects) a completed visual analysis."""

    def __init__(
        self,
        *,
        repo: DesignIntakeRepository,
        projects: ProjectAccessPort,
        clock: Clock,
        uow: UnitOfWork,
    ) -> None:
        self._repo = repo
        self._projects = projects
        self._clock = clock
        self._uow = uow

    def execute(
        self,
        *,
        project_id: str,
        analysis_id: str,
        actor: CurrentUser,
        approve: bool = True,
    ) -> ValidateAnalysisResponse:
        _require_project_member(self._projects, project_id, actor)
        if not can_validate_analysis(actor.role):
            raise AppError(
                "ANALYSIS_VALIDATE_FORBIDDEN",
                messages.ANALYSIS_VALIDATE_FORBIDDEN,
                ErrorKind.FORBIDDEN,
            )

        analysis = self._repo.get_analysis(analysis_id)
        if analysis is None or analysis.project_id != project_id:
            raise AppError("ANALYSIS_NOT_FOUND", messages.ANALYSIS_NOT_FOUND, ErrorKind.NOT_FOUND)
        if analysis.status != DesignAnalysisStatus.DONE or analysis.result is None:
            raise AppError(
                "ANALYSIS_INVALID_STATE",
                messages.ANALYSIS_INVALID_STATE,
                ErrorKind.CONFLICT,
            )

        now = self._clock.now()
        analysis.validation_status = (
            DesignValidationStatus.VALIDATED if approve else DesignValidationStatus.REJECTED
        )
        analysis.validated_by = actor.id
        analysis.validated_at = now
        if approve and analysis.injection_flagged:
            # Explicit human review by Admin/Manager clears the visual injection hold
            analysis.injection_flagged = False

        with self._uow:
            self._repo.update_analysis(analysis)
            self._uow.commit()

        return ValidateAnalysisResponse(
            analysis_id=analysis.id,
            validation_status=analysis.validation_status.value,
            validated_by=analysis.validated_by,
            validated_at=analysis.validated_at,
            message=messages.ANALYSIS_VALIDATED if approve else messages.ANALYSIS_REJECTED,
        )
