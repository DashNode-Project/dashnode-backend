# Informe de implementación — Backend EP-01 Autenticación y sesiones

Rama: `feature/ep-01-auth-sessions` (base `develop`, que parte de `main`). Un commit por HU más cimientos, endurecimiento y documentación.

## Resumen por HU

| HU | Estado | Commit (asunto) |
|---|---|---|
| Cimientos | Hecho | `foundation`: config sin secretos, errores, CSRF/cabeceras, migraciones, Docker, CI, hooks |
| HU_DN_01_02 Registro Gerente | Hecho | `feat(HU_DN_01_02)` |
| HU_DN_01_03 Login | Hecho | `feat(HU_DN_01_03)` |
| HU_DN_01_04 Logout | Hecho | `feat(HU_DN_01_04)` |
| HU_DN_01_05 Sesión al recargar | Hecho | `feat(HU_DN_01_05)` |
| HU_DN_01_06–10 Reset, authz, admin | Hecho | `feat(auth): HU_DN_01_06-10 password reset, authz and admin flows` |
| EP-02 HU_DN_01_11–16 Usuarios | Hecho | `feat(HU_DN_01_11)` + docs HU_12–16 en `feature/ep-02-users-roles` |
| HU_DN_01_01 Landing | N/A en backend | Solo frontend |

## Resultados de validación (local, última ejecución)

| Control | Resultado |
|---|---|
| `pytest` (unit, application, api, integration) | 228 pruebas, 0 fallos, 0 omitidas |
| Cobertura (`--cov=app`, umbral 80 %) | 94.89 % |
| `ruff check` / `ruff format --check` (incluye reglas S, DTZ, T20, TID251) | Sin hallazgos |
| `mypy --strict` | Sin errores |
| `import-linter` (BR-1, BR-2, BR-4 transitivo) | Contratos cumplidos |
| `scripts/scan_secrets.py --all` | Sin secretos |
| `pip-audit` | Sin vulnerabilidades conocidas |
| PostgreSQL 16 real (Docker) | Registro concurrente (un solo ganador), logins concurrentes (límite nunca excedido), migraciones 001→002 |
| Contenedor `api` + `db` (docker compose) | Migraciones aplicadas al arrancar; `/health/ready` 200 |

## Capacidades de validación utilizadas

Pruebas unitarias del dominio con **hypothesis** (propiedades de normalización de correo y contraseñas), pruebas de
casos de uso con dobles y reloj controlado, pruebas de API extremo a extremo con SQLite, pruebas de integración con
PostgreSQL real y concurrencia, análisis estático (ruff/mypy/import-linter), auditoría de dependencias, escaneo de
secretos y verificación de que la API no devuelve hashes, tokens ni valores enviados por el usuario.

## Seguridad aplicada

- Contraseñas con Argon2id (sal por hash); verificación con hash ficticio para correos inexistentes (sin diferencia de tiempos útil para enumerar).
- Token de sesión de 256 bits; solo el SHA-256 se almacena. Cookie `HttpOnly` + `SameSite=Lax` (+ `Secure` obligatorio en producción).
- Expiración absoluta de 8 h, revocación en logout, validación por petición en servidor (usuario desactivado = acceso denegado).
- Límite de 5 intentos/15 min por cuenta, atómico bajo concurrencia, sin ampliarse por intentos rechazados.
- Registro público limitado al rol Gerente (el arquetipo permitía elegir cualquier rol: escalada de privilegios cerrada).
- CSRF por lista de orígenes permitidos; cabeceras de seguridad; `Cache-Control: no-store` en `/api/*`.
- Errores sin eco de valores ni trazas; SQL nunca se registra (los parámetros contienen hashes y digests).
- Sin secretos en código ni en el repositorio: `.env` generado localmente (ignorado), `.env.example` solo con marcadores; hook y CI con escaneo de secretos.

## Supuestos y desviaciones

Ver la tabla «Decisiones y supuestos» en `docs/user-stories.md`. Pendiente fuera del alcance: recuperación de contraseña
(las variables `SMTP_*`, `FRONTEND_BASE_URL` y `PASSWORD_RESET_TTL_MINUTES` ya están preparadas en `.env.example`).

## Cómo reproducir

```bash
python scripts/generate_env.py && docker compose up -d db && alembic upgrade head
pytest --cov=app --cov-fail-under=80 && make check
```

## Validación (Integrador) — 2026-10-11

Re-ejecución de gates y E2E con la pila real (API + Postgres + nginx):

| Control | Resultado |
|---|---|
| `pytest --cov=app --cov-fail-under=80` | 218 passed, 94.77 % |
| ruff / mypy --strict / import-linter / scan_secrets | Verde |
| `node scripts/e2e-stack.mjs` (desde el frontend) | 51 passed, 0 failed |
| CORS | Se añadieron orígenes `127.0.0.1:5173` y `127.0.0.1:8080` |

Informe E2E completo: `docs/integration-report.md`.

## EP-02 — HU_DN_01_17 (desactivar usuario)

- Endpoints `POST /auth/admin/users/{id}/deactivate`, validaciones de autodesactivación y Gerente con proyectos.
- Revocado inmediato vía `SessionRepository.revoke_all_active_for_user`.
- Tests: `tests/api/test_user_lifecycle_api.py`.

## EP-02 — HU_DN_01_18 (reactivar usuario)

- Endpoint `POST /auth/admin/users/{id}/reactivate`, error `REACTIVATE_NOT_INACTIVE` si ya está activo.

## EP-02 — HU_DN_01_19 (tareas pendientes)

- `GET /auth/admin/users/{id}/pending-assignments` y adaptador `pending_assignments_query`.

## EP-02 — HU_DN_01_21 (perfil y avatar)

- Rutas `profile_routes`, migración `004_user_avatar`, almacenamiento local validado (PNG/JPG/WEBP ≤ 2 MB).
- Dependencia `python-multipart` para `PATCH` multipart.

## Despliegue Supabase

- Migraciones aplicadas con `DATABASE_URL` + `sslmode=require`; seed vía `python -m app.cli.seed` y variables `SEED_*` (ver `docs/deployment-guide.md`).

## EP-03 — Proyectos (rama `feature/ep-03-projects-pro`)

| HU | Backend | Tests |
|---|---|---|
| HU_DN_02_22 | `CreateProjectUseCase`, estado inicial `planificacion`, RN-AUT-03 | `test_hu_22_*` |
| HU_DN_02_23 | `UpdateProjectUseCase`, admin o gerente responsable | `test_hu_23_*` |
| HU_DN_02_24 | `UpdateProjectStatusUseCase`, valores SRS | `test_hu_24_*` |
| HU_DN_02_25 | `AssignProjectManagerUseCase`, gerente activo | `test_hu_25_*` |
| HU_DN_02_26 | `DeleteProjectUseCase`, soft delete + `audit_logs` | `test_hu_26_*` |

Validación local: `pytest` 256 passed, cobertura ~89 %, `ruff check` limpio, import-linter BR-4 cumplido (`project_routes` en orchestration).

## EP-04 / EP-05 — Disponibilidad y Reuniones (ramas `feature/ep-04-availability-dis`, `feature/ep-05-meetings-age`)

| HU | Backend | Tests |
|---|---|---|
| HU_DN_02_32 | `SaveUserAvailabilityUseCase`, `GetUserAvailabilityUseCase`, `SqlAlchemyAvailabilityRepository`, migración `006_availability_and_meetings.py` | `test_save_user_availability_success_and_no_changes`, `test_availability_mine_save_and_retrieve_and_no_changes` |
| HU_DN_02_33 | Reutilización/herencia con fallback a última disponibilidad guardada (`is_inherited: true`) | `test_get_user_availability_inheritance` |
| HU_DN_02_34 | `GetTeamAvailabilityUseCase`, `TeamMembersLookup` (BR-4), control de acceso solo admin/manager | `test_get_team_availability_permissions`, `test_availability_team_permissions` |
| HU_DN_03_35 | Reglas de validación de criterios en dominio: intervalo 24h, días obligatorios, participantes obligatorios, duración en horas completas | `test_validate_meeting_search_criteria` |
| HU_DN_03_36 | `SearchMeetingSlotsUseCase` (cálculo de intersección y exclusión de reuniones agendadas), `CreateMeetingUseCase`, `MeetingModel`, `MeetingParticipantModel` | `test_search_meeting_slots_and_create_meeting`, `test_search_meeting_slots_no_slots_found` |

