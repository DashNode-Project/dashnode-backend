"""Exact Spanish literal messages for EP-18 Marketing Advisor (HU_DN_11_140 .. HU_DN_11_147)."""

from __future__ import annotations

# HU_DN_11_140 — Create query & upload assets (includes EP-11 media validation literals)
UNSUPPORTED_FORMAT = "Formato de archivo no admitido."
FILE_TOO_LARGE = "El archivo excede el tamaño máximo permitido."
VIDEO_TOO_LONG = "El video no puede superar los 60 segundos de duración."
ASSETS_COUNT_INVALID = "Debe adjuntar entre 1 y 3 archivos de imagen o video."
TOTAL_SIZE_EXCEEDED = "El tamaño total de los adjuntos no puede superar 50 MB."
BRIEF_LENGTH_INVALID = "El brief debe tener entre 20 y 2000 caracteres."
SENSITIVE_CHECK_REQUIRED = "Debe confirmar que el material no contiene datos sensibles."
PROJECT_ACCESS_DENIED = "No tiene acceso a este proyecto."
BRIEF_PII_REDACTED = "Se redactaron datos personales del brief."
QUERY_CREATED = "Consulta creada. Revise el contexto antes de solicitar la sugerencia."

# HU_DN_11_141 — Context snapshot
SELECT_AT_LEAST_ONE_FEATURE = "Seleccione al menos una funcionalidad terminada."
TOO_MANY_FEATURES = "Puede seleccionar como máximo 10 funcionalidades terminadas."
CONTEXT_TOO_LARGE = "El contexto supera el tamaño permitido. Quite funcionalidades."
CONTEXT_ALREADY_CONFIRMED = "Esta consulta ya tiene un contexto confirmado."
CONTEXT_NOT_APPLICABLE = "Esta consulta no utiliza contexto del proyecto."
CONTEXT_CONFIRMED = "Contexto confirmado. Ya puede solicitar la sugerencia."
FEATURE_NOT_COMPLETED = "Solo se pueden incluir funcionalidades terminadas del proyecto."

# HU_DN_11_142 — Asset analysis
ASSET_NOT_ANALYZABLE = "El adjunto no contiene una pieza que pueda analizarse."
VIDEO_PROCESSING_ERROR = "El video no se pudo procesar. Revise el formato y la duración."
ANALYSIS_DAILY_LIMIT_REACHED = "Alcanzó el límite diario de análisis de campañas."
ASSETS_ANALYZED = (
    "Adjuntos analizados. Revise el mensaje detectado antes de solicitar la sugerencia."
)

# HU_DN_11_143 — Bilingual suggestion
CONTEXT_CONFIRMATION_REQUIRED = (
    "Debe confirmar el contexto del proyecto antes de solicitar la sugerencia."
)
INSUFFICIENT_INFO_FOR_SUGGESTION = (
    "La información no basta para la sugerencia. Amplíe el brief o agregue funcionalidades."
)
SUGGESTION_DAILY_LIMIT_REACHED = "Alcanzó el límite diario de sugerencias."
AI_PROVIDER_ERROR = "El servicio de IA no pudo procesar la solicitud."
SUGGESTION_GENERATED = "Sugerencia generada. Revise los hallazgos de cumplimiento antes de usarla."

# HU_DN_11_144 — Market references
NO_VERIFIABLE_REFERENCES = (
    "No se encontraron referencias verificables. La sugerencia usa hipótesis."
)
REFERENCES_ADDED = "Referencias agregadas. Revise cada fuente antes de usarla."
REFERENCES_UNAVAILABLE = (
    "La búsqueda de referencias no está disponible en este momento. "
    "La sugerencia continúa sin referencias."
)

# HU_DN_11_145 — Compliance review & export
COMPLIANCE_ACK_REQUIRED = "Debe marcar la casilla de revisión para copiar o descargar."
COMPLIANCE_HIGH_WARNING = (
    "Hay hallazgos de severidad alta. Revise la sección indicada antes de usar la sugerencia."
)
SUGGESTION_READY_FOR_EXPORT = "Sugerencia lista para copiar o descargar."
SUGGESTION_NOT_FOUND = "Esta consulta aún no tiene una sugerencia generada."

# HU_DN_11_146 — History & deletion
HISTORY_EMPTY = "Este proyecto aún no tiene consultas de marketing."
QUERY_NOT_FOUND = "La consulta de marketing no existe."
ASSET_NOT_FOUND = "El adjunto solicitado no existe."
DELETE_FORBIDDEN = "Solo el autor de la consulta o un Administrador puede eliminarla."
QUERY_DELETED = "Consulta de marketing eliminada correctamente."
SIGNATURE_INVALID = "El enlace del archivo es inválido o ha expirado."

# Technical & generic fallbacks
TECHNICAL_FAILURE = "No fue posible completar la operación. Intente nuevamente."
LOAD_FAILURE = "No fue posible cargar la información. Intente nuevamente."
INTERACTION_REGISTRY_FAILED = "No fue posible registrar la interacción de IA. Intente nuevamente."
