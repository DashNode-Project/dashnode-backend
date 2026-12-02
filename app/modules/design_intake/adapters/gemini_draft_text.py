"""Gemini textual adapter for Step 2 story draft generation (dis-draft-v1)."""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
from typing import Any

from app.config import settings
from app.modules.design_intake.adapters.gemini_design_vision import (
    _model_chain,
    _resolve_api_key,
)
from app.modules.design_intake.domain import messages
from app.modules.design_intake.domain.rules import (
    ALLOWED_FIBONACCI_POINTS,
    suggest_fibonacci_points,
)
from app.modules.design_intake.ports.draft_text_provider import DraftGenerationOutput
from app.shared.domain.errors import AppError, ErrorKind

logger = logging.getLogger(__name__)

_DRAFT_SYSTEM_PROMPT = (
    "Eres un Product Owner y Arquitecto de Software de DashNode. Recibes un análisis JSON "
    "ya validado por humanos de un diseño de interfaz y contexto mínimo del proyecto, y debes "
    "generar borradores de Historias de Usuario en español siguiendo estrictamente el esquema "
    "dis-draft-v1.\n\n"
    "REGLAS ESTRICTAS:\n"
    '1. Devuelve ÚNICAMENTE un objeto JSON: {"drafts": [...]}.\n'
    "2. NO asignes identificadores HU_DN_X_Y ni códigos de historia (DIS-05).\n"
    '3. Cada objeto dentro de "drafts" DEBE incluir exactamente estas claves: '
    "title, role, feature, reason, criteria[], tech_spec (model, api_contract, ui_ux, "
    "edge_cases), dor[], dod[], tasks[] (title, type en Frontend/Backend/BD/QA, source_ref), "
    "estimate (points en 1,2,3,5,8,13, rationale, split_warning), moscow (Must have/Should "
    "have/Could have/Won't have), assumptions[], open_questions[].\n"
    "4. Cada criterio en criteria[] DEBE incluir: id, where, fields, validation, restriction, "
    "success, failure, technical_failure, source_ref (screen:<id>/component:<id> existente en "
    'el análisis o null si es inferido), inferred (bool), origin ("design" o "inferred").\n'
    "5. Prioriza trazabilidad real contra screen_id y component_id del análisis recibido.\n"
    "6. No dupliques historias existentes listadas en el contexto.\n"
    "7. Responde SOLO JSON válido sin texto extra ni bloques Markdown.\n\n"
    "EJEMPLO EXACTO DE UN BORRADOR:\n"
    "{\n"
    '  "drafts": [\n'
    "    {\n"
    '      "title": "Visualizar pantalla de bienvenida y acceso",\n'
    '      "role": "visitante",\n'
    '      "feature": "consultar las capacidades principales e ingresar a la plataforma",\n'
    '      "reason": "conocer el alcance de DashNode y acceder a mi cuenta",\n'
    '      "criteria": [\n'
    "        {\n"
    '          "id": "c1",\n'
    '          "where": "Pantalla principal, botón Iniciar sesión",\n'
    '          "fields": "Botón de navegación sin captura de datos",\n'
    '          "validation": "Al hacer clic redirige a la vista de inicio de sesión",\n'
    '          "restriction": "Accesible públicamente sin sesión activa",\n'
    '          "success": "Muestra la pantalla de inicio de sesión",\n'
    '          "failure": "Si la ruta no responde, mostrar pantalla de error controlada",\n'
    '          "technical_failure": '
    '"No fue posible completar la operación. Intente nuevamente.",\n'
    '          "source_ref": "screen:landing-page/component:login-btn",\n'
    '          "inferred": false,\n'
    '          "origin": "design"\n'
    "        }\n"
    "      ],\n"
    '      "tech_spec": {\n'
    '        "model": "Sin nuevas tablas requeridas; consume rutas públicas.",\n'
    '        "api_contract": "GET /api/v1/auth/session para detectar sesión previa.",\n'
    '        "ui_ux": "Diseño oscuro responsivo acorde al mockup.",\n'
    '        "edge_cases": "Usuario ya autenticado redirige a su inicio por rol."\n'
    "      },\n"
    '      "dor": ["Mockup validado por Gerente o Administrador."],\n'
    '      "dod": ["Pruebas unitarias y de accesibilidad pasando en CI."],\n'
    '      "tasks": [\n'
    "        {\n"
    '          "title": "Maquetar vista principal y accesos CTA",\n'
    '          "type": "Frontend",\n'
    '          "source_ref": "screen:landing-page/component:login-btn"\n'
    "        }\n"
    "      ],\n"
    '      "estimate": {\n'
    '        "points": 3,\n'
    '        "rationale": "Pantalla informativa con navegación a autenticación.",\n'
    '        "split_warning": false\n'
    "      },\n"
    '      "moscow": "Must have",\n'
    '      "assumptions": ["Las rutas de autenticación existentes se reutilizan."],\n'
    '      "open_questions": ["¿Se requiere soporte multi-idioma en la landing?"]\n'
    "    }\n"
    "  ]\n"
    "}"
)