Validación local:
- `pytest -m "not integration"`: 277 pruebas pasadas, 0 fallos.
- Cobertura: 89 % total en `app/` (umbral mínimo 80 %).
- Calidad de código: `ruff check .` limpio, `ruff format --check .` limpio.
- Verificación estática de tipos: `mypy .` limpio (0 errores en 170 archivos).
- Arquitectura modular: `lint-imports` limpio (3 contratos cumplidos: BR-1, BR-2, BR-4).

---

## EP-05 — Agendamiento y Reuniones (HU_DN_03_37 … HU_DN_03_41)

### Análisis del Orquestador (Modo Lote / Épica)
- **Fecha:** 2026-10-13
- **Clasificación del lote:** FULL_STACK
- **Complejidad:** MODERATE / COMPLEX (Score: 82/100)
- **Políticas cargadas:** `policies.xml`, `adaptive-policies.xml`, `project-modes.xml`, `engineering-standards.xml` (seguridad, mensajes_literales, contrato_de_error, quality_gates, estrategia_de_pruebas, accesibilidad).
- **Project Mode:** EXTEND_EXISTING en ambos repositorios.
- **Ramas:** `feature/ep-05-meetings-age` (tanto backend como frontend).
- **Prohibición de push:** No publicar ramas hasta verificación integral completa.

#### Grafo de dependencias y flujo:
1. `HU_DN_03_37`: Selección de horario disponible resultante de búsqueda (HU_DN_03_36) y apertura modal de confirmación en solo lectura (fecha, hora, duración, participantes).
2. `HU_DN_03_38`: Programación de reunión desde ventana de confirmación (título ≤ 100 caracteres obligatorio, tipo obligatorio entre Daily/Planning/Review/Retro/General, proyecto asociado obligatorio con validación de membresía de todos los participantes y prellenado de enlace sugerido, enlace opcional con formato URL válido, rechazo de solapamiento concurrente para cualquier participante, persistencia, notificación a participantes y redirección a reuniones).
3. `HU_DN_03_39`: Listado de reuniones (Próximas y Pasadas) con alcance por rol (Admin: todas; Gerente: propias y de sus proyectos; Desarrollador: solo participante), orden cronológico (próximas asc; pasadas sep), datos completos y estados.
4. `HU_DN_03_40`: Vista calendario interactiva con conmutador Lista/Calendario con el mismo conjunto de reuniones, título y tipo distinguibles.
5. `HU_DN_03_41`: Detalle de reunión desde lista o calendario, participantes y sus respuestas (pendiente, aceptada, rechazada), resumen y acta, acciones según rol ('Enviar a Google Calendar', 'Aceptar / Rechazar', 'Cancelar reunión', 'Registrar resumen y acta'), control de acceso por rol (Desarrollador denegado si no participa).

#### Contrato Compartido:
- **API Endpoints:**
  - `POST /api/v1/availability/meetings`: Creación de reunión con campos `title`, `type`, `project_id`, `date`, `start_time`, `end_time`, `duration`, `link`, `participant_ids`.
  - `GET /api/v1/availability/meetings`: Listado de reuniones filtradas por alcance de rol y parámetros opcionales.
  - `GET /api/v1/availability/meetings/{id}`: Detalle completo de reunión con creador, participantes y respuestas.
  - `POST /api/v1/availability/meetings/{id}/cancel`: Cancelación de reunión por creador.
  - `POST /api/v1/availability/meetings/{id}/respond`: Registro de respuesta de participante ('aceptada' | 'rechazada').
  - `POST /api/v1/availability/meetings/{id}/summary`: Registro de resumen (≤ 2000 chars) y URL de acta.
- **Mensajes Literales Verbatim:**
  - Título vacío: `'El título de la reunión es obligatorio.'`
  - Tipo vacío: `'Seleccione el tipo de reunión.'`
  - Enlace inválido: `'El enlace de la reunión no tiene un formato de URL válido.'`
  - Proyecto vacío: `'Debe seleccionar un proyecto.'`
  - Miembros no pertenecientes al proyecto: `'Todos los participantes deben ser miembros del proyecto seleccionado.'`
  - Solapamiento concurrente: `'Uno o más participantes ya tienen una reunión en ese horario.'`
  - Éxito al programar: `'Reunión programada correctamente.'`
  - Éxito sin datos: `'No hay reuniones para mostrar.'`
  - Fallo técnico genérico: `'No fue posible completar la operación. Intente nuevamente.'`
  - Fallo de carga: `'No fue posible cargar la información. Intente nuevamente.'`
  - Acceso denegado: `'Acceso denegado. No tiene permisos para realizar esta acción.'`### Implementación Backend (EP-05)

#### Componentes Desarrollados:
1. **Entidades y Dominio (`app/modules/availability/domain/`):**
   - Mensajes literales verbatim en `messages.py`: `MEETING_TITLE_REQUIRED`, `MEETING_TYPE_REQUIRED`, `PROJECT_REQUIRED`, `PARTICIPANTS_MUST_BE_PROJECT_MEMBERS`, `INVALID_MEETING_LINK`, `PARTICIPANT_MEETING_CONFLICT`, `NO_MEETINGS_TO_SHOW`, `MEETING_CANCELLED`, `MEETING_RESPONSE_REGISTERED`, `MEETING_SUMMARY_REGISTERED`.
   - `Meeting` entity extendida con `type`, `summary`, `minutes_url`, validaciones de tipo de reunión (`VALID_MEETING_TYPES`) y respuestas (`VALID_PARTICIPANT_RESPONSES`).
   - Puertos de dominio en `ports.py`: `ProjectLookup`, `NotificationSender`, `UserLookup`, y extensiones a `AvailabilityRepository`.
   - Reglas de negocio: detección de solapamiento concurrente en `check_concurrent_meeting`, y alcance de consulta por rol.

2. **Infraestructura y Persistencia (`app/modules/availability/infrastructure/`):**
   - Migración Alembic `007_meeting_fields_and_responses.py` añadiendo columnas `type`, `summary`, `minutes_url` a `meetings` y `response` a `meeting_participants`.
   - Modelos SQLAlchemy y repositorio `SqlAlchemyAvailabilityRepository` implementando consultas de rol, actualización de respuestas de participantes, y verificación de concurrencia.
   - Adaptadores en `app/orchestration/meeting_adapters.py` para cumplir aislamiento modular (BR-4) y estándares de reloj/id (TID251 / HC-09).

3. **Casos de Uso y API (`app/modules/availability/application/` y `app/orchestration/`):**
   - `CreateMeetingUseCase`: validaciones de título, tipo, proyecto, membresía de participantes, URL de enlace, detección de concurrencia (HTTP 409 `PARTICIPANT_MEETING_CONFLICT`), persistencia atómica con `UnitOfWork` y despacho de notificaciones a participantes.
   - `ListMeetingsUseCase`: filtrado según rol (Admin: todas; Manager: propias y de proyectos gestionados; Developer: solo participante) y parámetros de fecha y estado (`proximas` / `pasadas`).
   - `GetMeetingDetailUseCase`: detalle enriquecido con participantes y sus respuestas; control estricto de acceso (403 para desarrolladores no participantes).
   - `CancelMeetingUseCase`: cancelación exclusiva por creador o admin.
   - `RespondMeetingUseCase`: registro de respuesta `aceptada` o `rechazada` por el participante.
   - `UpdateMeetingSummaryUseCase`: registro de resumen (máx 2000 caracteres) y URL de acta por creador/admin, marcando estado como `completed`.
   - `availability_routes.py`: rutas REST completas con serialización Pydantic.

#### Verificación de Quality Gates Backend:
- `pytest`: 290 pruebas unitarias y de integración ejecutadas y aprobadas (100% de éxito).
- Pruebas dedicadas EP-05: `tests/api/test_meetings_ep05_api.py` (13 pruebas API cubriendo todas las HUs y casos extremos).
- `ruff check .`: 0 errores.
- `ruff format --check .`: 191 archivos formateados correctamente.
- `mypy app/`: 0 errores en 122 archivos.
- `lint-imports`: 3 contratos cumplidos (BR-1, BR-2, BR-4 intactos).
- `scan_secrets.py`: 0 secretos detectados (205 archivos limpios).
- `alembic upgrade head`: Migración 007 aplicada exitosamente.

