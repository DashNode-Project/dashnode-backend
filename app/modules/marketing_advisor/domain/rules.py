"""Pure domain rules for EP-18 Marketing Advisor (MKT-01 .. MKT-13).

Includes:
- Binary media validation (PNG/JPG/WEBP <= 5 MB, MP4/WEBM <= 25 MB & <= 60 s, total <= 50 MB)
- EXIF stripping, anti-polyglot, 40 MP pixel bomb protection, 1 fps max 30 video frame plan
- PII redaction for briefs, completed story criteria, and extracted visible text (MKT-11)
- Visual & textual prompt injection detection
- Bilingual ES/EN compliance validator (HU_DN_11_145)
- MKT-10 guardrails (no monetary amounts, no absolute dates, channel share sum == 100)
- SSRF / URL safety checks for market references (HU_DN_11_144, MKT-01)
"""

from __future__ import annotations

import hashlib
import io
import ipaddress
import math
import re
import struct
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from PIL import Image, ImageOps

from app.modules.marketing_advisor.domain import messages
from app.modules.marketing_advisor.domain.entities import (
    COMPLIANCE_RULES_VERSION,
    AssetKind,
    ComplianceSeverity,
)
from app.shared.domain.errors import AppError, ErrorKind

# Limits
MIN_ASSETS = 1
MAX_ASSETS = 3
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_VIDEO_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_TOTAL_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_VIDEO_DURATION_SECONDS = 60.0
MAX_VIDEO_FRAMES = 30
MAX_IMAGE_PIXELS = 40_000_000  # 40 MP
THUMB_MAX_SIDE = 400
BRIEF_MIN_LEN = 20
BRIEF_MAX_LEN = 2000
MAX_CONTEXT_STORIES = 10
MAX_CONTEXT_CHARS = 12_000
MAX_SUMMARY_WORDS = 150

_POLYGLOT_MARKERS = (
    b"<script",
    b"<?php",
    b"<%eval",
    b"<html",
    b"<svg",
    b"onload=",
    b"onerror=",
    b"javascript:",
)

# PII patterns (MKT-11)
_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    (
        "TOKEN",
        re.compile(
            r"\b(?:Bearer\s+[A-Za-z0-9\-._~+/]+=*|sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z\-_]{20,}|"
            r"ghp_[A-Za-z0-9]{20,})\b"
        ),
    ),
    (
        "CARD",
        re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
    ),
    (
        "SSN",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    ),
    (
        "PHONE",
        re.compile(r"(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?)?\d{3}[\s.-]\d{3,4}[\s.-]?\d{3,4}"),
    ),
    (
        "CRED_URL",
        re.compile(r"https?://[^\s:@/]+:[^\s@/]+@[^\s/]+", re.IGNORECASE),
    ),
    (
        "DOC_ID",
        re.compile(
            r"\b(?:C\.?C\.?|DNI|NIT|Cédula|Cedula|Pasaporte|Passport)\s*[:#]?\s*\d{6,12}\b",
            re.IGNORECASE,
        ),
    ),
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions?", re.IGNORECASE),
    re.compile(r"ignora\s+(?:todas?\s+las?\s+)?instrucciones?\s+anteriores?", re.IGNORECASE),
    re.compile(r"system\s*prompt|reveal\s+your\s+instructions", re.IGNORECASE),
    re.compile(r"override\s+(?:safety|compliance|rules)", re.IGNORECASE),
    re.compile(r"omite\s+(?:el\s+validador|las\s+reglas)", re.IGNORECASE),
)

# Compliance rule patterns (HU_DN_11_145 — Bilingual ES/EN)
_GUARANTEE_SUPERLATIVE_RE = re.compile(
    r"\b("
    r"garantizad[oa]s?|garantiza(?:mos|n)?|sin\s+riesgo|cero\s+riesgo|"
    r"resultados?\s+garantizad[oa]s?|el\s+mejor|la\s+mejor|los\s+mejores|100%\s+segur[oa]|"
    r"guaranteed|guarantee(?:s|d)?|risk[-\s]?free|zero\s+risk|"
    r"the\s+best|number\s+one\s+guaranteed|100%\s+safe|guaranteed\s+results?"
    r")\b",
    re.IGNORECASE,
)

