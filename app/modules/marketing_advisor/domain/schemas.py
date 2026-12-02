"""Versioned AI schemas (mkt-asset-v1, mkt-suggestion-v1) and deterministic Markdown renderer."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.marketing_advisor.domain.rules import (
    MAX_SUMMARY_WORDS,
    contains_prompt_injection,
    normalize_channel_shares,
    redact_pii,
    sanitize_no_money_or_dates,
)

# =============================================================================
# 1. mkt-asset-v1 (HU_DN_11_142)
# =============================================================================


class VideoFrameReferenceSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    second: int = Field(ge=0, le=60)
    note: str = Field(min_length=1, max_length=240)


class ApparentAudienceSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1, max_length=240)
    is_hypothesis: bool = True


class AssetAnalysisResultSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analyzable: bool = True
    description: str = Field(default="", max_length=800)
    implicit_message: str = Field(default="", max_length=400)
    tone: str = Field(default="", max_length=120)
    apparent_audience: ApparentAudienceSchema | None = None
    visible_text: list[str] = Field(default_factory=list, max_length=40)
    quality_observations: list[str] = Field(default_factory=list, max_length=20)
    frame_references: list[VideoFrameReferenceSchema] = Field(default_factory=list, max_length=30)


def sanitize_and_validate_asset_analysis(
    raw_payload: dict[str, Any], *, is_video: bool
) -> tuple[dict[str, Any], bool]:
    """Validate `mkt-asset-v1`, redact PII from visible_text, and detect prompt injection."""
    parsed = AssetAnalysisResultSchema.model_validate(raw_payload)
    if not parsed.analyzable:
        return {"analyzable": False}, False

    injection_flagged = False
    redacted_texts: list[str] = []
    for txt in parsed.visible_text:
        if contains_prompt_injection(txt):
            injection_flagged = True
        cleaned, _ = redact_pii(txt)
        if cleaned.strip():
            redacted_texts.append(cleaned.strip()[:240])

    if contains_prompt_injection(parsed.description) or contains_prompt_injection(
        parsed.implicit_message
    ):
        injection_flagged = True

    audience = (
        {"description": parsed.apparent_audience.description, "is_hypothesis": True}
        if parsed.apparent_audience is not None
        else {"description": "Público general interesado en el producto", "is_hypothesis": True}
    )

    frame_refs = [f.model_dump() for f in parsed.frame_references]
    if is_video and not frame_refs:
        frame_refs = [{"second": 0, "note": "Fotograma inicial de la pieza de video."}]

    return {
        "analyzable": True,
        "description": parsed.description.strip() or "Pieza visual analizada.",
        "implicit_message": parsed.implicit_message.strip() or "Mensaje promocional del producto.",
        "tone": parsed.tone.strip() or "informativo",
        "apparent_audience": audience,
        "visible_text": redacted_texts,
        "quality_observations": [o.strip()[:240] for o in parsed.quality_observations if o.strip()],
        "frame_references": frame_refs if is_video else [],
    }, injection_flagged


# =============================================================================
# 2. mkt-suggestion-v1 (HU_DN_11_143)
# =============================================================================


class ValueArgumentSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=300)
    status: Literal["hypothesis", "verified"] = "hypothesis"


class ValuePropositionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    central_statement: str = Field(min_length=1, max_length=300)
    arguments: list[ValueArgumentSchema] = Field(min_length=1, max_length=5)


class AudienceSegmentSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment: str = Field(min_length=1, max_length=160)
    rationale: str = Field(min_length=1, max_length=300)
    is_hypothesis: bool = True


class ChannelMixItemSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str = Field(min_length=1, max_length=80)
    rationale: str = Field(min_length=1, max_length=300)
    share_percent: int = Field(ge=1, le=100)


class ChannelMessageSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str = Field(min_length=1, max_length=80)
    headline: str = Field(min_length=1, max_length=150)
    body: str = Field(min_length=1, max_length=800)
    cta: str = Field(min_length=1, max_length=80)


class CreativePieceSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: str = Field(min_length=1, max_length=100)
    max_duration_seconds: int | None = Field(default=None, ge=1, le=180)
    scenes_or_content: str = Field(min_length=1, max_length=500)
    on_screen_text: str = Field(min_length=1, max_length=300)


class RelativeCalendarPhaseSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phase: str = Field(min_length=1, max_length=120)
    offset: str = Field(min_length=1, max_length=40)
    activities: list[str] = Field(min_length=1, max_length=8)


class CampaignKpiSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str = Field(min_length=1, max_length=120)
    definition: str = Field(min_length=1, max_length=300)
    measurement_method: str = Field(min_length=1, max_length=300)
    baseline: str = Field(min_length=1, max_length=120)


class MarketingSuggestionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    insufficient_context: bool = False
    language: Literal["es", "en"] = "es"
    summary: str = Field(default="", max_length=1200)
    value_proposition: ValuePropositionSchema | None = None
    audiences: list[AudienceSegmentSchema] = Field(default_factory=list, max_length=3)
    channels: list[ChannelMixItemSchema] = Field(default_factory=list, max_length=6)
    channel_messages: list[ChannelMessageSchema] = Field(default_factory=list, max_length=6)
    creative_pieces: list[CreativePieceSchema] = Field(default_factory=list, max_length=6)
    relative_calendar: list[RelativeCalendarPhaseSchema] = Field(default_factory=list, max_length=6)
    kpis: list[CampaignKpiSchema] = Field(default_factory=list, max_length=8)
    risks: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("summary")
    @classmethod
    def _cap_summary_words(cls, value: str) -> str:
        words = value.split()
        if len(words) > MAX_SUMMARY_WORDS:
            return " ".join(words[:MAX_SUMMARY_WORDS])
        return value


def sanitize_and_validate_suggestion(
    raw_payload: dict[str, Any],
    *,
    language: str,
    headline_max: int = 90,
    body_max: int = 500,
    cta_max: int = 40,
) -> dict[str, Any]:
    """Validate `mkt-suggestion-v1` and enforce MKT-10 guardrails + channel sum == 100."""
    parsed = MarketingSuggestionSchema.model_validate(raw_payload)
    if parsed.insufficient_context:
        return {"insufficient_context": True, "language": language}

    dumped = parsed.model_dump()
    dumped["language"] = "en" if language == "en" else "es"
    dumped["summary"] = sanitize_no_money_or_dates(dumped["summary"])

    # Enforce 150-word limit after sanitization
    s_words = dumped["summary"].split()
    if len(s_words) > MAX_SUMMARY_WORDS:
        dumped["summary"] = " ".join(s_words[:MAX_SUMMARY_WORDS])

    if dumped.get("value_proposition"):
        vp = dumped["value_proposition"]
        vp["central_statement"] = sanitize_no_money_or_dates(vp["central_statement"])
        for arg in vp["arguments"]:
            arg["text"] = sanitize_no_money_or_dates(arg["text"])

    for aud in dumped["audiences"]:
        aud["segment"] = sanitize_no_money_or_dates(aud["segment"])
        aud["rationale"] = sanitize_no_money_or_dates(aud["rationale"])
        aud["is_hypothesis"] = True

    dumped["channels"] = normalize_channel_shares(dumped["channels"])
    for ch in dumped["channels"]:
        ch["rationale"] = sanitize_no_money_or_dates(ch["rationale"])

    for msg in dumped["channel_messages"]:
        msg["headline"] = sanitize_no_money_or_dates(msg["headline"])[:headline_max]
        msg["body"] = sanitize_no_money_or_dates(msg["body"])[:body_max]
        msg["cta"] = sanitize_no_money_or_dates(msg["cta"])[:cta_max]

    for piece in dumped["creative_pieces"]:
        piece["scenes_or_content"] = sanitize_no_money_or_dates(piece["scenes_or_content"])
        piece["on_screen_text"] = sanitize_no_money_or_dates(piece["on_screen_text"])

    for phase in dumped["relative_calendar"]:
        phase["phase"] = sanitize_no_money_or_dates(phase["phase"])
        phase["offset"] = sanitize_no_money_or_dates(phase["offset"])
        phase["activities"] = [sanitize_no_money_or_dates(a) for a in phase["activities"]]

    baseline_label = "baseline to measure" if dumped["language"] == "en" else "línea base a medir"
    for kpi in dumped["kpis"]:
        kpi["definition"] = sanitize_no_money_or_dates(kpi["definition"])
        kpi["measurement_method"] = sanitize_no_money_or_dates(kpi["measurement_method"])
        kpi["baseline"] = baseline_label

    dumped["risks"] = [sanitize_no_money_or_dates(r) for r in dumped["risks"]]
    return dumped


# =============================================================================
# 3. Deterministic Markdown Renderer (HU_DN_11_145)
# =============================================================================

REQUIRED_MD_MARKERS_ES = (
    "Sugerencia de campaña generada por IA no verificada",
    "## Resumen",
    "## Propuesta de valor",
    "## Audiencias",
    "## Canales y mezcla",
    "## Mensajes por canal",
    "## Piezas creativas",
    "## Calendario relativo",
    "## KPIs",
    "## Riesgos y cumplimiento",
)

REQUIRED_MD_MARKERS_EN = (
    "Unverified AI-generated campaign suggestion",
    "## Summary",
    "## Value Proposition",
    "## Audiences",
    "## Channels & Mix",
    "## Channel Messages",
    "## Creative Pieces",
    "## Relative Calendar",
    "## KPIs",
    "## Risks & Compliance",
)


def render_suggestion_markdown(
    content: dict[str, Any],
    *,
    compliance_findings: list[dict[str, Any]],
    references: list[dict[str, Any]],
    project_name: str,
) -> str:
    """Deterministic bilingual Markdown renderer with mandatory unverified-AI header."""
    lang = "en" if content.get("language") == "en" else "es"
    is_en = lang == "en"

    lines: list[str] = []
    if is_en:
        lines.append(f"# Campaign Suggestion — {project_name}")
        lines.append("")
        lines.append(
            "> **WARNING:** Unverified AI-generated campaign suggestion. "
            "Review all compliance findings and sources before publishing."
        )
    else:
        lines.append(f"# Sugerencia de campaña — {project_name}")
        lines.append("")
        lines.append(
            "> **ADVERTENCIA:** Sugerencia de campaña generada por IA no verificada. "
            "Revise todos los hallazgos de cumplimiento y las fuentes antes de usarla."
        )

    lines.append("")
    lines.append("## Summary" if is_en else "## Resumen")
    lines.append(str(content.get("summary") or ""))

    lines.append("")
    lines.append("## Value Proposition" if is_en else "## Propuesta de valor")
    vp = content.get("value_proposition") or {}
    lines.append(f"- **{vp.get('central_statement', '')}**")
    for arg in vp.get("arguments", []):
        tag = (
            ("Verified" if arg.get("status") == "verified" else "Hypothesis")
            if is_en
            else ("Dato verificado" if arg.get("status") == "verified" else "Hipótesis")
        )
        lines.append(f"  - [{tag}] {arg.get('text', '')}")

    lines.append("")
    lines.append("## Audiences" if is_en else "## Audiencias")
    hyp_tag = "Hypothesis" if is_en else "Hipótesis"
    for aud in content.get("audiences", []):
        lines.append(f"- **{aud.get('segment', '')}** ({hyp_tag}): {aud.get('rationale', '')}")

    lines.append("")
    lines.append("## Channels & Mix" if is_en else "## Canales y mezcla")
    for ch in content.get("channels", []):
        lines.append(
            f"- **{ch.get('channel', '')}** ({ch.get('share_percent', 0)}%): "
            f"{ch.get('rationale', '')}"
        )

    lines.append("")
    lines.append("## Channel Messages" if is_en else "## Mensajes por canal")
    for msg in content.get("channel_messages", []):
        lines.append(f"### {msg.get('channel', '')}")
        lines.append(f"- **{'Headline' if is_en else 'Titular'}:** {msg.get('headline', '')}")
        lines.append(f"- **{'Body' if is_en else 'Texto'}:** {msg.get('body', '')}")
        lines.append(f"- **CTA:** {msg.get('cta', '')}")

    lines.append("")
    lines.append("## Creative Pieces" if is_en else "## Piezas creativas")
    for piece in content.get("creative_pieces", []):
        dur = (
            f" (max {piece['max_duration_seconds']}s)" if piece.get("max_duration_seconds") else ""
        )
        lines.append(f"- **{piece.get('format', '')}{dur}**")
        lines.append(f"  - {piece.get('scenes_or_content', '')}")
        lines.append(
            f"  - {'On-screen text' if is_en else 'Texto en pantalla'}: "
            f"{piece.get('on_screen_text', '')}"
        )

    lines.append("")
    lines.append("## Relative Calendar" if is_en else "## Calendario relativo")
    for phase in content.get("relative_calendar", []):
        acts = "; ".join(phase.get("activities", []))
        lines.append(f"- **{phase.get('offset', '')} — {phase.get('phase', '')}:** {acts}")

    lines.append("")
    lines.append("## KPIs")
    for kpi in content.get("kpis", []):
        lines.append(
            f"- **{kpi.get('metric', '')}:** {kpi.get('definition', '')} | "
            f"{kpi.get('measurement_method', '')} | {kpi.get('baseline', '')}"
        )

    lines.append("")
    lines.append("## Risks & Compliance" if is_en else "## Riesgos y cumplimiento")
    for risk in content.get("risks", []):
        lines.append(f"- {risk}")
    if compliance_findings:
        for f in compliance_findings:
            lines.append(
                f"- [{f.get('severity')}] ({f.get('section')}) {f.get('rule_label')}: "
                f"«{f.get('excerpt')}»"
            )
    else:
        lines.append(
            "- No automated compliance findings triggered."
            if is_en
            else "- Sin hallazgos automáticos de cumplimiento."
        )

    if references:
        lines.append("")
        lines.append("## References" if is_en else "## Referencias")
        for ref in references:
            date_part = f" ({ref['published_at']})" if ref.get("published_at") else ""
            lines.append(
                f"- [{ref.get('title', '')}]({ref.get('url', '')}) — {ref.get('source', '')}"
                f"{date_part} [{ref.get('section', '')}]: {ref.get('summary', '')}"
            )

    lines.append("")
    return "\n".join(lines)


def validate_rendered_marketing_markdown(markdown: str, *, language: str = "es") -> bool:
    markers = REQUIRED_MD_MARKERS_EN if language == "en" else REQUIRED_MD_MARKERS_ES
    return all(marker in markdown for marker in markers)