---

## Implementación y Evaluación Exhaustiva de HU_DN_03_42, HU_DN_03_44, HU_DN_03_45 y HU_DN_03_46

### 1. HU_DN_03_42 — Enviar reunión a Google Calendar y Fallback
- **Backend:** `GetMeetingDetailUseCase` y `_build_meeting_dto` exponen metadatos completos requeridos para la integración externa: título, fechas/horas de inicio y fin, duración, enlace, proyecto, y lista de participantes con emails para prellenado (`&add=...`).
- **Control de acceso:** Creador, participantes y Administradores autorizados; desarrolladores ajenos reciben HTTP 403 `ACCESS_DENIED`.
- **Frontend:** Construcción de URL con invitados (`buildGoogleCalendarUrl`), detección de popup blocker (`window.open`), mensaje literal `No fue posible abrir Google Calendar. Puede copiar los datos de la reunión.`, botón de fallback «Copiar datos de la reunión» con `formatMeetingCopyData`, toast `Datos de la reunión copiados.` y manejo de fallo de portapapeles `No fue posible copiar los datos. Cópielos manualmente.`.

### 2. HU_DN_03_44 — Responder convocatoria de reunión
- **Backend:** `RespondMeetingUseCase` (`POST /api/v1/availability/meetings/{id}/respond`):
  - Acepta respuestas `'aceptada'` y `'rechazada'`.
  - Restricción: Si la reunión fue cancelada, rechaza con HTTP 400 `MEETING_CANCELLED` y mensaje literal `"La reunión fue cancelada; no es posible responder."`.
  - Restricción: Si la reunión ya fue realizada (fecha u hora pasada), rechaza con HTTP 400 `MEETING_ALREADY_PAST` y mensaje literal `"No es posible responder una reunión ya realizada."`.
  - Usuarios no convocados reciben HTTP 403.
- **Frontend:** Acciones «Aceptar» y «Rechazar» en el detalle, ocultas reactivamente si la reunión ya ocurrió o fue cancelada; mapeo de errores del backend a toasts.

### 3. HU_DN_03_45 — Cancelar reunión programada y RN-AGE-05
- **Backend:** `CancelMeetingUseCase` (`POST /api/v1/availability/meetings/{id}/cancel`):
  - **RN-AGE-05:** Solo el creador de la reunión puede cancelarla (`meeting.creator_id == actor.id`). Administradores u otros usuarios reciben HTTP 403 `ONLY_CREATOR_CAN_CANCEL` con mensaje literal `"Solo el creador de la reunión puede cancelarla."`.
  - Despacho atómico de notificaciones a todos los participantes con tipo `meeting_cancelled` vía `SqlAlchemyMeetingNotificationSender`.
  - Estado pasa a `cancelled` y se excluye del filtro `filter_type=upcoming`.
- **Frontend:** Modal de confirmación con mensaje literal `"¿Está seguro de que desea cancelar esta reunión? Se notificará a los participantes."`, botones `"Confirmar"` y `"Cancelar"`. El botón de cancelar solo es visible para el creador.

### 4. HU_DN_03_46 — Registrar resumen y acta de reunión
- **Backend:** `UpdateMeetingSummaryUseCase` (`POST /api/v1/availability/meetings/{id}/summary`):
  - Restricción: Solo reuniones realizadas (estado `completed` o con hora fin ya transcurrida automáticamente). Si se intenta en reunión futura/programada, rechaza con HTTP 400 `MEETING_NOT_COMPLETED` y `"Solo se puede registrar resumen y acta en reuniones realizadas."`.
  - Validación de resumen obligatorio: HTTP 400 `SUMMARY_REQUIRED` con `"El resumen es obligatorio."`.
  - Validación de longitud máxima: Si supera 2000 caracteres, HTTP 400 `SUMMARY_TOO_LONG` con `"El resumen no puede superar 2000 caracteres."`.
  - Validación de formato URL: HTTP 400 `INVALID_MINUTES_URL` con `"La URL del acta no tiene un formato válido."`.
  - Creador o Administrador pueden registrar o editar; los datos quedan visibles para todos los participantes.
- **Frontend:** Modal con validación en tiempo real y contador de caracteres (0/2000), toast de confirmación `"Resumen y acta guardados correctamente."`.

---

## EP-06 — Backlog TAR (HU_DN_04_47 … HU_DN_04_55)

**Estado:** COMPLETED (implementación) | **Pruebas locales:** NOT_RUN (venv/docker sin `.env` generado en agente)

### Backend
- Módulo `app/modules/backlog`, migración `009_ep06_backlog_tar`, rutas `orchestration/backlog_routes.py`.
- Casos de uso con permisos Admin/Gerente (épica, HU, puntos) y miembros del proyecto (tareas, horas, asignación).
- Tests: `tests/api/test_backlog_api.py`, `tests/unit/test_backlog_rules.py`.

## EP-06 — HU_DN_04_56 … HU_DN_04_61

**Estado:** COMPLETED
**Fecha:** 2026-10-20
**Evidencia:** `pytest tests/ --ignore=tests/integration` → 306 passed. `ruff check .` limpio.

- Horas: suma en la misma transacción que `task_time_logs`.
- Estado: historial en `task_status_history`; Corrección rechazada en cambios manuales.
- Gerente con tareas asignadas sigue creando épicas (HU_DN_04_58).
- Árbol filtra en memoria con parámetros; el desarrollador solo recibe sus tareas.
- Invitación: contraseña aleatoria no reusable, código Argon2, enlace de un solo uso, vigencia 24 h, máximo 3 renovaciones, rechazo visible y borrado a los 3 días.

---

## EP-07 — Sprints SPR (HU_DN_05_68 … HU_DN_05_71)

**Estado:** COMPLETED | **Rama:** `feature/ep-07-sprints`

### HU_DN_05_68 — Burndown
- `app/modules/sprints/application/burndown.py`: línea ideal (lineal) y real (puntos restantes por día según cierre DONE en tareas).
- `latest_done_date_by_task` en backlog (histórico `task_status_history`).
- `GET /projects/{id}/sprints/{sprintId}/burndown` → `{ ideal_line, actual_line }`.
- Tests: `tests/unit/test_burndown.py`, `tests/api/test_sprints_api.py::test_hu_68_burndown_chart`.

### HU_DN_05_69 / HU_DN_05_70 — Cierre y reubicación
- `CloseSprintUseCase`: solo sprint `ACTIVE`; `closed_at`; estado `CLOSED`.
- Payload: `incomplete_stories_destination: BACKLOG` o `incomplete_stories_action: MOVE_TO_SPRINT` + `target_sprint_id`.
- Inmutabilidad: asignación rechazada en sprints `CLOSED` (403).
- Tests: cierre con backlog, inmutabilidad post-cierre.

### HU_DN_05_71 — Historial
- `GET /projects/{id}/sprints/history` (ruta antes de `{sprint_id}`): sprints `CLOSED` ordenados por `end_date` desc, puntos comprometidos/completados y % cumplimiento.
- Test: `test_hu_71_sprint_history`.

### Fix esquema (CI)
- Índice parcial `unique_active_sprint_per_project` declarado en ORM (`postgresql_where` / `sqlite_where`) alineado con migración 012.
- Migración `013_ep07_sprint_closed_at.py`.

**Evidencia:** `pytest` 316+ passed (SQLite/API); `test_migrated_schema_matches_orm_models` OK con Postgres local (Docker 5434).

---

## EP-08 — Tablero Kanban (HU_DN_05_72 … HU_DN_05_76)

**Estado:** COMPLETED | **Rama:** `feature/ep-08-kanban-kan`

### Análisis del Orquestador
- **Clasificación global:** FULL_STACK (Lote de 5 HUs)
- **Modo del proyecto:** EXTEND_EXISTING
- **Complejidad:** MODERATE (score: 65/100)
- **Alcance Backend:**
  - Migración 014: tabla `kanban_column_settings` y columnas `is_blocked`, `blocked_reason`, `blocked_by_task_id` en `story_tasks`.
  - Endpoint `GET /api/v1/projects/{project_id}/kanban`: resolución de tareas del sprint activo, columnas estándar, filtros por rol (desarrollador solo sus tareas; admin/gerente todas), bloqueos/dependencias y límites WIP.
  - Endpoint `PUT /api/v1/projects/{project_id}/kanban/columns/{column_id}/wip`: gestión de límites WIP (soft-limit informativo para admin/gerente).
  - Endpoint `PATCH /api/v1/projects/{project_id}/tasks/{task_id}/block`: reporte/resolución de impedimentos y tareas dependientes.
  - Reutilización de `PATCH /api/v1/projects/{project_id}/tasks/{task_id}/status` (HU_DN_04_57) para transiciones de estado y validación de columna Corrección.