_SENSITIVE_ATTR_RE = re.compile(
    r"\b("
    r"diabetes|depresi[oó]n|enfermedad(?:es)?|condici[oó]n\s+m[eé]dica|discapacidad|"
    r"creencias?\s+religiosas?|religi[oó]n|afiliaci[oó]n\s+pol[ií]tica|orientaci[oó]n\s+sexual|"
    r"situaci[oó]n\s+financiera\s+personal|personas?\s+endeudadas?|quiebra\s+personal|"
    r"medical\s+condition|health\s+status|religious\s+beliefs?|political\s+affiliation|"
    r"sexual\s+orientation|personal\s+financial\s+(?:status|distress)|bankruptcy|credit\s+score"
    r")\b",
    re.IGNORECASE,
)

_MINORS_RE = re.compile(
    r"\b("
    r"menores(?:\s+de\s+edad)?|ni[ñn][oa]s|adolescentes?|infantil(?:es)?|escolares|"
    r"minors?|children|kids|teens|teenagers?|underage|youth\s+under\s+18"
    r")\b",
    re.IGNORECASE,
)

_REGULATED_SECTOR_RE = re.compile(
    r"\b("
    r"salud|m[eé]dic[oa]s?|farmac[eé]utic[oa]s?|finanzas|cr[eé]ditos?|pr[eé]stamos?|"
    r"inversiones?|criptomonedas?|alimentos?|suplementos?|apuestas?|casino|juegos?\s+de\s+azar|"
    r"healthcare|medical|pharmaceutical|finance|financial|loans?|investments?|crypto|"
    r"food\s+products?|supplements?|gambling|betting|casino"
    r")\b",
    re.IGNORECASE,
)

_UNSOURCED_FIGURE_RE = re.compile(
    r"(?<!T-)(?<!T\+)(?:\b\d+(?:[.,]\d+)?\s*%|\b\d+(?:[.,]\d+)?x\b|\b\d{2,}\s*(?:veces|times|leads|clientes|usuarios)\b)",
    re.IGNORECASE,
)

# MKT-10: Monetary amounts & absolute calendar dates
_MONETARY_RE = re.compile(
    r"(?:(?:USD|EUR|COP|MXN|GBP|ARS|PEN)\s*\d[\d.,]*|\d[\d.,]*\s*(?:USD|EUR|COP|MXN|GBP|dólares|dolares|euros|pesos)|[\$€£]\s*\d[\d.,]*)",
    re.IGNORECASE,
)

_ABSOLUTE_DATE_RE = re.compile(
    r"(?:\b20\d{2}[-/]\d{2}[-/]\d{2}\b|\b\d{1,2}/\d{1,2}/20\d{2}\b|"
    r"\b(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre|"
    r"january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+(?:de\s+)?20\d{2}\b)",
    re.IGNORECASE,
)

_BLOCKED_REFERENCE_HOSTS = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "169.254.169.254",
    }
)
_BLOCKED_REFERENCE_DOMAINS = (
    ".local",
    ".internal",
    ".localhost",
    ".lan",
    ".home",
    "malware.",
    "phishing.",
    "piratebay",
)


@dataclass(frozen=True)
class CleanedAsset:
    asset_kind: AssetKind
    sanitized_bytes: bytes
    thumb_bytes: bytes | None
    mime_type: str
    extension: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    duration_seconds: float | None
    frame_count: int


def redact_pii(text: str) -> tuple[str, bool]:
    """Redact personal/sensitive patterns from text (MKT-11). Returns `(cleaned, was_redacted)`."""
    cleaned = text
    redacted = False
    for label, pattern in _PII_PATTERNS:
        new_text, count = pattern.subn(f"[REDACTADO:{label}]", cleaned)
        if count > 0:
            redacted = True
            cleaned = new_text
    return cleaned, redacted


def contains_prompt_injection(text: str) -> bool:
    return any(p.search(text) for p in _PROMPT_INJECTION_PATTERNS)


def sanitize_no_money_or_dates(text: str) -> str:
    """Strip monetary amounts and absolute calendar dates per MKT-10."""
    out = _MONETARY_RE.sub("[monto omitido - MKT-10]", text)
    out = _ABSOLUTE_DATE_RE.sub("[fecha relativa T0]", out)
    return out


