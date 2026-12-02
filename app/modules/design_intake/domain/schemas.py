"""Versioned AI output schemas (dis-analysis-v1, dis-draft-v1) and deterministic Markdown renderer.

Implements DIS-02, DIS-04, DIS-05, DIS-11, and Part III.1 - III.3 rules.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.design_intake.domain.rules import (
    ALLOWED_FIBONACCI_POINTS,
    scan_analysis_for_prompt_injection,
    strip_model_assigned_ids,
)

# =============================================================================
# III.1 Visual Analysis Schema (dis-analysis-v1)
# =============================================================================

ComponentKind = Literal[
    "button",
    "input",
    "select",
    "checkbox",
    "table",
    "card",
    "menu",
    "modal",
    "link",
    "text",
    "image",
    "other",
]
ScreenStateKind = Literal["empty", "error", "loading", "success", "disabled"]


class ComponentAnalysisSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_id: str = Field(pattern=r"^component:[a-z0-9-]+$", max_length=100)
    kind: ComponentKind
    label: str = Field(min_length=1, max_length=120)
    required_field: bool | None = None
    data_type: str | None = Field(default=None, max_length=60)
    image_seq: int | None = Field(default=None, ge=1, le=8)


class ScreenAnalysisSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    screen_id: str = Field(pattern=r"^screen:[a-z0-9-]+$", max_length=100)
    name: str = Field(min_length=1, max_length=80)
    purpose: str = Field(min_length=1, max_length=300)
    image_seq: int | None = Field(default=None, ge=1, le=8)
    components: list[ComponentAnalysisSchema] = Field(default_factory=list, max_length=60)
    states: list[ScreenStateKind] = Field(default_factory=list)


class ScreenFlowSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_screen: str = Field(alias="from", min_length=1, max_length=100)
    to_screen: str = Field(alias="to", min_length=1, max_length=100)
    trigger: str = Field(min_length=1, max_length=120)


class AnalysisResultSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_ui: bool
    screens: list[ScreenAnalysisSchema] = Field(default_factory=list, max_length=20)
    flows: list[ScreenFlowSchema] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list, max_length=30)
    assumptions: list[str] = Field(default_factory=list, max_length=30)
    accessibility_observations: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("questions", "assumptions", "accessibility_observations", mode="before")
    @classmethod
    def _truncate_items(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("Expected list of strings")
        return [str(v).strip()[:200] for v in value[:30] if str(v).strip()]


def sanitize_and_validate_analysis(raw_payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Apply Part III.2 server validation rules on `dis-analysis-v1`.

    Returns `(validated_dict, injection_flagged)`.
    """
    parsed = AnalysisResultSchema.model_validate(raw_payload)

    # Rule III.2.4: Guarantee unique screen_ids and unique component_ids deterministically
    seen_screens: dict[str, int] = {}
    valid_screen_ids: set[str] = set()
    cleaned_screens: list[dict[str, Any]] = []

    for screen in parsed.screens:
        base_sid = screen.screen_id
        count = seen_screens.get(base_sid, 0) + 1
        seen_screens[base_sid] = count
        final_sid = base_sid if count == 1 else f"{base_sid}-{count}"
        valid_screen_ids.add(final_sid)

        seen_comps: dict[str, int] = {}
        cleaned_comps: list[dict[str, Any]] = []
        for comp in screen.components:
            base_cid = comp.component_id
            c_count = seen_comps.get(base_cid, 0) + 1
            seen_comps[base_cid] = c_count
            final_cid = base_cid if c_count == 1 else f"{base_cid}-{c_count}"
            comp_dict = comp.model_dump()
            comp_dict["component_id"] = final_cid
            comp_dict["source_ref"] = f"{final_sid}/{final_cid}"
            cleaned_comps.append(comp_dict)

        screen_dict = screen.model_dump()
        screen_dict["screen_id"] = final_sid
        screen_dict["source_ref"] = final_sid
        screen_dict["components"] = cleaned_comps
        cleaned_screens.append(screen_dict)

    # Rule III.2.3: Flows whose from/to do not exist are discarded and turned into a question
    cleaned_flows: list[dict[str, Any]] = []
    extra_questions: list[str] = list(parsed.questions)
    for flow in parsed.flows:
        if flow.from_screen in valid_screen_ids and flow.to_screen in valid_screen_ids:
            cleaned_flows.append(flow.model_dump(by_alias=True))
        else:
            q = (
                f"¿Existe una transición desde '{flow.from_screen}' hacia '{flow.to_screen}' "
                f"al accionar '{flow.trigger}'?"
            )[:200]
            if len(extra_questions) < 30:
                extra_questions.append(q)

    result_dict: dict[str, Any] = {
        "is_ui": parsed.is_ui,
        "screens": cleaned_screens,
        "flows": cleaned_flows,
        "questions": extra_questions[:30],
        "assumptions": list(parsed.assumptions)[:30],
        "accessibility_observations": list(parsed.accessibility_observations)[:30],
    }

    # Rule III.2.5 (DIS-11): Flag visual prompt injection
    injection_flagged = scan_analysis_for_prompt_injection(result_dict)
    return result_dict, injection_flagged


