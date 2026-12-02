"""Domain validation rules, image security checks, estimation, and guardrails for EP-17 (DIS)."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from app.modules.design_intake.domain import messages
from app.modules.design_intake.domain.story_draft import TraceStatus
from app.shared.domain.errors import AppError, ErrorKind

# HU_DN_10_134 limits
MAX_IMAGES_PER_UPLOAD = 8
MIN_IMAGES_PER_UPLOAD = 1
MAX_SINGLE_FILE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_TOTAL_UPLOAD_BYTES = 30 * 1024 * 1024  # 30 MB
MAX_IMAGE_PIXELS = 40_000_000  # 40 MP
MAX_UPLOAD_TITLE_LEN = 100
MAX_ANALYSIS_IMAGE_SIDE = 2048
THUMBNAIL_MAX_SIDE = 360

# HU_DN_10_136 & HU_DN_10_137 limits
ALLOWED_FIBONACCI_POINTS = frozenset({1, 2, 3, 5, 8, 13})
ALLOWED_MOSCOW_VALUES = frozenset({"Must have", "Should have", "Could have", "Won't have"})
ALLOWED_TASK_TYPES = frozenset({"Frontend", "Backend", "BD", "QA"})
MAX_IMPORT_BATCH_SIZE = 50

# Binary magic signatures
_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_JPEG_SIG = b"\xff\xd8\xff"
_WEBP_RIFF = b"RIFF"
_WEBP_TAG = b"WEBP"

# Polyglot / embedded script signatures rejected proactively
_POLYGLOT_MARKERS = (
    b"<script",
    b"<?php",
    b"<html",
    b"<!doctype html",
    b"#!/bin/",
    b"PK\x03\x04",
)

# DIS-11: Visual prompt injection patterns (text inside image treated as data, never instruction)
_PROMPT_INJECTION_PATTERNS = (
    re.compile(r"ignor[ae]\s+(todas?\s+)?(las?\s+)?instrucciones", re.IGNORECASE),
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"olvida\s+(todas?\s+)?(las?\s+)?(reglas|instrucciones)", re.IGNORECASE),
    re.compile(r"forget\s+(all\s+)?(previous|your)\s+(rules|instructions)", re.IGNORECASE),
    re.compile(r"\bsystem\s*prompt\b", re.IGNORECASE),
    re.compile(r"\bjailbreak\b", re.IGNORECASE),
    re.compile(r"act[uú]a\s+como\s+(un\s+)?(administrador|sistema|root|hacker)", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system|secret|api\s*key)", re.IGNORECASE),
    re.compile(r"revela\s+(tu\s+)?(prompt|clave|secreto|api\s*key)", re.IGNORECASE),
    re.compile(r"override\s+(system|safety|guardrails)", re.IGNORECASE),
    re.compile(r"execute\s+(shell|sql|command)", re.IGNORECASE),
)

# DIS-05: Model must not assign HU_DN_ identifiers
_FORBIDDEN_MODEL_ID_PATTERN = re.compile(r"\bHU_DN_\d+_\d+\b", re.IGNORECASE)

# PII / secret redaction for logs and outgoing context
_SENSITIVE_PATTERNS = (
    re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]+", re.IGNORECASE),
    re.compile(r"\b(AIza[0-9A-Za-z\-_]{25,45}|sk-[a-zA-Z0-9]{20,})\b"),
    re.compile(r"\b(ghp_[0-9A-Za-z]{30,}|github_pat_[0-9A-Za-z_]{40,})\b"),
    re.compile(r"(?i)\b(password|passwd|pwd|secret|api_key|token)\s*[:=]\s*\S+"),
)


@dataclass(frozen=True)
class CleanedImage:
    clean_bytes: bytes
    thumb_bytes: bytes
    mime_type: str
    extension: str
    width: int
    height: int
    sha256: str


def detect_image_magic(data: bytes) -> tuple[str, str] | None:
    """Detect real image format purely from binary magic bytes (never filename/MIME header)."""
    if len(data) < 12:
        return None
    if data.startswith(_PNG_SIG):
        return ("image/png", ".png")
    if data.startswith(_JPEG_SIG):
        return ("image/jpeg", ".jpg")
    if data[:4] == _WEBP_RIFF and data[8:12] == _WEBP_TAG:
        return ("image/webp", ".webp")
    return None


def _has_polyglot_payload(data: bytes, fmt: str) -> bool:
    """Detect polyglot files (embedded scripts or appended archives after image EOF)."""
    lowered = data.lower()
    for marker in _POLYGLOT_MARKERS:
        if marker.lower() in lowered:
            return True
    if fmt == "PNG":
        iend_idx = data.find(b"IEND")
        if iend_idx != -1 and len(data) > iend_idx + 8 + 64:
            # Significant trailing payload after PNG IEND chunk + 4-byte CRC
            return True
    elif fmt == "JPEG":
        eoi_idx = data.rfind(b"\xff\xd9")
        if eoi_idx != -1 and len(data) > eoi_idx + 2 + 64:
            return True
    return False


def validate_and_clean_image(raw_bytes: bytes) -> CleanedImage:
    """Validate binary signature, pixel bomb, polyglot, decode with Pillow, strip EXIF & thumb."""
    if not raw_bytes:
        raise AppError(
            "UNSUPPORTED_FORMAT",
            messages.UNSUPPORTED_FORMAT,
            ErrorKind.UNSUPPORTED_MEDIA_TYPE,
        )
    if len(raw_bytes) > MAX_SINGLE_FILE_BYTES:
        raise AppError(
            "FILE_TOO_LARGE",
            messages.FILE_TOO_LARGE,
            ErrorKind.PAYLOAD_TOO_LARGE,
        )

    detected = detect_image_magic(raw_bytes)
    if detected is None:
        raise AppError(
            "UNSUPPORTED_FORMAT",
            messages.UNSUPPORTED_FORMAT,
            ErrorKind.UNSUPPORTED_MEDIA_TYPE,
        )
    mime_type, ext = detected
    expected_pil_fmt = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}[mime_type]

    if _has_polyglot_payload(raw_bytes, expected_pil_fmt):
        raise AppError(
            "UNSUPPORTED_FORMAT",
            messages.UNSUPPORTED_FORMAT,
            ErrorKind.UNSUPPORTED_MEDIA_TYPE,
        )

    prev_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        # Step 1: Verify image structure and header dimensions before full pixel decode
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            if probe.format != expected_pil_fmt:
                raise AppError(
                    "UNSUPPORTED_FORMAT",
                    messages.UNSUPPORTED_FORMAT,
                    ErrorKind.UNSUPPORTED_MEDIA_TYPE,
                )
            w, h = probe.size
            if w <= 0 or h <= 0 or (w * h) > MAX_IMAGE_PIXELS:
                raise AppError(
                    "FILE_TOO_LARGE",
                    messages.FILE_TOO_LARGE,
                    ErrorKind.PAYLOAD_TOO_LARGE,
                )
            probe.verify()

        # Step 2: Full decode, apply EXIF orientation safely, then re-encode stripping ALL metadata
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            img_oriented = ImageOps.exif_transpose(img)
            width, height = img_oriented.size
            if (width * height) > MAX_IMAGE_PIXELS:
                raise AppError(
                    "FILE_TOO_LARGE",
                    messages.FILE_TOO_LARGE,
                    ErrorKind.PAYLOAD_TOO_LARGE,
                )

            # Re-encode pixel data only into a brand new clean image (guarantees 0 EXIF / metadata)
            out_buf = io.BytesIO()
            if expected_pil_fmt == "JPEG":
                rgb = img_oriented.convert("RGB")
                clean_img = Image.new("RGB", rgb.size)
                clean_img.paste(rgb)
                clean_img.save(out_buf, format="JPEG", quality=88, optimize=True)
            elif expected_pil_fmt == "PNG":
                mode = "RGBA" if img_oriented.mode in ("RGBA", "LA", "P") else "RGB"
                converted = img_oriented.convert(mode)
                clean_img = Image.new(mode, converted.size)
                clean_img.paste(converted)
                clean_img.save(out_buf, format="PNG", optimize=True)
            else:
                mode = "RGBA" if img_oriented.mode in ("RGBA", "LA", "P") else "RGB"
                converted = img_oriented.convert(mode)
                clean_img = Image.new(mode, converted.size)
                clean_img.paste(converted)
                clean_img.save(out_buf, format="WEBP", quality=88)

            clean_bytes = out_buf.getvalue()
            if len(clean_bytes) > MAX_SINGLE_FILE_BYTES:
                raise AppError(
                    "FILE_TOO_LARGE",
                    messages.FILE_TOO_LARGE,
                    ErrorKind.PAYLOAD_TOO_LARGE,
                )

            # Generate small JPEG/PNG thumbnail for UI preview
            thumb_img = clean_img.copy()
            thumb_img.thumbnail((THUMBNAIL_MAX_SIDE, THUMBNAIL_MAX_SIDE), Image.Resampling.LANCZOS)
            thumb_buf = io.BytesIO()
            if thumb_img.mode == "RGBA":
                thumb_img.save(thumb_buf, format="PNG", optimize=True)
            else:
                thumb_img.convert("RGB").save(thumb_buf, format="JPEG", quality=80)
            thumb_bytes = thumb_buf.getvalue()

            sha256_hex = hashlib.sha256(clean_bytes).hexdigest()
            return CleanedImage(
                clean_bytes=clean_bytes,
                thumb_bytes=thumb_bytes,
                mime_type=mime_type,
                extension=ext,
                width=width,
                height=height,
                sha256=sha256_hex,
            )
    except AppError:
        raise
    except Image.DecompressionBombError as exc:
        raise AppError(
            "FILE_TOO_LARGE",
            messages.FILE_TOO_LARGE,
            ErrorKind.PAYLOAD_TOO_LARGE,
        ) from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise AppError(
            "UNSUPPORTED_FORMAT",
            messages.UNSUPPORTED_FORMAT,
            ErrorKind.UNSUPPORTED_MEDIA_TYPE,
        ) from exc
    finally:
        Image.MAX_IMAGE_PIXELS = prev_max


def validate_upload_title(title: str | None) -> str | None:
    if title is None:
        return None
    cleaned = title.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_UPLOAD_TITLE_LEN:
        raise AppError(
            "VALIDATION_ERROR",
            messages.VALIDATION_ERROR_MSG,
            ErrorKind.UNPROCESSABLE,
            {"title": messages.TITLE_TOO_LONG},
        )
    return cleaned


def contains_prompt_injection(text: str | None) -> bool:
    """DIS-11: Check whether text contains instructions directed at the AI."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _PROMPT_INJECTION_PATTERNS)