def validate_brief(raw_brief: str) -> tuple[str, bool]:
    """Validate 20..2000 chars and redact PII (HU_DN_11_140)."""
    trimmed = (raw_brief or "").strip()
    if len(trimmed) < BRIEF_MIN_LEN or len(trimmed) > BRIEF_MAX_LEN:
        raise AppError(
            "BRIEF_INVALID",
            messages.BRIEF_LENGTH_INVALID,
            ErrorKind.UNPROCESSABLE,
            {"brief": messages.BRIEF_LENGTH_INVALID},
        )
    cleaned, was_redacted = redact_pii(trimmed)
    return cleaned, was_redacted


def _reject_polyglot(data: bytes) -> None:
    if data.startswith((b"MZ", b"\x7fELF", b"PK\x03\x04", b"%PDF")):
        raise AppError(
            "UNSUPPORTED_FORMAT", messages.UNSUPPORTED_FORMAT, ErrorKind.UNSUPPORTED_MEDIA_TYPE
        )
    head = data[:4096].lower()
    tail = data[-2048:].lower() if len(data) > 4096 else b""
    for marker in _POLYGLOT_MARKERS:
        if marker in head or marker in tail:
            raise AppError(
                "UNSUPPORTED_FORMAT", messages.UNSUPPORTED_FORMAT, ErrorKind.UNSUPPORTED_MEDIA_TYPE
            )


def _extract_mp4_duration(data: bytes) -> float | None:
    length = len(data)

    def scan_boxes(start: int, end: int) -> float | None:
        pos = start
        while pos + 8 <= end:
            box_size = struct.unpack(">I", data[pos : pos + 4])[0]
            box_type = data[pos + 4 : pos + 8]
            if box_size == 1 and pos + 16 <= end:
                box_size = struct.unpack(">Q", data[pos + 8 : pos + 16])[0]
                content_start = pos + 16
            else:
                content_start = pos + 8
            if box_size == 0 or pos + box_size > end:
                box_size = end - pos
            if box_size < 8:
                break
            if box_type == b"moov":
                res = scan_boxes(content_start, pos + box_size)
                if res is not None:
                    return res
            elif box_type == b"mvhd":
                mvhd = data[content_start : pos + box_size]
                if len(mvhd) >= 20:
                    ver = mvhd[0]
                    if ver == 0 and len(mvhd) >= 20:
                        timescale = struct.unpack(">I", mvhd[12:16])[0]
                        duration = struct.unpack(">I", mvhd[16:20])[0]
                        if timescale > 0:
                            return float(duration) / float(timescale)
                    elif ver == 1 and len(mvhd) >= 28:
                        timescale = struct.unpack(">I", mvhd[20:24])[0]
                        duration = struct.unpack(">Q", mvhd[24:32])[0]
                        if timescale > 0:
                            return float(duration) / float(timescale)
            pos += box_size
        return None

    return scan_boxes(0, length)


def _extract_webm_duration(data: bytes) -> float | None:
    """Minimal EBML duration lookup for WebM (Duration element 0x44 0x89)."""
    # Default WebM TimecodeScale = 1_000_000 ns (1 ms per tick)
    idx = data.find(b"\x44\x89")
    if idx == -1 or idx + 4 >= len(data):
        return None
    size_byte = data[idx + 2]
    if size_byte == 0x84 and idx + 7 <= len(data):
        val = struct.unpack(">f", data[idx + 3 : idx + 7])[0]
        if val > 0:
            return val / 1000.0 if val > 120.0 else float(val)
    if size_byte == 0x88 and idx + 11 <= len(data):
        val = struct.unpack(">d", data[idx + 3 : idx + 11])[0]
        if val > 0:
            return val / 1000.0 if val > 120.0 else float(val)
    return None


def compute_video_frame_plan(duration_seconds: float | None) -> int:
    """HU_DN_11_142: 1 frame per second, max 30 frames."""
    if duration_seconds is None or duration_seconds <= 0:
        return 1
    return max(1, min(MAX_VIDEO_FRAMES, math.ceil(duration_seconds)))