# =============================================================================
# III.3 Story Draft Schema (dis-draft-v1)
# =============================================================================

MoscowLiteral = Literal["Must have", "Should have", "Could have", "Won't have"]
TaskTypeLiteral = Literal["Frontend", "Backend", "BD", "QA"]
CriterionOriginLiteral = Literal["design", "inferred", "manual"]


class DraftCriterionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=40)
    where: str = Field(min_length=1, max_length=300)
    fields: str = Field(min_length=1, max_length=500)
    validation: str = Field(min_length=1, max_length=500)
    restriction: str = Field(min_length=1, max_length=500)
    success: str = Field(min_length=1, max_length=300)
    failure: str = Field(min_length=1, max_length=300)
    technical_failure: str = Field(min_length=1, max_length=300)
    source_ref: str | None = Field(default=None, max_length=160)
    inferred: bool = False
    origin: CriterionOriginLiteral = "design"


class DraftTechSpecSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1, max_length=600)
    api_contract: str = Field(min_length=1, max_length=800)
    ui_ux: str = Field(min_length=1, max_length=600)
    edge_cases: str = Field(min_length=1, max_length=600)


class DraftTaskSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    type: TaskTypeLiteral
    source_ref: str | None = Field(default=None, max_length=160)


class DraftEstimateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    points: int
    rationale: str = Field(min_length=1, max_length=300)
    split_warning: bool = False

    @field_validator("points")
    @classmethod
    def _validate_fibonacci(cls, value: int) -> int:
        if value not in ALLOWED_FIBONACCI_POINTS:
            raise ValueError("Estimation points must be Fibonacci (1, 2, 3, 5, 8, 13).")
        return value


class DraftContentSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=160)
    feature: str = Field(min_length=1, max_length=300)
    reason: str = Field(min_length=1, max_length=400)
    criteria: list[DraftCriterionSchema] = Field(min_length=1, max_length=20)
    tech_spec: DraftTechSpecSchema
    dor: list[str] = Field(min_length=1, max_length=15)
    dod: list[str] = Field(min_length=1, max_length=15)
    tasks: list[DraftTaskSchema] = Field(min_length=1, max_length=15)
    estimate: DraftEstimateSchema
    moscow: MoscowLiteral
    assumptions: list[str] = Field(default_factory=list, max_length=20)
    open_questions: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("title", "feature", "reason", mode="before")
    @classmethod
    def _strip_ids(cls, value: Any) -> str:
        # DIS-05: Model must not assign HU_DN_X_Y identifiers
        return strip_model_assigned_ids(str(value or ""))


class DraftGenerationBundleSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drafts: list[DraftContentSchema] = Field(min_length=1, max_length=12)


# =============================================================================
# DIS-04: Deterministic Markdown Renderer & Conformance Validator
# =============================================================================

REQUIRED_MARKDOWN_HEADINGS = (
    "### Criterios de Aceptación",
    "### Especificación Técnica Extendida",
    "### Definition of Ready (DoR) & Definition of Done (DoD)",
    "### Tareas Técnicas",
    "### Supuestos y Preguntas Abiertas",
)