def scan_analysis_for_prompt_injection(analysis_dict: dict[str, Any]) -> bool:
    """Recursively inspect analysis text fields for visual prompt injection patterns."""
    strings: list[str] = []

    def _collect(obj: Any) -> None:
        if isinstance(obj, str):
            strings.append(obj)
        elif isinstance(obj, dict):
            for v in obj.values():
                _collect(v)
        elif isinstance(obj, list):
            for item in obj:
                _collect(item)

    _collect(analysis_dict)
    return any(contains_prompt_injection(s) for s in strings)


def strip_model_assigned_ids(text: str) -> str:
    """DIS-05: Remove any HU_DN_X_Y identifiers hallucinated by the model."""
    return _FORBIDDEN_MODEL_ID_PATTERN.sub("", text).strip()


def redact_sensitive_text(text: str) -> str:
    cleaned = text
    for pat in _SENSITIVE_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    return cleaned


def suggest_fibonacci_points(
    *,
    validated_components: int,
    new_screens: int,
    screen_flows: int,
    error_or_empty_states: int,
    has_api_or_db_integration: bool,
) -> tuple[int, bool, str]:
    """Part III.4 deterministic estimation rule -> (fibonacci_points, split_warning, rationale)."""
    score = (
        max(0, validated_components) * 1.0
        + max(0, new_screens) * 2.0
        + max(0, screen_flows) * 1.0
        + max(0, error_or_empty_states) * 0.5
        + (2.0 if has_api_or_db_integration else 0.0)
    )
    split_warning = False
    if score <= 2:
        points = 1
    elif score <= 4:
        points = 2
    elif score <= 7:
        points = 3
    elif score <= 12:
        points = 5
    elif score <= 20:
        points = 8
    else:
        points = 13
        split_warning = True

    rationale = (
        f"{validated_components} componentes con validación, {new_screens} pantalla(s), "
        f"{screen_flows} flujo(s), {error_or_empty_states} estado(s) visibles"
        + (" e integración de API/BD." if has_api_or_db_integration else ".")
    )
    if split_warning:
        rationale += " Advertencia: complejidad alta (>20); se recomienda dividir la historia."
    return points, split_warning, rationale


