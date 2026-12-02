"""Literal user-facing Spanish messages for EP-17 Design Intake (HU_DN_10_134..139)."""

# Common
TECHNICAL_FAILURE = "No fue posible completar la operación. Intente nuevamente."
LOAD_FAILURE = "No fue posible cargar la información. Intente nuevamente."
VALIDATION_ERROR_MSG = "Parámetros no válidos."
NOT_PROJECT_MEMBER = "No tiene permisos para acceder a este proyecto."
PROJECT_NOT_FOUND = "Proyecto no encontrado."
UPLOAD_NOT_FOUND = "Carga de diseño no encontrada."
IMAGE_NOT_FOUND = "Imagen de diseño no encontrada."
ANALYSIS_NOT_FOUND = "Análisis de diseño no encontrado."
DRAFT_NOT_FOUND = "Borrador de historia no encontrado."

# HU_DN_10_134 — Upload images
UPLOAD_SUCCESS = "Diseño cargado correctamente."
UNSUPPORTED_FORMAT = "El archivo no tiene un formato admitido."
FILE_TOO_LARGE = "El archivo supera el tamaño máximo permitido."
TOO_MANY_IMAGES = "Puede subir hasta 8 imágenes por análisis."
MIN_IMAGES_REQUIRED = "Debe subir al menos una imagen de interfaz."
SENSITIVE_CONFIRMATION_REQUIRED = "Debe confirmar que las imágenes no contienen datos sensibles."
TITLE_TOO_LONG = "El título no puede superar los 100 caracteres."
INVALID_SIGNED_URL = "La URL firmada no es válida o ha expirado."

# HU_DN_10_135 — Structured UI analysis
ANALYSIS_READY = "Análisis listo. Revise las pantallas detectadas."
ANALYSIS_ENQUEUED = "Análisis iniciado. Consulte el progreso en unos momentos."
ANALYSIS_REUSED = "Se reutilizó un análisis existente para este diseño."
ANALYSIS_VALIDATED = "Análisis validado correctamente."
ANALYSIS_REJECTED = "Análisis rechazado."
ANALYSIS_VALIDATE_FORBIDDEN = "Solo un Administrador o Gerente puede validar análisis de diseño."
ANALYSIS_INVALID_STATE = "El análisis debe estar finalizado para ser validado."
DAILY_LIMIT_ANALYSIS_REACHED = "Alcanzó el límite diario de análisis de diseño."
AI_OUTPUT_INVALID = "El servicio de IA no pudo procesar la solicitud."
AI_TIMEOUT = "El análisis excedió el tiempo de espera."
NOT_A_UI = "La imagen no parece una interfaz de usuario."
INTERACTION_REGISTRY_FAILED = "No fue posible registrar la interacción de IA. Intente nuevamente."

# HU_DN_10_136 — Story draft generation
DRAFTS_GENERATED_TEMPLATE = "Se generaron {count} borradores. Revise cada uno antes de confirmarlo."
ANALYSIS_NOT_VALIDATED = "El análisis no es válido para generar historias. Valídelo primero."
DAILY_LIMIT_GENERATION_REACHED = "Alcanzó el límite diario de generación de historias."
DRAFT_TEMPLATE_INVALID = "El borrador generado no cumple la plantilla del proyecto."

# HU_DN_10_137 — Review, edit, confirm, discard
DRAFT_CONFIRMED = "Borrador confirmado."
DRAFT_DISCARDED = "Borrador descartado."
DRAFT_UPDATED = "Borrador actualizado."
DRAFT_CLONED = "Se creó una nueva versión editable del borrador."
DRAFT_IMPORTED = "Este borrador ya fue importado y no puede modificarse."
DRAFT_CONFIRMED_IMMUTABLE = (
    "Un borrador confirmado no se edita; cree una nueva versión para modificarlo."
)
DRAFT_CONFIRM_FORBIDDEN = "No tiene permiso para confirmar este borrador."
DRAFT_DISCARD_FORBIDDEN = "No tiene permiso para descartar este borrador."
DRAFT_EDIT_FORBIDDEN = "No tiene permiso para editar este borrador."
DRAFT_NOT_TRACEABLE = (
    "El borrador está marcado como NO_TRAZABLE y no puede confirmarse sin editarlo."
)
VERSION_CONFLICT = "Otro usuario modificó este borrador. Actualice la vista e intente de nuevo."
INVALID_FIBONACCI = "La estimación debe usar un valor de la serie Fibonacci (1, 2, 3, 5, 8, 13)."

# HU_DN_10_138 — Placement and duplicates
PLACEMENT_SUGGESTED = "Ubicación sugerida. Puede cambiarla antes de confirmar."
NO_EPICS_FOUND = "No se encontraron épicas en este proyecto. Se sugerirá una épica nueva."
DUPLICATE_UNRESOLVED = "Duplicado con similitud alta sin resolver."
DUPLICATE_UNRESOLVED_TEMPLATE = "Duplicado con similitud {similarity:.2f} sin resolver."

# HU_DN_10_139 — Import and Markdown export
IMPORT_FORBIDDEN = "Solo un Administrador o Gerente puede importar historias al backlog."
IMPORT_SUCCESS_TEMPLATE = "Se importaron {count} historias al backlog."
IMPORT_PARTIAL_TEMPLATE = "{count} historias no se importaron: {reasons}."
IMPORT_EMPTY_SELECTION = "Debe seleccionar al menos un borrador confirmado para importar."
IMPORT_BATCH_LIMIT = "Puede importar como máximo 50 borradores por lote."
IMPORT_IDEMPOTENCY_REQUIRED = "Debe proporcionar el encabezado Idempotency-Key."
IMPORT_NOT_CONFIRMED = "El borrador debe estar en estado CONFIRMED para importarse."
IMPORT_EPIC_DELETED = "La épica seleccionada ya no existe en el proyecto."
IMPORT_SPRINT_CLOSED = "El sprint seleccionado está cerrado y no admite nuevas historias."