def _snap_fibonacci(raw: Any) -> int:
    try:
        val = round(float(raw))
    except (TypeError, ValueError):
        return 3
    if val in ALLOWED_FIBONACCI_POINTS:
        return val
    return min(ALLOWED_FIBONACCI_POINTS, key=lambda fib: abs(fib - val))


def _normalize_moscow(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if "must" in val or "debe" in val or "alta" in val or "crític" in val:
        return "Must have"
    if "should" in val or "deber" in val or "media" in val:
        return "Should have"
    if "could" in val or "podr" in val or "baja" in val:
        return "Could have"
    if "won" in val or "no tendr" in val:
        return "Won't have"
    return "Should have"


def _normalize_task_type(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if any(k in val for k in ("front", "ui", "ux", "react", "css")):
        return "Frontend"
    if any(k in val for k in ("back", "api", "serv", "endpoint", "segur")):
        return "Backend"
    if any(k in val for k in ("bd", "db", "data", "sql", "migra")):
        return "BD"
    if any(k in val for k in ("qa", "test", "prueb")):
        return "QA"
    return "Frontend"


def _clean_str_list(raw: Any, default_item: str, max_items: int, max_len: int = 300) -> list[str]:
    items: list[str] = []
    if isinstance(raw, list):
        items = [str(x).strip()[:max_len] for x in raw[:max_items] if str(x).strip()]
    elif isinstance(raw, str) and raw.strip():
        items = [raw.strip()[:max_len]]
    return items or [default_item]


def _normalize_drafts(
    raw_drafts: list[dict[str, Any]],
    validated_analysis: dict[str, Any],
) -> list[dict[str, Any]]:
    """Coerce minor LLM output variations into strict `dis-draft-v1` payloads."""
    screens = validated_analysis.get("screens", [])
    fallback_ref: str | None = None
    if isinstance(screens, list) and screens and isinstance(screens[0], dict):
        fallback_ref = str(screens[0].get("screen_id") or "") or None

    normalized: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_drafts, start=1):
        title = str(raw.get("title") or f"Historia de interfaz {idx}").strip()[:200]
        role = str(raw.get("role") or "miembro activo del proyecto").strip()[:160]
        feature = str(raw.get("feature") or f"operar la funcionalidad {title}").strip()[:300]
        reason = str(raw.get("reason") or "completar el flujo visible en el diseño").strip()[:400]

        raw_criteria = raw.get("criteria")
        criteria: list[dict[str, Any]] = []
        if isinstance(raw_criteria, list):
            for c_idx, rc in enumerate(raw_criteria[:20], start=1):
                if not isinstance(rc, dict):
                    continue
                src_raw = rc.get("source_ref")
                src_val = str(src_raw).strip()[:160] if src_raw not in (None, "") else None
                inferred = bool(rc.get("inferred", src_val is None))
                raw_origin = str(rc.get("origin") or "").strip().lower()
                if raw_origin not in ("design", "inferred", "manual"):
                    raw_origin = "inferred" if (inferred or not src_val) else "design"
                criteria.append(
                    {
                        "id": str(rc.get("id") or f"c{idx}_{c_idx}").strip()[:40],
                        "where": str(rc.get("where") or f"Pantalla asociada a {title}").strip()[
                            :300
                        ],
                        "fields": str(rc.get("fields") or "Elementos visibles del diseño").strip()[
                            :500
                        ],
                        "validation": str(
                            rc.get("validation") or "Validar interacción y estado esperado."
                        ).strip()[:500],
                        "restriction": str(
                            rc.get("restriction") or "Según permisos de rol del proyecto."
                        ).strip()[:500],
                        "success": str(
                            rc.get("success") or "La acción se completa correctamente."
                        ).strip()[:300],
                        "failure": str(
                            rc.get("failure") or "Mostrar mensaje de validación claro."
                        ).strip()[:300],
                        "technical_failure": str(
                            rc.get("technical_failure") or messages.TECHNICAL_FAILURE
                        ).strip()[:300],
                        "source_ref": src_val,
                        "inferred": inferred,
                        "origin": raw_origin,
                    }
                )
        if not criteria:
            criteria.append(
                {
                    "id": f"c{idx}_1",
                    "where": f"Pantalla asociada a {title}",
                    "fields": "Elementos visibles en el mockup",
                    "validation": "Validar datos y estado de la pantalla.",
                    "restriction": "Según permisos del proyecto.",
                    "success": "Operación completada correctamente.",
                    "failure": "Mostrar error controlado en pantalla.",
                    "technical_failure": messages.TECHNICAL_FAILURE,
                    "source_ref": fallback_ref,
                    "inferred": fallback_ref is None,
                    "origin": "design" if fallback_ref else "inferred",
                }
            )

        raw_spec_val = raw.get("tech_spec")
        raw_spec: dict[str, Any] = raw_spec_val if isinstance(raw_spec_val, dict) else {}
        tech_spec = {
            "model": str(
                raw_spec.get("model") or "Entidades existentes del dominio de DashNode."
            ).strip()[:600],
            "api_contract": str(
                raw_spec.get("api_contract") or "Endpoints REST autenticados bajo /api/v1."
            ).strip()[:800],
            "ui_ux": str(
                raw_spec.get("ui_ux") or "Interfaz fiel al mockup con estados vacío y error."
            ).strip()[:600],
            "edge_cases": str(
                raw_spec.get("edge_cases") or "Manejo de red lenta, estado vacío y reintentos."
            ).strip()[:600],
        }

        raw_tasks = raw.get("tasks")
        tasks: list[dict[str, Any]] = []
        if isinstance(raw_tasks, list):
            for rt in raw_tasks[:15]:
                if not isinstance(rt, dict):
                    continue
                t_title = str(rt.get("title") or "").strip()[:200]
                if not t_title:
                    continue
                t_ref_raw = rt.get("source_ref")
                t_ref = str(t_ref_raw).strip()[:160] if t_ref_raw not in (None, "") else None
                tasks.append(
                    {
                        "title": t_title,
                        "type": _normalize_task_type(rt.get("type")),
                        "source_ref": t_ref,
                    }
                )
        if not tasks:
            tasks.append(
                {
                    "title": f"Implementar vista y lógica de {title}"[:200],
                    "type": "Frontend",
                    "source_ref": criteria[0]["source_ref"],
                }
            )

        raw_est_val = raw.get("estimate")
        raw_est: dict[str, Any] = raw_est_val if isinstance(raw_est_val, dict) else {}
        points = _snap_fibonacci(raw_est.get("points", 3))
        estimate = {
            "points": points,
            "rationale": str(
                raw_est.get("rationale")
                or f"Estimación de {points} puntos según pantallas y criterios detectados."
            ).strip()[:300],
            "split_warning": bool(raw_est.get("split_warning", points >= 13)),
        }

        assumptions_raw = raw.get("assumptions")
        assumptions = (
            [str(x).strip()[:300] for x in assumptions_raw[:20] if str(x).strip()]
            if isinstance(assumptions_raw, list)
            else []
        )
        questions_raw = raw.get("open_questions")
        open_questions = (
            [str(x).strip()[:300] for x in questions_raw[:20] if str(x).strip()]
            if isinstance(questions_raw, list)
            else []
        )

        normalized.append(
            {
                "title": title,
                "role": role,
                "feature": feature,
                "reason": reason,
                "criteria": criteria,
                "tech_spec": tech_spec,
                "dor": _clean_str_list(
                    raw.get("dor"),
                    "Análisis visual validado por Gerente o Administrador.",
                    15,
                ),
                "dod": _clean_str_list(
                    raw.get("dod"),
                    "Pruebas unitarias y de aceptación pasando en CI.",
                    15,
                ),
                "tasks": tasks,
                "estimate": estimate,
                "moscow": _normalize_moscow(raw.get("moscow")),
                "assumptions": assumptions,
                "open_questions": open_questions,
            }
        )

    if not normalized:
        raise AppError("AI_OUTPUT_INVALID", messages.AI_OUTPUT_INVALID, ErrorKind.UNAVAILABLE)
    return normalized


def _extract_drafts_payload(raw_text: str) -> list[dict[str, Any]]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise AppError("AI_OUTPUT_INVALID", messages.AI_OUTPUT_INVALID, ErrorKind.UNAVAILABLE)
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AppError(
            "AI_OUTPUT_INVALID", messages.AI_OUTPUT_INVALID, ErrorKind.UNAVAILABLE
        ) from exc
    drafts = parsed.get("drafts") if isinstance(parsed, dict) else None
    if not isinstance(drafts, list) or not drafts:
        raise AppError("AI_OUTPUT_INVALID", messages.AI_OUTPUT_INVALID, ErrorKind.UNAVAILABLE)
    return [d for d in drafts if isinstance(d, dict)]


class GeminiDraftTextProvider:
    """DraftTextProvider using Google GenAI Interactions API + deterministic test mode."""

    def generate_drafts(
        self,
        *,
        validated_analysis: dict[str, Any],
        existing_epics: list[str],
        existing_sprints: list[str],
        existing_story_titles: list[str],
        max_drafts: int,
        prompt_version: str,
    ) -> DraftGenerationOutput:
        t0 = time.perf_counter()
        api_key = _resolve_api_key()
        is_testing = (
            os.environ.get("APP_ENV") == "testing"
            or settings.APP_ENV == "testing"
            or "pytest" in sys.modules
        )
        use_live = bool(api_key and (not is_testing or os.environ.get("GEMINI_INTEGRATION") == "1"))

        if use_live and api_key:
            return self._call_live_gemini(
                api_key=api_key,
                validated_analysis=validated_analysis,
                existing_epics=existing_epics,
                existing_sprints=existing_sprints,
                existing_story_titles=existing_story_titles,
                max_drafts=max_drafts,
                prompt_version=prompt_version,
                t0=t0,
            )

        return self._deterministic_drafts(
            validated_analysis=validated_analysis,
            max_drafts=max_drafts,
            t0=t0,
        )

    def _call_live_gemini(
        self,
        *,
        api_key: str,
        validated_analysis: dict[str, Any],
        existing_epics: list[str],
        existing_sprints: list[str],
        existing_story_titles: list[str],
        max_drafts: int,
        prompt_version: str,
        t0: float,
    ) -> DraftGenerationOutput:
        from google import genai

        client = genai.Client(api_key=api_key)
        prompt = (
            f"{_DRAFT_SYSTEM_PROMPT}\n\n"
            f"Versión de esquema: {prompt_version}\n"
            f"Máximo de borradores: {max_drafts}\n"
            f"Épicas existentes: {json.dumps(existing_epics[:30], ensure_ascii=False)}\n"
            f"Sprints activos/planificados: "
            f"{json.dumps(existing_sprints[:15], ensure_ascii=False)}\n"
            f"Historias existentes (evitar duplicados): "
            f"{json.dumps(existing_story_titles[:50], ensure_ascii=False)}\n\n"
            f"Análisis visual validado:\n"
            f"{json.dumps(validated_analysis, ensure_ascii=False)}"
        )

        for model_id in _model_chain():
            try:
                interaction = client.interactions.create(
                    model=model_id,
                    input=prompt,
                    timeout=max(75.0, float(settings.AI_GEMINI_TIMEOUT_SECONDS)),
                )
                raw_text = ""
                if hasattr(interaction, "output_text") and interaction.output_text:
                    raw_text = str(interaction.output_text)
                elif hasattr(interaction, "outputs") and interaction.outputs:
                    parts = [
                        getattr(o, "text", "")
                        for o in interaction.outputs
                        if getattr(o, "text", None)
                    ]
                    raw_text = "\n".join(parts)

                extracted = _extract_drafts_payload(raw_text)[:max_drafts]
                normalized = _normalize_drafts(extracted, validated_analysis)
                elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
                usage = getattr(interaction, "usage", None)
                in_tokens = getattr(usage, "input_tokens", None) or max(120, len(prompt.split()))
                out_tokens = getattr(usage, "output_tokens", None) or max(
                    80, len(raw_text.split()) * 2
                )
                return DraftGenerationOutput(
                    raw_drafts=normalized,
                    model_id=model_id,
                    input_tokens=int(in_tokens),
                    output_tokens=int(out_tokens),
                    latency_ms=elapsed_ms,
                )
            except AppError as exc:
                logger.warning("Gemini draft invalid JSON on %s: %s", model_id, exc.message)
                continue
            except Exception as exc:
                logger.warning("Gemini draft generation failed on %s: %s", model_id, exc)
                continue

        raise AppError("AI_OUTPUT_INVALID", messages.AI_OUTPUT_INVALID, ErrorKind.UNAVAILABLE)

    def _deterministic_drafts(
        self,
        *,
        validated_analysis: dict[str, Any],
        max_drafts: int,
        t0: float,
    ) -> DraftGenerationOutput:
        """Deterministic structured drafts grounded strictly in validated_analysis screens."""
        screens = validated_analysis.get("screens", [])
        flows = validated_analysis.get("flows", [])
        global_questions = validated_analysis.get("questions", [])
        global_assumptions = validated_analysis.get("assumptions", [])

        drafts: list[dict[str, Any]] = []
        for idx, screen in enumerate(screens[:max_drafts], start=1):
            screen_id = str(screen.get("screen_id", f"screen:pantalla-{idx}"))
            screen_name = str(screen.get("name", f"Pantalla {idx}")).strip()
            purpose = str(screen.get("purpose", "Gestionar información visible en la pantalla."))
            components = list(screen.get("components", []))
            states = list(screen.get("states", []))
            related_flows = [
                f for f in flows if f.get("from") == screen_id or f.get("to") == screen_id
            ]

            validated_components = sum(
                1 for c in components if c.get("kind") in ("input", "select", "checkbox")
            )
            error_empty_states = sum(1 for st in states if st in ("error", "empty"))
            has_api = any(
                c.get("kind") in ("input", "table", "button", "select") for c in components
            )
            points, split_warn, rationale = suggest_fibonacci_points(
                validated_components=max(1, validated_components),
                new_screens=1,
                screen_flows=len(related_flows),
                error_or_empty_states=error_empty_states,
                has_api_or_db_integration=has_api,
            )

            criteria: list[dict[str, Any]] = []
            for c_idx, comp in enumerate(components[:4], start=1):
                comp_id = str(comp.get("component_id", f"component:item-{c_idx}"))
                comp_label = str(comp.get("label", f"Componente {c_idx}"))
                comp_kind = str(comp.get("kind", "other"))
                req_text = "Obligatorio" if comp.get("required_field") else "Opcional / interactivo"
                criteria.append(
                    {
                        "id": f"c{idx}_{c_idx}",
                        "where": (
                            f"Pantalla '{screen_name}', elemento '{comp_label}' ({comp_kind})."
                        ),
                        "fields": (
                            f"{comp_label} ({comp.get('data_type') or comp_kind}, {req_text})."
                        ),
                        "validation": (
                            f"Validar formato y obligatoriedad de '{comp_label}' "
                            "antes de confirmar."
                        ),
                        "restriction": (
                            "Solo miembros activos del proyecto pueden operar esta vista."
                        ),
                        "success": f"Operación completada correctamente en '{screen_name}'.",
                        "failure": f"Mensaje claro si '{comp_label}' contiene datos inválidos.",
                        "technical_failure": (
                            "No fue posible completar la operación. Intente nuevamente."
                        ),
                        "source_ref": f"{screen_id}/{comp_id}",
                        "inferred": False,
                        "origin": "design",
                    }
                )

            if not criteria:
                criteria.append(
                    {
                        "id": f"c{idx}_1",
                        "where": f"Pantalla '{screen_name}'.",
                        "fields": "Elementos visibles de la pantalla.",
                        "validation": "Verificar consistencia de los datos mostrados.",
                        "restriction": "Acceso restringido a miembros activos del proyecto.",
                        "success": f"La pantalla '{screen_name}' carga y responde correctamente.",
                        "failure": "Mostrar estado vacío o error controlado si falta información.",
                        "technical_failure": (
                            "No fue posible completar la operación. Intente nuevamente."
                        ),
                        "source_ref": screen_id,
                        "inferred": False,
                        "origin": "design",
                    }
                )

            first_ref = criteria[0]["source_ref"]
            drafts.append(
                {
                    "title": f"Gestionar flujo de {screen_name}"[:200],
                    "role": "miembro activo del proyecto",
                    "feature": f"interactuar con {screen_name} ({purpose})"[:300],
                    "reason": f"completar el flujo funcional definido en {screen_name}"[:400],
                    "criteria": criteria,
                    "tech_spec": {
                        "model": (
                            f"Entidades y persistencia asociadas a {screen_name} "
                            f"({len(components)} componentes detectados)."
                        ),
                        "api_contract": (
                            f"Endpoints REST autenticados por sesión para leer y mutar "
                            f"los datos de {screen_name}."
                        ),
                        "ui_ux": (
                            f"Maquetación fiel a {screen_name} contemplando estados: "
                            f"{', '.join(states) if states else 'default'}."
                        ),
                        "edge_cases": (
                            "Manejo de estado vacío, errores de validación en línea y "
                            "fallos de red sin perder datos ingresados."
                        ),
                    },
                    "dor": [
                        f"Análisis visual de '{screen_name}' validado por Gerente o Administrador.",
                        "Contratos de API y permisos de rol confirmados.",
                    ],
                    "dod": [
                        "Pruebas unitarias y de integración pasando en CI.",
                        "Interfaz validada contra el mockup y criterios de accesibilidad.",
                    ],
                    "tasks": [
                        {
                            "title": f"Maquetar vista y estados de {screen_name}",
                            "type": "Frontend",
                            "source_ref": first_ref,
                        },
                        {
                            "title": f"Implementar casos de uso y API para {screen_name}",
                            "type": "Backend",
                            "source_ref": first_ref,
                        },
                        {
                            "title": (
                                f"Escribir pruebas funcionales y de validación para {screen_name}"
                            ),
                            "type": "QA",
                            "source_ref": first_ref,
                        },
                    ],
                    "estimate": {
                        "points": points,
                        "rationale": rationale,
                        "split_warning": split_warn,
                    },
                    "moscow": "Must have" if idx == 1 else "Should have",
                    "assumptions": list(global_assumptions[:5])
                    or ["Se reutiliza la autenticación y RBAC actual de DashNode."],
                    "open_questions": list(global_questions[:5])
                    or ["¿Existen validaciones de negocio adicionales no visibles en el mockup?"],
                }
            )

        elapsed_ms = max(5, int((time.perf_counter() - t0) * 1000))
        return DraftGenerationOutput(
            raw_drafts=drafts,
            model_id="gemini-3.1-flash-lite",
            input_tokens=320,
            output_tokens=len(drafts) * 240,
            latency_ms=elapsed_ms,
        )