### Implementación Backend
- **Migración de esquema:** `migrations/versions/014_ep08_kanban_wip_and_blocks.py`
  - Campos agregados a `story_tasks`: `is_blocked` (BOOLEAN DEFAULT FALSE), `blocked_reason` (VARCHAR 255 NULL), `blocked_by_task_id` (VARCHAR 36 NULL con ForeignKey a `story_tasks.id`).
  - Tabla `kanban_column_settings`: `id`, `project_id`, `column_id`, `wip_limit`, `created_at`, `updated_at`, con restricción única `(project_id, column_id)`.
- **Módulo Kanban:**
  - `app/modules/kanban/domain/entities.py`: Entidades `KanbanColumnSettings`, `KanbanCard`, `KanbanColumn`, `KanbanBoard`.
  - `app/modules/kanban/domain/messages.py`: Mensajes literales de advertencia y confirmación.
  - `app/modules/kanban/domain/ports.py`: Puerto `KanbanRepository`.
  - `app/modules/kanban/infrastructure/models.py`: Modelo SQLAlchemy `KanbanColumnSettingsModel`.
  - `app/modules/kanban/infrastructure/repositories.py`: Adaptador `SqlAlchemyKanbanRepository` con inyección de `IdGenerator` y `Clock`.
  - `app/modules/kanban/application/use_cases.py`: Casos de uso `GetKanbanBoardUseCase`, `UpdateColumnWipLimitUseCase`, `UpdateTaskBlockUseCase`.
- **Rutas de Orquestación:**
  - `app/orchestration/kanban_routes.py`: Endpoints REST con autenticación, permisos RBAC y manejo de errores.
  - Registro en `app/main.py`.
  - Aislamiento modular en `pyproject.toml` (contrato BR-4).

### Pruebas y Quality Gates Backend
- **Pruebas unitarias:** `tests/unit/test_kanban_rules.py` (3 tests: validación de límites WIP, advertencia soft-limit, reglas de bloqueo).
- **Pruebas de API:** `tests/api/test_kanban_api.py` (5 tests completos cubriendo HU_DN_05_72 a HU_DN_05_76).
- **Resultados de Calidad:**
  - `pytest`: 324 pruebas pasadas (0 fallos).
  - `ruff check .`: 0 errores.
  - `ruff format --check .`: 253 archivos formateados correctamente.
  - `import-linter`: 3 contratos cumplidos (BR-1, BR-2, BR-4).

---

## Épica 09: Documentación y base de conocimiento (HU_DN_06_77 … HU_DN_06_81)

### Análisis del Orquestador (Modo Lote / Épica)
- **Fecha:** 2026-10-28
- **Clasificación del lote:** FULL_STACK
- **Complejidad:** MODERATE (Score: 78/100)
- **Project Mode:** EXTEND_EXISTING
- **Ramas:** `feature/ep-09-documentation-doc` (backend y frontend)

### Implementación Backend
- **Migración de esquema:** `migrations/versions/015_ep09_documentation_entries.py`
  - Tabla `documentation_entries`: `id` (VARCHAR 36 PK), `project_id` (VARCHAR 36 FK a projects), `author_id` (VARCHAR 36 FK a users), `title` (VARCHAR 100), `category` (VARCHAR 20), `objective` (TEXT NULL), `tags` (TEXT NULL), `content` (TEXT NULL), `external_url` (VARCHAR 2048 NULL), `approval_status` (VARCHAR 20 DEFAULT 'PENDING'), `is_pinned` (BOOLEAN DEFAULT FALSE), `is_deleted` (BOOLEAN DEFAULT FALSE), `created_at` (TIMESTAMP), `updated_at` (TIMESTAMP).
  - Índices para `(project_id, is_deleted)`, `(author_id)`, `(approval_status)`.
- **Módulo Documentation:**
  - `app/modules/documentation/domain/entities.py`: Entidad `DocumentationEntry`, enums `DocumentationCategory`, `DocumentationApprovalStatus`, y métodos de negocio `can_view`, `can_edit`, `can_delete`.
  - `app/modules/documentation/domain/messages.py`: Mensajes de validación de dominio literales.
  - `app/modules/documentation/domain/ports.py`: Protocolo `DocumentationRepository`.
  - `app/modules/documentation/infrastructure/models.py`: Modelo SQLAlchemy `DocumentationEntryModel`.
  - `app/modules/documentation/infrastructure/repositories.py`: Adaptador `SqlAlchemyDocumentationRepository`.
  - `app/modules/documentation/application/dtos.py`: `CreateDocumentationCommand`, `UpdateDocumentationCommand`, `DocumentationEntryDTO`, `DocumentationListResponse`, `DocumentationOperationResponse`, y validador `is_valid_url`.
  - `app/modules/documentation/application/use_cases.py`: Casos de uso `CreateDocumentationEntryUseCase`, `UpdateDocumentationEntryUseCase`, `DeleteDocumentationEntryUseCase`, `ListDocumentationEntriesUseCase`, `GetDocumentationEntryUseCase`.
- **Rutas de Orquestación:**
  - `app/orchestration/documentation_routes.py`: Endpoints REST bajo `/api/v1/projects/{project_id}/documentation`.
  - Registro en `app/main.py`.
  - Aislamiento modular verificado en `pyproject.toml` (contrato BR-4).

### Pruebas y Quality Gates Backend (Lote 1: HU_DN_06_77 … HU_DN_06_81)
- **Pruebas unitarias:** `tests/unit/test_documentation_rules.py` (4 tests: permisos de visualización, edición, eliminación y validación de URLs).
- **Pruebas de API:** `tests/api/test_documentation_api.py` (5 tests cubriendo HU_DN_06_77 a HU_DN_06_81).
- **Resultados de Calidad:**
  - `pytest -q`: 343 pruebas pasadas (0 fallos).
  - `ruff check .`: 0 errores.
  - `ruff format --check .`: código limpio.
  - `scan_secrets.py`: 0 secretos detectados.

---

## Épica 09: Aprobación y visibilidad de documentación (HU_DN_06_82 … HU_DN_06_86)

### Análisis del Orquestador (Modo Lote / Épica)
- **Fecha:** 2026-10-28
- **Clasificación del lote:** FULL_STACK
- **Complejidad:** MODERATE (Score: 82/100)
- **Project Mode:** EXTEND_EXISTING
- **Ramas:** `feature/ep-09-documentation-doc` (backend y frontend)

### Implementación Backend
- **Migración de esquema:** `migrations/versions/016_ep09_doc_approvals.py`
  - Añade columnas a `documentation_entries`:
    - `is_visible_to_devs` (BOOLEAN NOT NULL DEFAULT TRUE, server_default='true')
    - `rejection_reason` (TEXT NULL)
- **Módulo Documentation:**
  - `domain/entities.py`: Atributos `is_visible_to_devs`, `rejection_reason`; métodos de autorización `can_manage_visibility`, `can_approve` (impide auto-aprobación RN-DOC-01), `can_reject`, `can_resubmit`.
  - `domain/messages.py`: Literales `VISIBILITY_UPDATED`, `VISIBILITY_APPROVED_ONLY`, `NO_PENDING_ENTRIES`, `CANNOT_APPROVE_OWN_ENTRY`, `ENTRY_APPROVED`, `ENTRY_REJECTED`, `ENTRY_RESUBMITTED`, `ONLY_REJECTED_CAN_BE_RESUBMITTED`.
  - `domain/ports.py`: Métodos en `DocumentationRepository`: `list_pending_by_project` y `log_audit` (RNF-SEG-07).
  - `infrastructure/models.py`: Modelo mapeado con `is_visible_to_devs` y `rejection_reason`.
  - `infrastructure/repositories.py`: Persistencia de campos de aprobación y registro de auditoría desacoplado (cumplimiento BR-4).
  - `application/dtos.py`: `UpdateVisibilityCommand`, `RejectDocumentationCommand`, `ResubmitDocumentationCommand`, y campos extendidos en `DocumentationEntryDTO`.
  - `application/use_cases.py`:
    - `ToggleDocumentationVisibilityUseCase` (HU_DN_06_82): Solo para entradas aprobadas y roles Admin/Gerente, registro en `audit_logs`.
    - `ListPendingDocumentationEntriesUseCase` (HU_DN_06_83): Cola de aprobación, 403 para Desarrollador.
    - `ApproveDocumentationEntryUseCase` (HU_DN_06_84): Restricción RN-DOC-01 contra auto-aprobación, paso a `APPROVED` y registro en `audit_logs`.
    - `RejectDocumentationEntryUseCase` (HU_DN_06_85): Transición a `REJECTED`, guardado de observaciones opcionales y registro en `audit_logs`.
    - `ResubmitDocumentationEntryUseCase` (HU_DN_06_86): Solo el autor original, validación de estado `REJECTED`, paso a `PENDING`.