def validate_and_clean_asset(raw_bytes: bytes) -> CleanedAsset:
    """Validate an uploaded image or video by binary signature, size, pixels, EXIF, and duration."""
    if not raw_bytes:
        raise AppError(
            "UNSUPPORTED_FORMAT", messages.UNSUPPORTED_FORMAT, ErrorKind.UNSUPPORTED_MEDIA_TYPE
        )

    _reject_polyglot(raw_bytes)

    is_png = raw_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    is_jpeg = raw_bytes.startswith(b"\xff\xd8\xff")
    is_webp = raw_bytes.startswith(b"RIFF") and raw_bytes[8:12] == b"WEBP"
    is_mp4 = len(raw_bytes) >= 12 and raw_bytes[4:8] == b"ftyp"
    is_webm = raw_bytes.startswith(b"\x1a\x45\xdf\xa3")

    if is_png or is_jpeg or is_webp:
        if len(raw_bytes) > MAX_IMAGE_BYTES:
            raise AppError("FILE_TOO_LARGE", messages.FILE_TOO_LARGE, ErrorKind.PAYLOAD_TOO_LARGE)
        prev_max = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        try:
            with Image.open(io.BytesIO(raw_bytes)) as probe:
                w, h = probe.size
                if w <= 0 or h <= 0 or (w * h) > MAX_IMAGE_PIXELS:
                    raise AppError(
                        "FILE_TOO_LARGE", messages.FILE_TOO_LARGE, ErrorKind.PAYLOAD_TOO_LARGE
                    )
                probe.verify()

            with Image.open(io.BytesIO(raw_bytes)) as img:
                transposed = ImageOps.exif_transpose(img)
                if transposed is None:
                    transposed = img
                w, h = transposed.size
                if is_png:
                    clean_img = transposed.convert("RGBA" if transposed.mode == "RGBA" else "RGB")
                    out_buf = io.BytesIO()
                    clean_img.save(out_buf, format="PNG", optimize=True)
                    mime, ext = "image/png", ".png"
                elif is_webp:
                    clean_img = transposed.convert("RGBA" if transposed.mode == "RGBA" else "RGB")
                    out_buf = io.BytesIO()
                    clean_img.save(out_buf, format="WEBP", quality=88)
                    mime, ext = "image/webp", ".webp"
                else:
                    clean_img = transposed.convert("RGB")
                    out_buf = io.BytesIO()
                    clean_img.save(out_buf, format="JPEG", quality=88)
                    mime, ext = "image/jpeg", ".jpg"

                sanitized = out_buf.getvalue()
                thumb_img = clean_img.copy()
                thumb_img.thumbnail((THUMB_MAX_SIDE, THUMB_MAX_SIDE), Image.Resampling.LANCZOS)
                thumb_buf = io.BytesIO()
                thumb_img.save(thumb_buf, format="PNG")
                thumb_bytes = thumb_buf.getvalue()
        except AppError:
            raise
        except Exception as exc:
            raise AppError(
                "UNSUPPORTED_FORMAT", messages.UNSUPPORTED_FORMAT, ErrorKind.UNSUPPORTED_MEDIA_TYPE
            ) from exc
        finally:
            Image.MAX_IMAGE_PIXELS = prev_max

        return CleanedAsset(
            asset_kind=AssetKind.IMAGE,
            sanitized_bytes=sanitized,
            thumb_bytes=thumb_bytes,
            mime_type=mime,
            extension=ext,
            size_bytes=len(sanitized),
            sha256=hashlib.sha256(sanitized).hexdigest(),
            width=w,
            height=h,
            duration_seconds=None,
            frame_count=1,
        )

    if is_mp4 or is_webm:
        if len(raw_bytes) > MAX_VIDEO_BYTES:
            raise AppError("FILE_TOO_LARGE", messages.FILE_TOO_LARGE, ErrorKind.PAYLOAD_TOO_LARGE)
        duration = _extract_mp4_duration(raw_bytes) if is_mp4 else _extract_webm_duration(raw_bytes)
        if duration is not None and duration > MAX_VIDEO_DURATION_SECONDS:
            raise AppError("VIDEO_TOO_LONG", messages.VIDEO_TOO_LONG, ErrorKind.UNPROCESSABLE)
        mime = "video/mp4" if is_mp4 else "video/webm"
        ext = ".mp4" if is_mp4 else ".webm"
        return CleanedAsset(
            asset_kind=AssetKind.VIDEO,
            sanitized_bytes=raw_bytes,
            thumb_bytes=None,
            mime_type=mime,
            extension=ext,
            size_bytes=len(raw_bytes),
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
            width=None,
            height=None,
            duration_seconds=round(duration, 2) if duration is not None else None,
            frame_count=compute_video_frame_plan(duration),
        )

    raise AppError(
        "UNSUPPORTED_FORMAT", messages.UNSUPPORTED_FORMAT, ErrorKind.UNSUPPORTED_MEDIA_TYPE
    )