def _clean_single_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def render_draft_markdown(
    content: dict[str, Any],
    *,
    story_code: str | None = None,
    epic_name: str | None = None,
) -> str:
    """DIS-04: Deterministic template renderer producing DashNode HU Markdown format."""
    draft = DraftContentSchema.model_validate(content)
    header_prefix = f"{story_code} — " if story_code else ""
    epic_display = _clean_single_line(epic_name) if epic_name else "Por definir"

    lines: list[str] = [
        f"# {header_prefix}{_clean_single_line(draft.title)}",
        "",
        f"* **Épica:** {epic_display}",
        f"* **Rol:** Yo como {_clean_single_line(draft.role)}",
        f"* **Característica / Funcionalidad:** {_clean_single_line(draft.feature)}",
        f"* **Razón / Resultado:** {_clean_single_line(draft.reason)}",
        f"* **Estimación:** {draft.estimate.points} Puntos de Historia (Fibonacci)",
        f"* **Justificación de estimación:** {_clean_single_line(draft.estimate.rationale)}",
        f"* **Prioridad MoSCoW:** {draft.moscow}",
        "",
        "### Criterios de Aceptación",
        "",
    ]

    for idx, crit in enumerate(draft.criteria, start=1):
        origin_tag = (
            f"Fuente: `{crit.source_ref}`"
            if crit.source_ref and not crit.inferred
            else ("Etiqueta: `manual`" if crit.origin == "manual" else "Etiqueta: `inferido`")
        )
        lines.extend(
            [
                f"#### Criterio {idx} ({origin_tag})",
                f"1. **Dónde:** {_clean_single_line(crit.where)}",
                f"2. **Campos:** {_clean_single_line(crit.fields)}",
                f"3. **Validación:** {_clean_single_line(crit.validation)}",
                f"4. **Restricción:** {_clean_single_line(crit.restriction)}",
                f"5. **Éxito:** {_clean_single_line(crit.success)}",
                f"6. **Fallo:** {_clean_single_line(crit.failure)}",
                f"7. **Fallo técnico:** {_clean_single_line(crit.technical_failure)}",
                "",
            ]
        )

    lines.extend(
        [
            "### Especificación Técnica Extendida",
            "",
            f"* **Modelo / BD:** {_clean_single_line(draft.tech_spec.model)}",
            f"* **Contrato de API:** {_clean_single_line(draft.tech_spec.api_contract)}",
            f"* **UI/UX:** {_clean_single_line(draft.tech_spec.ui_ux)}",
            f"* **Casos de borde:** {_clean_single_line(draft.tech_spec.edge_cases)}",
            "",
            "### Definition of Ready (DoR) & Definition of Done (DoD)",
            "",
            "* **DoR:**",
        ]
    )
    for item in draft.dor:
        lines.append(f"  * {_clean_single_line(item)}")
    lines.append("* **DoD:**")
    for item in draft.dod:
        lines.append(f"  * {_clean_single_line(item)}")

    lines.extend(["", "### Tareas Técnicas", ""])
    for idx, task in enumerate(draft.tasks, start=1):
        ref_suffix = f" [Fuente: `{task.source_ref}`]" if task.source_ref else ""
        lines.append(
            f"* **T{idx}:** {_clean_single_line(task.title)} (Tipo: {task.type}){ref_suffix}"
        )

    lines.extend(["", "### Supuestos y Preguntas Abiertas", ""])
    lines.append("* **Supuestos:**")
    if draft.assumptions:
        for item in draft.assumptions:
            lines.append(f"  * {_clean_single_line(item)}")
    else:
        lines.append("  * Ninguno registrado.")

    lines.append("* **Preguntas abiertas:**")
    if draft.open_questions:
        for item in draft.open_questions:
            lines.append(f"  * {_clean_single_line(item)}")
    else:
        lines.append("  * Ninguna registrada.")

    rendered = "\n".join(lines).strip() + "\n"
    if not validate_rendered_markdown(rendered, allow_story_code=story_code is not None):
        raise ValueError("Rendered markdown failed template conformance check.")
    return rendered


def validate_rendered_markdown(markdown: str, *, allow_story_code: bool = False) -> bool:
    """Verify rendered Markdown strictly conforms to the DashNode HU template."""
    if not markdown.startswith("# "):
        return False
    for heading in REQUIRED_MARKDOWN_HEADINGS:
        if heading not in markdown:
            return False
    required_labels = (
        "**Rol:**",
        "**Característica / Funcionalidad:**",
        "**Razón / Resultado:**",
        "**Dónde:**",
        "**Campos:**",
        "**Validación:**",
        "**Restricción:**",
        "**Éxito:**",
        "**Fallo:**",
        "**Fallo técnico:**",
    )
    for label in required_labels:
        if label not in markdown:
            return False
    return not (not allow_story_code and re.search(r"\bHU_DN_\d+_\d+\b", markdown))