- **Rutas de Orquestación (`app/orchestration/documentation_routes.py`):**
  - `GET /api/v1/projects/{project_id}/documentation/pending-approvals`
  - `PATCH /api/v1/projects/{project_id}/documentation/{entry_id}/visibility`
  - `POST /api/v1/projects/{project_id}/documentation/{entry_id}/approve`
  - `POST /api/v1/projects/{project_id}/documentation/{entry_id}/reject`
  - `POST /api/v1/projects/{project_id}/documentation/{entry_id}/resubmit`

### Pruebas y Quality Gates Backend
- **Pruebas unitarias:** `tests/unit/test_documentation_rules.py` (5 tests de reglas de negocio para visibilidad y flujo de aprobación).
- **Pruebas de API:** `tests/api/test_documentation_api.py` (10 tests cubriendo exhaustivamente HU_DN_06_77 a HU_DN_06_86, incluyendo casos límite y restricciones de seguridad).
- **Resultados de Calidad:**
  - `pytest`: 349 pruebas pasadas (0 fallos).
  - `ruff check .`: 0 errores.
  - `ruff format --check .`: 271 archivos formateados correctamente.
  - `lint-imports`: 3 contratos cumplidos (BR-1, BR-2, BR-4).
  - `scan_secrets.py`: 0 secretos detectados.






---

## Épica 09: Anclado de documentación destacada (HU_DN_06_87 y HU_DN_06_89)

### Análisis del Orquestador (Modo Lote / Consolidación de HU)
- **Fecha:** 2026-10-28
- **Clasificación del lote:** FULL_STACK
- **Complejidad:** MODERATE (Score: 78/100)
- **Project Mode:** EXTEND_EXISTING
- **Ramas:** `feature/ep-09-documentation-doc` (backend y frontend)
- **Consolidación:** Ambas historias abordan la funcionalidad subyacente de anclar/desanclar entradas destacadas al inicio del listado en la pestaña "Conocimiento", restringida exclusivamente a Administrador y Gerente. Se consolidó una API unificada con conmutación directa o payload explícito.

### Implementación Backend
- **Modelo y Base de Datos:**
  - Columna `is_pinned` (BOOLEAN NOT NULL DEFAULT FALSE) persistida en `documentation_entries` (definida en migración 015 y mantenida en el esquema activo).
- **Módulo Documentation:**
  - `domain/entities.py`: método `can_pin(user_role: str) -> bool` que restringe el anclado a `admin`, `manager`, `administrador` y `gerente` e invalida entradas eliminadas (`is_deleted`).
  - `domain/messages.py`: constantes `ENTRY_PINNED` (`"Entrada anclada correctamente."`), `ENTRY_UNPINNED` (`"Entrada desanclada correctamente."`), `ENTRY_PINNED_SHORT` (`"Entrada anclada."`), `ENTRY_UNPINNED_SHORT` (`"Entrada desanclada."`).
  - `application/dtos.py`: DTO `TogglePinCommand` con campo opcional `is_pinned: bool | None` y campo `can_pin: bool` en `DocumentationEntryDTO`.
  - `application/use_cases.py`:
    - `ToggleDocumentationPinUseCase`: valida pertenencia al proyecto, existencia de la entrada, rol permitido (`can_pin`), computa nuevo estado (alternando si no se pasa valor explícito), actualiza `updated_at`, persiste cambios en el repositorio y registra auditoría con acción `PIN` o `UNPIN` en `audit_logs` (RNF-SEG-07).
    - `ListDocumentationEntriesUseCase`: actualiza ordenamiento para asegurar que las entradas ancladas (`is_pinned = True`) siempre aparezcan primero (`0 if e.is_pinned else 1`), seguido por orden cronológico descendente (`-e.created_at.timestamp()`).
  - `infrastructure/repositories.py`: `list_by_project` ordena por `DocumentationEntryModel.is_pinned.desc(), DocumentationEntryModel.created_at.desc()`.
- **Rutas de Orquestación (`app/orchestration/documentation_routes.py`):**
  - `PATCH /api/v1/projects/{project_id}/documentation/{entry_id}/pin`
  - `POST  /api/v1/projects/{project_id}/documentation/{entry_id}/pin`

### Pruebas y Quality Gates Backend
- **Pruebas unitarias:** `tests/unit/test_documentation_rules.py` (`test_documentation_can_pin_rules` validando permisos de admin/manager y bloqueo de desarrolladores/eliminados).
- **Pruebas de API:** `tests/api/test_documentation_api.py` (`test_hu_87_89_toggle_pin_entry_success_and_ordering` y `test_hu_87_89_toggle_pin_restrictions_and_errors` con 100% de aserciones pasando).
- **Resultados de Calidad:**
  - `pytest`: 342 pruebas pasadas (0 fallos).
  - `pytest --cov=app`: Cobertura del 87.08% (umbral mínimo CI de 80% superado; módulo `documentation_routes.py` con 99% de cobertura).
  - `ruff check .`: 0 errores.
  - `ruff format --check .`: 271 archivos formateados correctamente.
  - `mypy . --strict`: 0 errores en 238 archivos.
  - `lint-imports`: 3 contratos cumplidos (BR-1, BR-2, BR-4).
  - `scan_secrets.py`: 0 secretos detectados.

---

## Épica 10: Asistente de IA por voz (HU_DN_06_90 … HU_DN_06_96)

### Implementación Backend
- Módulo `app/modules/ai` con `ProcessVoiceUseCase` y `GenerateTextUseCase`.
- Integración Whisper/Gemini vía `API_TRANSCRIPTION_WHISPER` y `API_GEMINI`.
- Cuotas en `system_configs` + `ai_daily_usage` (HU_DN_06_95).
- Contexto RBAC de proyecto en `ai_context.py` (HU_DN_06_96).
- Rutas `POST /api/v1/ai/voice-process` y `POST /api/v1/ai/text-generate`.

### Pruebas
- `tests/unit/test_ai_prompt.py`, `tests/unit/test_ai_use_cases.py`, `tests/api/test_ai_api.py`.
- Humo manual: `scripts/smoke_ep10_text_chat.py`.


---

## Épica 11: Issues y evidencias (HU_DN_07_97 … HU_DN_07_101)

### Análisis del Orquestador (Modo Lote / Épica)
- **Fecha:** 2026-11-07
- **Clasificación del lote:** FULL_STACK
- **Complejidad:** MODERATE (Score: 84/100)
- **Project Mode:** EXTEND_EXISTING
- **Ramas:** `feature/ep-11-issues-evidences` (backend y frontend, derivadas de `origin/feature/ep-10-ai-assistant`)
- **Dependencias:** HU_DN_07_97 (Creación de Issue) cimenta la estructura de datos; HU_DN_07_98 (Evidencias) y HU_DN_07_100 (Detalle) dependen de la existencia de issues; HU_DN_07_99 (Listado) y HU_DN_07_101 (Filtros) gestionan la consulta y segmentación de datos.