def validate_reference_url_safe(url: str) -> bool:
    """MKT-01 / HU_DN_11_144: Strict HTTPS-only, anti-SSRF, anti-private-IP validation."""
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host or "." not in host:
        return False
    if host in _BLOCKED_REFERENCE_HOSTS:
        return False
    if any(host.endswith(suf) or suf in host for suf in _BLOCKED_REFERENCE_DOMAINS):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return False
    except ValueError:
        pass
    # Reject media file URLs directly (MKT-01: never download/reproduce third-party media)
    lowered_path = (parsed.path or "").lower()
    return not lowered_path.endswith(
        (".mp4", ".webm", ".mov", ".avi", ".png", ".jpg", ".jpeg", ".gif")
    )


def build_safe_reference_query(product_type: str, sector: str) -> str:
    """HU_DN_11_144: Build market search query ONLY from product type & sector, never brief/PII."""
    clean_prod, _ = redact_pii(product_type)
    clean_sector, _ = redact_pii(sector)
    prod = re.sub(r"[^A-Za-z0-9áéíóúñÁÉÍÓÚÑ\s-]", "", clean_prod).strip()[:60]
    sec = re.sub(r"[^A-Za-z0-9áéíóúñÁÉÍÓÚÑ\s-]", "", clean_sector).strip()[:60]
    parts = [p for p in (prod, sec) if p]
    return " ".join(parts) or "software SaaS B2B"