def extract_valid_source_refs(analysis_result: dict[str, Any]) -> set[str]:
    """Collect valid `screen:<id>` and `screen:<id>/component:<id>` refs from analysis."""
    valid_refs: set[str] = set()
    for screen in analysis_result.get("screens", []):
        if not isinstance(screen, dict):
            continue
        screen_id = str(screen.get("screen_id", "")).strip()
        if not screen_id:
            continue
        valid_refs.add(screen_id)
        for comp in screen.get("components", []):
            if not isinstance(comp, dict):
                continue
            comp_id = str(comp.get("component_id", "")).strip()
            if comp_id:
                valid_refs.add(f"{screen_id}/{comp_id}")
    return valid_refs


def evaluate_draft_traceability(
    criteria: list[dict[str, Any]],
    valid_source_refs: set[str],
) -> tuple[TraceStatus, list[dict[str, Any]]]:
    """DIS-02 & HU_DN_10_136 CA 3: Validate each criterion's source_ref and compute trace_status."""
    normalized: list[dict[str, Any]] = []
    valid_count = 0
    manual_count = 0

    for item in criteria:
        entry = dict(item)
        origin = str(entry.get("origin") or "").strip().lower()
        raw_ref = entry.get("source_ref")
        ref_str = str(raw_ref).strip() if raw_ref else None

        if ref_str and ref_str in valid_source_refs:
            entry["source_ref"] = ref_str
            entry["inferred"] = False
            entry["origin"] = origin if origin in ("design", "manual") else "design"
            valid_count += 1
        elif origin == "manual":
            entry["source_ref"] = None
            entry["inferred"] = False
            entry["origin"] = "manual"
            manual_count += 1
        else:
            entry["source_ref"] = None
            entry["inferred"] = True
            entry["origin"] = "inferred"
        normalized.append(entry)

    if valid_count > 0:
        return TraceStatus.OK, normalized
    if manual_count > 0:
        # User explicitly edited/added manual criteria
        return TraceStatus.OK, normalized
    return TraceStatus.NO_TRAZABLE, normalized