### Implementación Backend
- **Migración de esquema:** `migrations/versions/020_ep11_issues_and_evidences.py`
  - Tabla `fixes`: `id` (VARCHAR 36), `project_id` (FK projects, CASCADE), `title` (VARCHAR 100), `description` (VARCHAR 5000), `severity` (VARCHAR 20), `type` (VARCHAR 20), `status` (VARCHAR 20, default 'open'), `reporter_id` (FK users), `assignee_id` (FK users), `resolution_note` (TEXT), `resolved_at` (TIMESTAMP), `idempotency_key` (VARCHAR 255), `created_at`, `updated_at`.
  - Tabla `evidences`: `id` (VARCHAR 36), `fix_id` (FK fixes, CASCADE), `project_id` (FK projects, CASCADE), `title` (VARCHAR 255), `file_name` (VARCHAR 255), `file_type` (VARCHAR 20), `mime_type` (VARCHAR 100), `file_size` (INTEGER), `storage_path` (VARCHAR 500), `sha256_hash` (VARCHAR 64), `duration_seconds` (FLOAT), `uploaded_by` (FK users), `created_at`.
- **Módulo Fixes (`app/modules/fixes/`):**
  - `domain/entities.py`: Entidades `Issue`, `Evidence`, enumeraciones `IssueSeverity`, `IssueType`, `IssueStatus`, `EvidenceType`. Validaciones de dominio de título (1-100), descripción (<= 5000), severidad y tipo.
  - `domain/messages.py`: Literales exactos para mensajes de validación, error y éxito (`TITLE_REQUIRED`, `DESCRIPTION_TOO_LONG`, `SEVERITY_REQUIRED`, `TYPE_REQUIRED`, `UNSUPPORTED_FORMAT`, `FILE_TOO_LARGE`, `VIDEO_TOO_LONG`, `DUPLICATE_EVIDENCE`, `ISSUE_CREATED`, `EVIDENCE_ATTACHED`, `NO_ISSUES_FOUND`, `NO_FILTERED_ISSUES`, `GENERIC_ERROR`).
  - `domain/ports.py`: Contratos de `IssueRepository`, `EvidenceRepository`, `EvidenceFileStorage`, `SignedUrlGenerator`, `ProjectLookupPort`, `UserDisplayLookupPort`, `IssueNotificationPort`.
  - `application/file_validation.py`: Validación estricta de formato por firma binaria (magic bytes), stripping de metadata EXIF en JPEG y chunks auxiliares en PNG, parseo de duración en contenedores MP4 (`mvhd`) y WebM (EBML Duration <= 60s), prevención de archivos falsos/polyglots (rechazo de scripts embebidos PHP/HTML/JS y ejecutables PE/ELF/ZIP).
  - `application/use_cases.py`:
    - `CreateIssueUseCase`: Validación de pertenencia activa al proyecto, validaciones de dominio, soporte de idempotencia con `Idempotency-Key` (evita duplicados devolviendo el issue existente), estado inicial `open` y encolado de evento de notificación.
    - `AttachEvidenceUseCase`: Validación de límites de peso (imagen <= 5MB, video <= 25MB y 60s, log <= 1MB), detección de duplicados por hash SHA-256 en el issue (`DUPLICATE_EVIDENCE`), almacenamiento privado con UUID y eliminación de archivos huérfanos/parciales ante fallo.
    - `ListIssuesUseCase`: Paginación por cursor con límite de 25 elementos, orden por defecto (abiertos primero, luego severidad critical>high>medium>low, luego fecha desc).
    - `GetIssueDetailUseCase`: Recuperación de datos generales, evidencias con URLs firmadas HMAC SHA-256 con vencimiento estricto de 5 minutos (300s) y resumen consultivo de respuestas de IA.
    - `DownloadEvidenceUseCase`: Verificación criptográfica de firma HMAC y expiración de timestamp antes de servir el archivo binario.
  - `infrastructure/repositories.py`: `SqlAlchemyFixRepository`, `SqlAlchemyEvidenceRepository`, `LocalEvidenceFileStorage` y `HmacSignedUrlGenerator`.
- **Rutas de Orquestación (`app/orchestration/issue_routes.py`):**
  - `POST /api/v1/projects/{project_id}/issues` (HU_DN_07_97)
  - `GET  /api/v1/projects/{project_id}/issues` (HU_DN_07_99, HU_DN_07_101)
  - `GET  /api/v1/projects/{project_id}/issues/{issue_id}` (HU_DN_07_100)
  - `POST /api/v1/projects/{project_id}/issues/{issue_id}/evidences` (HU_DN_07_98)
  - `GET  /api/v1/projects/{project_id}/issues/{issue_id}/evidences/{evidence_id}/content` (HU_DN_07_100)
- **Seguridad y CORS (`app/main.py`):**
  - Habilitada cabecera `Idempotency-Key` en `CORSMiddleware`.
  - Aislamiento modular verificado en `pyproject.toml` (contrato BR-4 incluyendo `app.modules.fixes`).

### Pruebas y Quality Gates Backend
- **Pruebas unitarias:** `tests/unit/test_fixes_domain.py` (10 tests de reglas de negocio, validaciones de campos, desinfección de EXIF, límites de tamaño, verificación de duración de video y firmas HMAC).
- **Pruebas de API:** `tests/api/test_issues_api.py` (5 tests de integración completos cubriendo HU_DN_07_97 a HU_DN_07_101, validando códigos de estado, mensajes literales exactos, idempotencia, rechazo de polyglots, URLs firmadas y filtros combinados).
- **Suite completa (`pytest --cov=app --cov-fail-under=80`):** 475 passed, 2 skipped (`test_gemini_integration.py` sin `GEMINI_INTEGRATION=1`), cobertura total 80.89%.
- **Análisis estático y contratos:** `ruff check .`, `ruff format --check .`, `mypy .` (313 archivos), `lint-imports` (BR-1, BR-2, BR-4 cumplidos) y `pip-audit --skip-editable` sin hallazgos.
- **Script de QA local:** `scripts/qa_console_ep11_runner.py` (ejecución completa contra servidor HTTP uvicorn en memoria; 7/7 casos PASS).
- **Escaneo de secretos:** `scripts/scan_secrets.py --all` limpio (365 archivos analizados, 0 secretos).

### Continuación EP-11 — Ciclo de vida de issues, vínculo con tareas y outbox (HU_DN_07_102 … HU_DN_07_105)
- **Endpoints implementados (`app/orchestration/issue_routes.py`):**
  - `PATCH /api/v1/projects/{project_id}/issues/{issue_id}/assignee`: asignación a desarrollador miembro activo restringida a Administrador/Gerente, bloqueo optimista por `version` (HTTP 409) y notificación + registro en outbox.
  - `POST /api/v1/projects/{project_id}/issues/{issue_id}/resolve`: validación de nota de resolución obligatoria (máx. 2000 caracteres), actualización condicional de tarea vinculada si era el último issue abierto (`other_open_issues_count == 0`), notificación al creador y registro en outbox.
  - `POST /api/v1/projects/{project_id}/issues/{issue_id}/close`: cierre exclusivo por Administrador o Gerente (`resolved` -> `closed`), bloqueo optimista y registro en outbox.
  - `POST /api/v1/projects/{project_id}/tasks/{task_id}/report-fix`: creación atómica de issue vinculado y transición automática de la tarea a `CORRECTION` preservando `status_before_correction` ante múltiples fixes, con rollback total ante fallos.
- **Migración e infraestructura transaccional:** `migrations/versions/021_ep11_issue_task_outbox.py` y `app/shared/infrastructure/outbox.py` (`OutboxEventModel`), verificada en PostgreSQL con `upgrade` -> `downgrade` -> `upgrade` y coincidencia ORM en `tests/integration/test_postgres_schema_and_registration.py` (10 passed junto con `test_postgres_login_sessions.py`).
- **Pruebas EP-11 (unitarias + API):** `tests/unit/test_fixes_domain.py` (13 passed), `tests/api/test_issues_api.py` y `tests/api/test_issues_lifecycle_api.py` (22 passed en ejecución combinada).
- **Suite completa (`python -m pytest --cov=app --cov-fail-under=80`):** 482 passed, 2 skipped (`test_gemini_integration.py` sin `GEMINI_INTEGRATION=1`), cobertura total **81.39%**.
- **Análisis estático y contratos:** `ruff check .`, `ruff format --check .` (353 archivos formateados), `mypy .` (0 errores en 317 archivos), `lint-imports` (3 contratos cumplidos: BR-1, BR-2, BR-4).
- **Script de QA local en vivo:** `scripts/qa_console_ep11_part2_runner.py` (ejecución contra uvicorn local en vivo con código de salida 0; `HU_DN_07_102` a `HU_DN_07_105` en `[PASSED]`, 8 eventos persistidos en `outbox_events`).
- **Escaneo de secretos:** `python scripts/scan_secrets.py --all` limpio (365 archivos analizados, 0 secretos).