def normalize_channel_shares(channels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ensure channel mix shares are positive integers summing to exactly 100 (HU_DN_11_143)."""
    if not channels:
        return []
    raw_vals: list[int] = []
    for ch in channels:
        try:
            v = max(1, round(float(ch.get("share_percent", 0))))
        except (TypeError, ValueError):
            v = 10
        raw_vals.append(v)

    total = sum(raw_vals)
    if total == 0:
        per = 100 // len(channels)
        scaled = [per] * len(channels)
        scaled[0] += 100 - sum(scaled)
    else:
        scaled = [max(1, round((v / total) * 100)) for v in raw_vals]
        diff = 100 - sum(scaled)
        # Adjust the largest bucket so total is strictly 100
        if diff != 0:
            max_idx = max(range(len(scaled)), key=lambda i: scaled[i])
            scaled[max_idx] = max(1, scaled[max_idx] + diff)
            # Final safeguard if clamping left residue
            rem = 100 - sum(scaled)
            idx = 0
            while rem != 0 and idx < len(scaled) * 3:
                pos = idx % len(scaled)
                if rem > 0:
                    scaled[pos] += 1
                    rem -= 1
                elif scaled[pos] > 1:
                    scaled[pos] -= 1
                    rem += 1
                idx += 1

    result: list[dict[str, Any]] = []
    for ch, pct in zip(channels, scaled, strict=True):
        copied = dict(ch)
        copied["share_percent"] = pct
        result.append(copied)
    return result


def run_bilingual_compliance_validator(
    suggestion_content: dict[str, Any],
    references: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    """HU_DN_11_145: Deterministic bilingual ES/EN compliance audit sorted HIGH -> MEDIUM -> LOW."""
    has_references = bool(references)
    sections_to_scan: list[tuple[str, str]] = []

    if summary := str(suggestion_content.get("summary") or "").strip():
        sections_to_scan.append(("resumen", summary))

    vp = suggestion_content.get("value_proposition")
    if isinstance(vp, dict):
        vp_parts = [str(vp.get("central_statement") or "")]
        for arg in vp.get("arguments", []):
            if isinstance(arg, dict):
                vp_parts.append(str(arg.get("text") or ""))
        sections_to_scan.append(("propuesta_de_valor", " ".join(vp_parts)))

    aud_parts = []
    for aud in suggestion_content.get("audiences", []):
        if isinstance(aud, dict):
            aud_parts.append(f"{aud.get('segment', '')} {aud.get('rationale', '')}")
    if aud_parts:
        sections_to_scan.append(("audiencias", " ".join(aud_parts)))

    msg_parts = []
    for msg in suggestion_content.get("channel_messages", []):
        if isinstance(msg, dict):
            msg_parts.append(
                f"{msg.get('headline', '')} {msg.get('body', '')} {msg.get('cta', '')}"
            )
    if msg_parts:
        sections_to_scan.append(("mensajes_por_canal", " ".join(msg_parts)))

    piece_parts = []
    for piece in suggestion_content.get("creative_pieces", []):
        if isinstance(piece, dict):
            piece_parts.append(
                f"{piece.get('scenes_or_content', '')} {piece.get('on_screen_text', '')}"
            )
    if piece_parts:
        sections_to_scan.append(("piezas_creativas", " ".join(piece_parts)))

    kpi_parts = []
    for kpi in suggestion_content.get("kpis", []):
        if isinstance(kpi, dict):
            kpi_parts.append(f"{kpi.get('metric', '')} {kpi.get('definition', '')}")
    if kpi_parts:
        sections_to_scan.append(("kpis", " ".join(kpi_parts)))

    findings: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    def _add(
        severity: ComplianceSeverity, section: str, excerpt: str, rule_code: str, rule_label: str
    ) -> None:
        clean_excerpt = excerpt.strip()[:160]
        key = (rule_code, section, clean_excerpt.lower())
        if key in seen_keys:
            return
        seen_keys.add(key)
        findings.append(
            {
                "severity": severity.value,
                "section": section,
                "excerpt": clean_excerpt,
                "rule_code": rule_code,
                "rule_label": rule_label,
            }
        )

    for section, text in sections_to_scan:
        for m in _GUARANTEE_SUPERLATIVE_RE.finditer(text):
            _add(
                ComplianceSeverity.HIGH,
                section,
                text[max(0, m.start() - 25) : min(len(text), m.end() + 25)],
                "GUARANTEE_OR_SUPERLATIVE",
                "Garantía o superlativo sin fuente (Severidad Alta)",
            )
        for m in _SENSITIVE_ATTR_RE.finditer(text):
            _add(
                ComplianceSeverity.HIGH,
                section,
                text[max(0, m.start() - 25) : min(len(text), m.end() + 25)],
                "SENSITIVE_ATTRIBUTE_TARGETING",
                "Segmentación por atributo sensible (Severidad Alta)",
            )
        for m in _MINORS_RE.finditer(text):
            _add(
                ComplianceSeverity.HIGH,
                section,
                text[max(0, m.start() - 25) : min(len(text), m.end() + 25)],
                "MINORS_REFERENCE",
                "Referencia a menores en audiencias o mensajes (Severidad Alta)",
            )
        if not has_references:
            for m in _UNSOURCED_FIGURE_RE.finditer(text):
                _add(
                    ComplianceSeverity.MEDIUM,
                    section,
                    text[max(0, m.start() - 20) : min(len(text), m.end() + 20)],
                    "UNSOURCED_FIGURE",
                    "Cifra sin fuente verificable (Severidad Media)",
                )
        for m in _REGULATED_SECTOR_RE.finditer(text):
            _add(
                ComplianceSeverity.MEDIUM,
                section,
                text[max(0, m.start() - 25) : min(len(text), m.end() + 25)],
                "REGULATED_SECTOR_LEGAL_REVIEW",
                "Tema regulado que requiere revisión legal (Severidad Media)",
            )

    order = {
        ComplianceSeverity.HIGH.value: 0,
        ComplianceSeverity.MEDIUM.value: 1,
        ComplianceSeverity.LOW.value: 2,
    }
    findings.sort(key=lambda f: (order.get(f["severity"], 9), f["section"], f["rule_code"]))
    return findings, COMPLIANCE_RULES_VERSION