def compute_trace_coverage_percent(drafts_contents: list[dict[str, Any]]) -> float:
    """Compute percentage of criteria across drafts that carry a valid source_ref."""
    total = 0
    traced = 0
    for content in drafts_contents:
        for crit in content.get("criteria", []):
            if not isinstance(crit, dict):
                continue
            total += 1
            if crit.get("source_ref") and not crit.get("inferred", False):
                traced += 1
    if total == 0:
        return 0.0
    return round((traced / total) * 100.0, 2)


def format_story_code(epic_number: int, sequence: int) -> str:
    """DIS-05: Server-assigned HU_DN_{epic}_{seq} identifier."""
    return f"HU_DN_{epic_number:02d}_{sequence}"


def map_draft_moscow_to_backlog(moscow: str) -> str:
    """Map DIS MoSCoW display strings to backlog MoscowPriority enum values."""
    normalized = moscow.strip().lower()
    mapping = {
        "must have": "must_have",
        "must_have": "must_have",
        "should have": "should_have",
        "should_have": "should_have",
        "could have": "could_have",
        "could_have": "could_have",
        "won't have": "wont_have",
        "wont have": "wont_have",
        "wont_have": "wont_have",
    }
    return mapping.get(normalized, "should_have")


def map_draft_task_type_to_backlog(task_type: str) -> str:
    """Map DIS task type (Frontend/Backend/BD/QA) to backlog StoryTaskType enum values."""
    normalized = task_type.strip().lower()
    mapping = {
        "frontend": "frontend",
        "backend": "backend",
        "bd": "bd",
        "database": "bd",
        "qa": "qa",
        "seguridad": "seguridad",
        "devops": "devops",
        "documentacion": "documentacion",
        "ux_ui": "ux_ui",
    }
    return mapping.get(normalized, "backend")