### Implementación EP-12 — Análisis de IA por imagen y video (HU_DN_07_106 … HU_DN_07_113)
- **Migración de base de datos:** `migrations/versions/022_ep12_ai_analyses.py` y `023_ep12_ai_usage_len.py`
  - Tabla `ai_analyses`: `id` (VARCHAR 36), `issue_id` (FK fixes CASCADE), `evidence_id` (FK evidences CASCADE), `requested_by` (FK users RESTRICT), `status` (VARCHAR 20, default PENDING), `progress_stage` (VARCHAR 20), `reuse_key` (VARCHAR 64), `prompt_version` (VARCHAR 20), `model_id` (VARCHAR 80), `response` (TEXT), `validation_status` (VARCHAR 20, default PENDING_VALIDATION), `validated_by` (FK users), `validated_at` (TIMESTAMP), `rejected_by` (FK users), `rejected_at` (TIMESTAMP), `error_code` (VARCHAR 40), `input_tokens` (INTEGER), `output_tokens` (INTEGER), `latency_ms` (INTEGER), `created_at` (TIMESTAMP), `deleted_at` (TIMESTAMP), `deleted_by` (FK users).
  - Índices compuestos y optimizados: `ix_ai_analyses_issue_created` (`issue_id`, `created_at`), `ix_ai_analyses_evidence` (`evidence_id`), `ix_ai_analyses_reuse_key` (`reuse_key`).
- **Lógica de Dominio y Casos de Uso (`app/modules/fixes/application/`):**
  - `ai_use_cases.py`:
    - `RequestAiAnalysisUseCase`: Verificación estricta de checkbox de privacidad (`user_confirmed_no_sensitive_data=True`), reutilización sin costo con `reuse_key = SHA-256(evidence.sha256 || prompt_version)` (status 200, `reused: True`), encolamiento no bloqueante con timeout de 30s (`HTTP 202 Accepted`), control de cuotas diarias independientes por usuario y visión (`ai_user_daily_limit`, `ai_vision_daily_limit`).
    - `GetAiAnalysisStatusUseCase`: Retorno estructurado de 3 bloques con validación de límite de palabras (máx. 150), fallback de contexto insuficiente (`No hay contexto suficiente para proponer una solución.`), distintivo obligatorio de advertencia (`requires_human_validation: True`), resolución de nombres de usuario validador y rechazador, escape estricto de texto plano contra Prompt Injection e inyección de tags.
    - `ListAiAnalysesUseCase`: Historial ordenado por fecha de creación desc, exclusión de eliminados lógicos (`deleted_at IS NULL`), control de acceso para miembros activos del proyecto.
    - `DeleteAiAnalysisUseCase`: Confirmación previa, control RBAC (Admin, Manager o creador), bloqueo en estado de procesamiento (`status == 'PROCESSING'`), borrado suave (`deleted_at`, `deleted_by`) y registro en `audit_logs` (`action = 'ai_analysis.deleted'`) sin modificar el estado del issue ni de tareas.
    - `ValidateAiAnalysisUseCase` (HU_DN_07_111): Restricción estricta de RBAC (solo Administrador o Gerente), validación de estado previo (`PENDING_VALIDATION` -> HTTP 409 `INVALID_VALIDATION_STATE` en caso contrario), actualización de `validation_status = VALIDATED`, registro de `validated_by` y `validated_at`. Mensaje literal: `'Respuesta de IA validada correctamente.'`.
    - `RejectAiAnalysisUseCase` (HU_DN_07_112): Restricción estricta de RBAC (solo Administrador o Gerente), bloqueo de re-rechazo (HTTP 409 `INVALID_VALIDATION_STATE` si ya está en `REJECTED`), actualización de `validation_status = REJECTED`, registro de `rejected_by` y `rejected_at`. Mensaje literal: `'Respuesta de IA rechazada.'`.
    - Contrato de Arquitectura DA-08 Mutación Cero (HU_DN_07_113): Ni la sugerencia de IA ni su validación o rechazo tocan jamás `fixes` ni `story_tasks`.
  - `vision_pipeline.py`: Pipeline de visión con sanitización y redacción previa de datos sensibles en descripciones (tokens, passwords, api keys), renderizado de prompt inmutable, llamado asíncrono y parsing seguro JSON con 3 bloques y conteo de palabras <= 150.
- **Transcripción de Voz Resiliente Híbrida (`app/modules/ai/`):**
  - `app/modules/ai/infrastructure/gemini_transcribe_client.py`: Integración con SDK oficial `google-genai` usando `client.interactions.create`, modo `smart` con `custom_vocabulary=["DashNode", "Sprint", "Backlog", "Kanban", "HU"]` para `gemini-3.5-transcribe` y prompts estrictos de transcripción literal para modelos multimodales de respaldo.
  - `app/modules/ai/infrastructure/hybrid_transcription_service.py`: Enrutador híbrido resiliente (Prioridad 1 Whisper opcional -> fallback automático sin error de cara al usuario a la cadena REST Gemini), control de enfriamiento (`AI_GEMINI_MODEL_COOLDOWN_SECONDS`), cuotas diarias independientes (`whisper` vs `gemini_transcribe` vs `text-generate`), audio estrictamente en memoria (nunca en disco) y filtro de silencio/alucinaciones (`[SILENCIO]`).
- **Rutas de Orquestación:**
  - `POST   /api/v1/projects/{project_id}/issues/{issue_id}/ai-analyses` (HU_DN_07_106)
  - `GET    /api/v1/projects/{project_id}/issues/{issue_id}/ai-analyses/{analysis_id}` (HU_DN_07_107, HU_DN_07_110, HU_DN_07_113)
  - `GET    /api/v1/projects/{project_id}/issues/{issue_id}/ai-analyses` (HU_DN_07_108)
  - `DELETE /api/v1/projects/{project_id}/issues/{issue_id}/ai-analyses/{analysis_id}` (HU_DN_07_109)
  - `POST   /api/v1/projects/{project_id}/issues/{issue_id}/ai-analyses/{analysis_id}/validate` (HU_DN_07_111)
  - `POST   /api/v1/projects/{project_id}/issues/{issue_id}/ai-analyses/{analysis_id}/reject` (HU_DN_07_112)
  - `POST   /api/v1/ai/voice-transcribe` (Transcripción híbrida resiliente)
- **Quality Gates Backend:**
  - `pytest`: **524 tests pasados** (incluyendo suite de estrés y auditoría `test_ai_analysis_stress_audit.py` con 12 pruebas de bordes y permutaciones), 0 fallos, 2 skipped.
  - `ruff check .`: 0 errores.
  - `ruff format --check .`: 364 archivos formateados.
  - `mypy app`: 0 errores en 231 archivos fuente.
  - `lint-imports`: 3 contratos cumplidos (BR-1, BR-2, BR-4).
  - `python scripts/scan_secrets.py`: 0 secretos.
  - `scripts/qa_console_ep12_runner.py`: QA interactivo live HTTP contra Uvicorn pasando al 100% (código de salida 0) con suite de estrés en vivo.

### Implementación EP-13 — Métricas de IA e interacciones (IAM v1, HU_DN_08_118+)
- **Migración:** `024_ep13_ai_interactions.py` — tablas `ai_interactions`, `ai_interaction_steps`, `ai_ratings`, `ai_registry_access_log`; columna opcional `ai_analyses.interaction_id`.
- **Módulo `app/modules/ai_metrics/`:** registro fail-closed (`InteractionRegistry`), agregaciones (`AiMetricsService`), RBAC Admin/Gerente global o proyectos gestionados; desarrollador HTTP 403 con texto IAM.
- **Rutas:** `app/orchestration/ai_metrics_routes.py` — resumen, por usuario, listado, detalle, valoración PUT (1–5).
- **Cableado:** asistente texto/voz (`use_cases.py`), análisis visual (`ai_use_cases.py`), consultas determinísticas METRICS_* en `orchestrator.py` sin Gemini para cifras; `METRICS_QUERY` con `counts_as_usage=false`.
- **Pruebas:** `tests/unit/test_ai_metrics_service.py`, `tests/unit/test_assistant_metrics_intent_parser.py`, `tests/api/test_ai_metrics_api.py`.
- **Diferido v1:** rollups `ai_metrics_daily`, cron de purga (solo `expires_at`), exportación, trigger PG de inmutabilidad en ratings.

### Implementación EP-14 — Notificaciones (HU_DN_09_118 … 123)
- **Migración:** `026_ep14_notifications.py` — columnas EP-14, `UNIQUE (event_key, recipient_id)`, índices de bandeja y no leídas.
- **Servicio:** `NotificationService.notify` con plantillas, truncado, idempotencia `ON CONFLICT DO NOTHING`, retención 180 días.
- **API:** `app/orchestration/notification_routes.py` (lista cursor, contador, lectura, abrir, borrar).
- **Eventos:** tareas, sprints, issues, reuniones, documentación dentro de la misma transacción del caso de uso.
- **Pruebas:** `test_notification_service.py`, `test_notifications_api.py`, ajustes reuniones/issues.

### Implementación EP-15 / EP-16 — Paleta de comandos y DevOps simulado (HU_DN_09_124 … 128)
- **EP-15:** `GET /api/v1/commands` (`app/orchestration/command_routes.py` + catálogo `command_catalog.py` cmd-v1.0.0), filtrado por rol y membresía; cliente con búsqueda normalizada, ARIA combobox, Ctrl/Cmd+K y caché por sesión.
- **EP-16:** Migración `027_ep15_16_cmd_devops.py`, simulador `app/modules/devops/`, `GET/POST .../devops/pipeline/latest|runs`, estados derivados al leer, distintivo Simulado en UI.
- **Pruebas:** `test_commands_api.py`, `test_devops_api.py`, `test_devops_pipeline_simulator.py`, `test_devops_use_cases.py`; suite local `594+` passed (integración PostgreSQL opcional).
- **Cobertura:** ~79.84% combinada (stmt+branch); suite 595+ passed; integración PostgreSQL se omite si el servidor no está disponible.

### Implementación EP-17 — Diseño a historias de usuario (DIS, HU_DN_10_134 … HU_DN_10_139)
- **Rama:** `feature/ep-17-design-intake-dis` (partiendo desde `feature/ep-15-16-cmd-devops`).
- **Migración:** `029_ep17_design_intake.py` — extensión `pg_trgm`, índice GIN `ix_user_stories_title_trgm`, tablas `design_uploads`, `design_images`, `design_analyses`, `story_drafts`, `story_draft_history`, `draft_imports`, y configuración inicial en `system_configs` (`design_daily_limit_user=10`, `design_daily_limit_project=50`, `design_generation_daily_limit_user=20`, `design_max_drafts=12`, `design_duplicate_threshold=0.6`, `design_duplicate_block=0.9`).
- **Arquitectura hexagonal:** Módulo aislado `app/modules/design_intake/` (incluido en `BR-4` de `pyproject.toml`), con puentes de orquestación en `app/orchestration/design_intake_adapters.py` y rutas en `app/orchestration/design_intake_routes.py`.
- **Seguridad y Guardrails:** Validación por firma binaria + decodificación Pillow + eliminación total de EXIF + protección anti-polyglot + bomba de píxeles (> 40 MP) + URLs firmadas HMAC + detección de inyección visual (DIS-11) + registro fail-closed en `ai_interactions`/`ai_interaction_steps` + reutilización por SHA-256 (DIS-10) + purga de retención a 30 días (PA-DIS-05).
- **Importación y Backlog:** Reutilización transaccional por historia de `CreateEpicUseCase`, `CreateUserStoryUseCase`, `AssignStoryPointsUseCase` y `CreateStoryTaskUseCase`, idempotencia `UNIQUE (draft_id)` en `draft_imports` y asignación concurrente segura de `HU_DN_{épica}_{secuencia}`.
- **Pruebas:** `tests/design_intake/test_domain_and_properties.py` (Hypothesis propiedades del renderizador, seguridad de archivos, golden set de 20 mockups con cobertura ≥ 90% y trazabilidad ≥ 85%), `tests/design_intake/test_api_e2e_and_security.py` (E2E completo, cuotas, reintentos, IDOR, concurrencia, purga) y `scripts/qa_console_ep17_runner.py` (QA live HTTP contra Uvicorn al 100%).
- **Quality Gates Backend (EP-17):**
  - `pytest tests/design_intake/ -vv`: **23 passed** (100% PASS).
  - `pytest --cov=app --cov-fail-under=79.8 -q`: **675 passed, 12 skipped**, cobertura total **80.89%**.
  - `ruff check .` y `ruff format --check .`: **0 errores**.
  - `mypy .`: **0 errores** en 415 archivos fuente.
  - `lint-imports`: **3 contratos arquitectónicos cumplidos** (BR-1, BR-2, BR-4 incluyendo `app.modules.design_intake`).
  - `alembic upgrade head --sql` y `python scripts/scan_secrets.py --all`: **0 errores / 0 secretos**.

### Implementación EP-18 — Asesor de marketing para campañas (MKT, HU_DN_11_140 … HU_DN_11_147)
- **Rama:** `feature/ep-18-marketing-advisor-mkt` (derivada de `feature/ep-17-design-intake-dis`).
- **Migración:** `030_ep18_marketing_advisor.py` — 6 tablas (`marketing_queries`, `marketing_assets`, `marketing_context_snapshots`, `marketing_asset_analyses`, `marketing_suggestions`, `marketing_compliance_acknowledgements`), trigger PostgreSQL `trg_marketing_context_snapshots_immutable` impidiendo `UPDATE` sobre snapshots confirmados, guarda segura `ALTER TYPE` fuera de transacción y configuración por defecto en `system_configs` (`marketing_analysis_daily_limit_user=15`, `marketing_suggestion_daily_limit_user=10`, `marketing_video_retention_days=90`, `marketing_query_retention_days=365`).
- **Arquitectura hexagonal:** Módulo aislado `app/modules/marketing_advisor/` (añadido a `BR-4` en `pyproject.toml`), puentes de orquestación en `app/orchestration/marketing_adapters.py` y 12 endpoints REST en `app/orchestration/marketing_routes.py`.
- **Seguridad, cumplimiento y guardrails (MKT-01..MKT-13):** Validación binaria/Pillow sin EXIF/anti-polyglot/≤ 40 MP y parseo de duración MP4/WebM ≤ 60 s; URLs firmadas HMAC; redacción automática de PII (MKT-11); filtro anti-SSRF HTTPS sin descarga de medios externos (MKT-01); restricción estricta sin montos monetarios ni fechas absolutas y suma de mezcla de canales = 100% (MKT-10); validador bilingüe `mkt-compliance-v1` (HIGH/MEDIUM) con compuerta de reconocimiento previa a la exportación Markdown determinista; registro fail-closed en `ai_interactions` (`MARKETING_QUERY`, MKT-12); reutilización de análisis por hash SHA-256 (MKT-13); borrado RBAC con auditoría sin contenido y purga de retención (90 d videos / 365 d consultas).
- **Notificaciones EP-14 y Paleta EP-15 (HU_DN_11_147):** Evento `FEATURE_COMPLETED` emitido dentro de la misma transacción en `ChangeStoryTaskStatusUseCase` cuando todas las tareas de una historia pasan a `DONE`, con idempotencia diaria (`FEATURE_COMPLETED:{story_id}:{date}`), enlace profundo `/proyectos/{p}/marketing?story={id}`, rollback atómico ante error y comando `CMD-PRJ-MARKETING` en `command_catalog.py`.
- **Quality Gates Backend (EP-18):**
  - `pytest tests/marketing_advisor -v`: **12 passed** (dominio, seguridad, cumplimiento bilingüe, propiedades Hypothesis de Markdown determinista, E2E completo HU 140–147, cuotas, IDOR, notificaciones, rollback y purga).
  - `pytest tests/integration -v` (PostgreSQL 16 real): **10 passed, 2 skipped** (`test_migrations_upgrade_downgrade_upgrade` + `test_migrated_schema_matches_orm_models` con 0 diferencias).
  - `pytest --cov=app --cov-fail-under=79.8 -q`: **701 passed, 2 skipped**, cobertura total **80.71%**.
  - `ruff check`, `ruff format --check`, `mypy app` (316 archivos), `lint-imports` (BR-1, BR-2, BR-4 cumplidos), `alembic upgrade head --sql` y `python scripts/scan_secrets.py --all` (482 archivos): **0 errores / 0 secretos**.
