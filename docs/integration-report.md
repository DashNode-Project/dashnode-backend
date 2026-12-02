# Reporte de integración — EP-01 Autenticación y sesiones

**Fecha de validación:** 2026-10-11  
**Pila:** `dashnode-backend` (API + PostgreSQL 16) y `dashnode-frontend` (nginx + SPA)  
**Ramas:** `feature/ep-01-auth-sessions` en ambos repositorios  
**Directorio intocable:** `demo/` (sin cambios)

Este informe es idéntico en backend y frontend.

## Cómo se levantó la pila

```bash
# backend
python scripts/generate_env.py
docker compose up -d --build
python -m app.cli.seed

# frontend
copy .env.example .env
docker compose up -d --build
```

Puertos: API `127.0.0.1:8000`, Postgres `127.0.0.1:5434`, web `127.0.0.1:8080`.
Red Docker: `dashnode-net` (alias `dashnode-api`).

Salud verificada: `dashnode-backend-api-1` healthy, `dashnode-backend-db-1` healthy,
`dashnode-web` healthy. El frontend alcanza `/api/v1` por el mismo origen.

## Contrato de integración

| Método | Ruta | Auth | Éxito | Errores literales |
|---|---|---|---|---|
| POST | `/api/v1/auth/register` | público | 201 + mensaje de registro | 400/403/409/500 |
| POST | `/api/v1/auth/login` | público | 200 + cookie HttpOnly | 400/401/403/429/500 |
| POST | `/api/v1/auth/logout` | cookie | 200 + «Sesión cerrada correctamente.» | 500 |
| GET | `/api/v1/auth/session` | cookie | 200 `{user, expires_at}` | 401 expirada / no autenticado |

Cookie: `dashnode_session`, `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age` = 8 h + retención.
El token no viaja en el cuerpo ni en JS. CSRF: Origin debe estar en `CORS_ORIGINS`.
Contrato de error: `{ "error": { "code", "message", "fields" } }`.

## Flujo E2E

1. Visitante abre `/` (sin sesión, sin datos protegidos).
2. Registro de Gerente → 201 → redirección a `/iniciar-sesion`.
3. Login → cookie → `/inicio/gerente` (u otra ruta por rol).
4. Recarga → `GET /auth/session` restaura la misma vista (sin renovar TTL).
5. Cerrar sesión → cookie invalidada → login con mensaje de éxito.
6. Reutilizar la cookie previa → 401.

## Validación funcional

| Criterio | Estado | Evidencia |
|---|---|---|
| HU_01 landing pública + accesos | PASS | Navegador `http://localhost:8080/` + E2E landing 200 |
| HU_01 sin datos protegidos | PASS | Landing no llama API; E2E sin cookie |
| HU_02 validaciones y rol forzado | PASS | E2E: name/email/password/mismatch + role admin/developer → 403 |
| HU_02 éxito y unicidad | PASS | E2E 201 + 409 case-insensitive |
| HU_03 credenciales genéricas | PASS | E2E: mismo 401 para correo inexistente y contraseña incorrecta |
| HU_03 5 intentos / 15 min | PASS | E2E: sexto → 429, incluso con contraseña correcta |
| HU_03 roles admin/gerente/dev | PASS | E2E con cuentas seed |
| HU_03 cuenta desactivada | PASS | E2E 403 con contraseña correcta; 401 si es incorrecta |
| HU_03 cookie 8 h HttpOnly | PASS | E2E flags + TTL ~8.00 h |
| HU_04 logout + replay | PASS | E2E 200 + sesión previa 401 |
| HU_05 restore sin renovar | PASS | E2E `expires_at` idéntico |
| CSRF origen extraño | PASS | E2E 403 `ORIGIN_NOT_ALLOWED` |

## Validación seguridad

- AuthN/AuthZ: sesión opaca en servidor; hash Argon2id; digest SHA-256 del token.
- Sin secretos en respuestas, logs ni repositorio (`scan_secrets` limpio).
- CORS explícito; cookie no leíble por scripts.
- localStorage/sessionStorage prohibidos en el cliente (ESLint + tests).

## Validación UX y accesibilidad

- Loading / success / error / disabled en formularios.
- Errores por campo con literales de la HU.
- Skip link, labels, `aria-pressed` en mostrar contraseña, landmarks.
- Landing y formularios verificados en el navegador (campos, botón deshabilitado vacío).

## Scripts generados

| Ruta | Propósito |
|---|---|
| `dashnode-frontend/scripts/e2e-stack.mjs` | E2E HTTP mismo origen + cookie jar |
| `dashnode-frontend/scripts/scan-secrets.mjs` | Escaneo de secretos |
| `dashnode-backend/scripts/generate_env.py` | `.env` local con secretos aleatorios |
| `dashnode-backend/scripts/scan_secrets.py` | Escaneo de secretos |

```bash
node scripts/e2e-stack.mjs --base http://localhost:8080 --env-file ../dashnode-backend/.env
# 51 checks passed, 0 failed, 0 skipped
```

## Quality gates de capa (re-ejecutados en integración)

| Capa | Comando | Resultado |
|---|---|---|
| Backend | `pytest --cov=app --cov-fail-under=80` | 218 passed, cobertura 94.77 % |
| Backend | ruff / mypy --strict / import-linter / scan_secrets | Verde |
| Frontend | `npm run check` | typecheck + lint + prettier + coverage + secrets |

## Acceptance Score

- **Resultado:** 100 % de criterios integrables de HU_DN_01_01 a HU_DN_01_05
- **Estado:** APROBADO
- **Publication gate:** PASSED (suites verdes, E2E verde, sin secretos, `demo/` intacto)

## Pendientes fuera de alcance

- Recuperación de contraseña (HU_DN_01_06): enlace inerte + variables `SMTP_*` / `FRONTEND_BASE_URL` preparadas.
- Desactivación de usuarios (HU_DN_01_17): se prueba con cuenta seed.
- Demo del Product Owner (paso humano).

---

## EP-03 — Proyectos (HU_DN_02_22 … HU_DN_02_26)

**Rama:** `feature/ep-03-projects-pro` (backend + frontend).

| Método | Ruta | Roles | Mensaje de éxito (literal) |
|---|---|---|---|
| POST | `/api/v1/projects` | Admin, Gerente | Proyecto creado correctamente. |
| PATCH | `/api/v1/projects/{id}` | Admin; Gerente si responsable | Proyecto actualizado correctamente. |
| PATCH | `/api/v1/projects/{id}/status` | Admin; Gerente si responsable | Estado del proyecto actualizado. |
| POST | `/api/v1/projects/{id}/manager` | Admin; Gerente si responsable | Gerente responsable actualizado correctamente. |
| DELETE | `/api/v1/projects/{id}` | Solo Admin | Proyecto eliminado correctamente. |
| GET | `/api/v1/auth/managers` | Admin, Gerente | Lista de gerentes activos (formularios) |

Frontend: `/proyectos` (listado + crear), `/proyectos/:id` (resumen, editar, estado, gerente, eliminar admin). Notificaciones vía `ToastProvider` (10 s, inferior derecha), incluido «Funcionalidad en desarrollo».

---

## EP-04 y EP-05 — Disponibilidad y Reuniones (HU_DN_02_32 … HU_DN_02_34, HU_DN_03_35 … HU_DN_03_36)

**Ramas:** `feature/ep-04-availability-dis`, `feature/ep-05-meetings-age` (backend + frontend).

### Contrato de integración API

| Método | Ruta | Roles | Descripción / Mensaje de éxito |
|---|---|---|---|
| GET | `/api/v1/availability/mine?week=YYYY-MM-DD` | Autenticado | Consulta disponibilidad propia y marca si es heredada (`is_inherited`). |
| POST | `/api/v1/availability/mine` | Autenticado | Guarda bloques horarios en 24h (formato UTC). Éxito: «Disponibilidad guardada correctamente.». Si no hay cambios: 400 «No hay cambios por guardar.». |
| GET | `/api/v1/availability/team?week=YYYY-MM-DD` | Admin, Gerente | Rejilla semanal de disponibilidad de usuarios visibles con indicadores textuales ("D" / "ND") y visuales. Desarrollador: 403 `AccessDeniedError`. |
| POST | `/api/v1/availability/search-slots` | Admin, Gerente | Búsqueda e intersección de franjas horarias libres según criterios (intervalo, días, participantes, duración en horas completas). Excluye reuniones agendadas. Si vacío: 400 «No hay horarios disponibles para los criterios seleccionados.». |
| POST | `/api/v1/availability/meetings` | Admin, Gerente | Crea y agenda reunión. Éxito: «Reunión agendada correctamente.». |
| GET | `/api/v1/availability/meetings` | Autenticado | Lista reuniones programadas para el usuario autenticado. |

Frontend: `/disponibilidad` (pestañas «Mi disponibilidad», «Equipo», «Agendar reunión»). Integración estricta con la plantilla visual Figma en `demo/`. Notificaciones toast con mensajes literales de los criterios de aceptación.

---

## EP-05 — Agendamiento y Reuniones (HU_DN_03_37 … HU_DN_03_41)

**Ramas:** `feature/ep-05-meetings-age` (backend + frontend).  
**Rutas SPA:** `/disponibilidad` (agendamiento interactivo) y `/reuniones` (gestión integral y calendario) en `SideNav`.

### Contrato de integración API (EP-05)

| Método | Ruta | Roles | Descripción / Mensaje de éxito |
|---|---|---|---|
| POST | `/api/v1/availability/meetings` | Admin, Gerente | Programa reunión con campos `title`, `type`, `project_id`, `date`, `start_time`, `end_time`, `duration`, `link`, `participant_ids`. Valida membresía de proyecto, solapamiento concurrente y emite notificaciones atómicas. Éxito: «Reunión programada correctamente.». |
| GET | `/api/v1/availability/meetings` | Autenticado | Lista reuniones con alcance por rol (Admin: todas; Gerente: propias y de sus proyectos; Desarrollador: participante). Soporta `filter_type=proximas|pasadas` y filtros de fecha. Éxito: lista de reuniones o «No hay reuniones para mostrar.». |
| GET | `/api/v1/availability/meetings/{id}` | Autenticado (Involucrado) | Detalle completo de reunión con creador, participantes y estado de respuesta (`pendiente`, `aceptada`, `rechazada`), acuerdos y acta. Desarrollador ajeno: 403 «Acceso denegado. No participa en esta reunión.». |
| POST | `/api/v1/availability/meetings/{id}/cancel` | Creador, Admin | Cancela reunión programada. Actualiza estado a `cancelled` y notifica participantes. Éxito: «Reunión cancelada correctamente.». |
| POST | `/api/v1/availability/meetings/{id}/respond` | Participante | Registra respuesta (`aceptada` o `rechazada`) del usuario convocado. Éxito: «Respuesta registrada correctamente.». |
| POST | `/api/v1/availability/meetings/{id}/summary` | Creador, Admin | Registra o actualiza resumen de acuerdos (≤ 2000 caracteres) y URL de acta. Éxito: «Resumen y acta registrados correctamente.». |
| GET | `/api/v1/availability/projects` | Admin, Gerente | Lista proyectos gestionados con enlace de videoconferencia predeterminado para prellenado automático. |

### Resultados de Calidad y Verificación

| Capa | Control | Resultado | Estado |
|---|---|---|---|
| Backend | `pytest` | 290 tests pasados (100 % pass rate; 13 en suite EP-05) | APROBADO |
| Backend | `ruff check .` & `ruff format --check` | 0 advertencias, 0 errores, 100% formateado | APROBADO |
| Backend | `mypy app/` | 0 errores en 122 archivos fuente | APROBADO |
| Backend | `lint-imports` | 3 contratos de arquitectura limpios | APROBADO |
| Backend | `scan_secrets.py` | 0 secretos detectados | APROBADO |
| Frontend | `tsc --noEmit` (`npm run typecheck`) | 0 errores de tipos | APROBADO |
| Frontend | `eslint .` (`npm run lint`) | 0 errores, 0 advertencias | APROBADO |
| Frontend | `prettier --check .` | 100 % código formateado | APROBADO |
| Frontend | `vitest run` | 269 tests pasados (35 suites; 20 en MeetingsPage) | APROBADO |
| Frontend | `scan-secrets.mjs` | 0 secretos en 142 archivos | APROBADO |
| Frontend | `vite build` (`npm run build`) | Bundle de producción generado limpiamente | APROBADO |

### Matriz de Trazabilidad HU_DN_03_42 … HU_DN_03_46

| Historia de Usuario | Endpoint / Componente | Reglas y Restricciones Verificadas | Test Backend / Frontend |
|---|---|---|---|
| **HU_DN_03_42** (Google Calendar) | `GET /meetings/{id}` / `MeetingsPage.tsx` | Exportación con título, fechas, duración, link e emails invitados (`&add=...`). Fallback ante popup blocked (`googleCalendarOpenFailed`) y botón «Copiar datos de la reunión» (`formatMeetingCopyData`). | `test_hu_42_meeting_detail_and_google_calendar_data` / `MeetingsPage.test.tsx` (HU_DN_03_42) |
| **HU_DN_03_44** (Responder Convocatoria) | `POST /meetings/{id}/respond` / `MeetingsPage.tsx` | Aceptar y rechazar invitación. Rechazo de reuniones canceladas (`MEETING_CANCELLED`) y ya realizadas (`MEETING_ALREADY_PAST`). Restricción de 403 a no invitados. | `test_hu_44_respond_meeting_lifecycle_and_constraints` / `MeetingsPage.test.tsx` (HU_DN_03_44) |
| **HU_DN_03_45** (Cancelar Reunión) | `POST /meetings/{id}/cancel` / `MeetingsPage.tsx` | RN-AGE-05: Solo el creador puede cancelar (Admin recibe 403 `ONLY_CREATOR_CAN_CANCEL`). Modal con texto literal `"¿Está seguro de que desea cancelar esta reunión? Se notificará a los participantes."` y botones `"Confirmar"` / `"Cancelar"`. Notificaciones emitidas (`meeting_cancelled`). | `test_hu_45_cancel_meeting_and_notifications_and_rn_age_05` / `MeetingsPage.test.tsx` (HU_DN_03_45) |
| **HU_DN_03_46** (Resumen y Acta) | `POST /meetings/{id}/summary` / `MeetingsPage.tsx` | Solo reuniones realizadas (400 `MEETING_NOT_COMPLETED` si futura). Resumen obligatorio (`SUMMARY_REQUIRED`), máx. 2000 caracteres (`SUMMARY_TOO_LONG`), URL válida (`INVALID_MINUTES_URL`). Éxito `meetingSummarySaved`. Creador y Admin autorizados. | `test_hu_46_meeting_summary_validations_and_lifecycle` / `MeetingsPage.test.tsx` (HU_DN_03_46) |

- **Acceptance Score Final:** 100 %
- **Directorio `demo/`:** Preservado íntegramente sin modificaciones.
- **Git Commit / Push:** Omitidos estrictamente conforme a las restricciones de la solicitud.

---

## EP-06 — Backlog TAR (HU_DN_04_47 … HU_DN_04_55)

Integración verificada mediante `tests/api/test_backlog_api.py` (permisos, literales, Fibonacci, asignación a miembros, horas). Frontend consume los mismos endpoints en `ProjectBacklogTab`.

## HU_DN_04_56 … HU_DN_04_61

Login local verificado (HTTP 200) contra Postgres de Docker después de que el host remoto no resolvía DNS. SMTP: sesión autenticada (`smtp_ok`) sin enviar un mensaje de prueba. El front usa el proxy `/api` hacia `127.0.0.1:8000`.

---

## EP-07 — Sprints SPR (HU_DN_05_68 … HU_DN_05_71)

| HU | Método | Ruta | UI |
|---|---|---|---|
| HU_DN_05_68 | GET | `/projects/{id}/sprints/{sprintId}/burndown` | `SprintBurndownChart` en pestaña Sprints |
| HU_DN_05_69–70 | POST | `/projects/{id}/sprints/{sprintId}/close` | Modal «Finalizar sprint» + destino incompletas |
| HU_DN_05_71 | GET | `/projects/{id}/sprints/history` | Sección «Historial de sprints» (colapsable) |

Mensajes literales: éxito cierre `Sprint finalizado correctamente.`; historial vacío `No hay sprints finalizados en este proyecto.`; fallo técnico vía `MESSAGES.loadFailure` / `MESSAGES.technicalFailure` en frontend.

**Verificación:** `tests/api/test_sprints_api.py` (burndown, close, history); frontend `npm run check` (285 tests Vitest, `fileParallelism: false` por estabilidad de mocks compartidos).

---

## EP-08 — Tablero Kanban (HU_DN_05_72 … HU_DN_05_76)

**Fecha de validación:** 2026-10-28  
**Ramas:** `feature/ep-08-kanban-kan` (ambos repositorios)  
**Directorio intocable:** `demo/` (preservado sin modificaciones)

### Contrato de Integración y Endpoints

| Método | Ruta | Rol | Propósito | Códigos / Mensajes |
|---|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/kanban` | Auth (Admin, Gerente, Dev) | Obtener tablero del sprint activo con 6 columnas estándar y tareas | 200 OK (`KanbanBoardResponse`); vacío si no hay sprint: `'No hay ningún sprint activo en este proyecto.'` |
| `PUT` | `/api/v1/projects/{project_id}/kanban/columns/{column_id}/wip` | Admin, Gerente | Configurar o reiniciar límite WIP por columna | 200 OK: `'Límite WIP actualizado correctamente.'`; 403 Forbidden para Dev; 400/422 límite < 1 |
| `PATCH` | `/api/v1/projects/{project_id}/tasks/{task_id}/status` | Auth (Dev sus tareas, Admin/Gerente) | Mover tarjeta entre columnas / cambiar estado de tarea | 200 OK: `'Estado de la tarea actualizado.'`; 403 Dev ajena: `'Solo puede cambiar el estado de sus propias tareas.'`; 400 Corrección manual: `'El estado Corrección solo cambia al reportar o resolver un fix.'` |
| `PATCH` | `/api/v1/projects/{project_id}/tasks/{task_id}/block` | Auth (Admin, Gerente, Dev) | Marcar o resolver impedimento o dependencia predecesora | 200 OK: `'Estado de bloqueo actualizado.'` |

### Matriz de Trazabilidad y Verificación E2E

| Historia de Usuario | Frontend | Backend | Reglas y Criterios Verificados |
|---|---|---|---|
| **HU_DN_05_72** | `ProjectKanbanTab.tsx`, `KanbanCard.tsx` | `GetKanbanBoardUseCase`, `GET /projects/{id}/kanban` | 6 columnas estándar (`TODO`, `IN_PROGRESS`, `CODE_REVIEW`, `TESTING`, `CORRECTION`, `DONE`). Tarjeta con título, tipo, avatar, HU padre y horas trabajadas vs estimadas con barra de progreso. Desarrollador solo ve sus tareas asignadas; Admin/Gerente ven todas. Mensaje si no hay sprint activo: `'No hay ningún sprint activo en este proyecto.'`. Fallo técnico: `'No fue posible cargar la información. Intente nuevamente.'`. |
| **HU_DN_05_73** | Drag & drop HTML5, selector "Mover a...", rollback visual | `ChangeStoryTaskStatusUseCase`, `PATCH /projects/{id}/tasks/{id}/status` | Arrastre y menú "Mover a...". Desarrollador restringido a sus tareas (`'Solo puede cambiar el estado de sus propias tareas.'`). Prohibición manual a/desde `CORRECTION` (`'El estado Corrección solo cambia al reportar o resolver un fix.'`). Éxito: `'Estado de la tarea actualizado.'`. Rollback visual automático ante rechazo de la API. |
| **HU_DN_05_74** | Cabecera de columna, badge de advertencia, `WipLimitModal.tsx` | `UpdateColumnWipLimitUseCase`, `PUT /projects/{id}/kanban/columns/{col}/wip` | Configuración de entero positivo o "Sin límite" (Admin/Gerente). Advertencia soft-limit en cabecera: `'Límite WIP superado ([Actual]/[Límite])'` en color ámbar sin bloquear movimiento. Éxito: `'Límite WIP actualizado correctamente.'`. Error: `'No fue posible completar la operación. Intente nuevamente.'`. |
| **HU_DN_05_75** | `KanbanFilterBar.tsx` | Filtrado dinámico en memoria de tarjetas | Filtros combinables: texto libre, selector de responsable, selector de historia del sprint, selector de tipo de tarea. Si no hay coincidencias: `'No se encontraron tarjetas con los filtros aplicados.'` con botón para restablecer filtros. |
| **HU_DN_05_76** | Badge de bloqueo en esquina, `TaskBlockModal.tsx` | `UpdateTaskBlockUseCase`, `PATCH /projects/{id}/tasks/{id}/block`, columnas `is_blocked` y `blocked_by_task_id` | Insignia con candado rojo en esquina de la tarjeta ante impedimento o tarea predecesora incompleta. Detalle y modal al hacer hover/clic. Reporte o resolución de impedimento con mensaje `'Estado de bloqueo actualizado.'`. |

### Resumen de Quality Gates

| Repositorio | Verificación | Resultado | Estado |
|---|---|---|---|
| Backend | `pytest tests/unit tests/application tests/api` | 324 pruebas pasadas (0 fallos) | APROBADO |
| Backend | `ruff check .` | 0 errores | APROBADO |
| Backend | `ruff format --check .` | 253 archivos formateados | APROBADO |
| Backend | `lint-imports` | 3 contratos cumplidos (BR-1, BR-2, BR-4) | APROBADO |
| Frontend | `npm run typecheck` | 0 errores TypeScript | APROBADO |
| Frontend | `npm run lint` | 0 errores / 0 advertencias ESLint | APROBADO |
| Frontend | `npm run format:check` | 100% código formateado con Prettier | APROBADO |
| Frontend | `npm run test:coverage` | 310 pruebas pasadas en 40 suites (cobertura funciones: 79.61% > 78%) | APROBADO |
| Frontend | `scan-secrets.mjs` | 0 secretos en 188 archivos inspeccionados | APROBADO |

---

## EP-09 — Documentación y base de conocimiento (HU_DN_06_77 … HU_DN_06_81)

**Ramas:** `feature/ep-09-documentation-doc` (backend + frontend).  
**Ruta SPA:** `/proyectos/:projectId/conocimiento` en `ProjectWorkspaceLayout`.

### Contrato de Integración y Endpoints

| Método | Ruta | Rol | Propósito | Códigos / Mensajes |
|---|---|---|---|---|
| `POST` | `/api/v1/projects/{project_id}/documentation` | Auth (Admin, Gerente, Dev) | Registrar nueva entrada en estado PENDING | 201 Created: `'Entrada registrada correctamente. Quedó pendiente de aprobación.'`; 400 si faltan título, categoría o contenido/URL |
| `PUT` | `/api/v1/projects/{project_id}/documentation/{id}` | Autor (PENDING/REJECTED), Admin, Gerente | Editar entrada existente; si estaba APPROVED vuelve a PENDING (RN-DOC-05) | 200 OK: `'Entrada actualizada correctamente.'`; 403 Forbidden para Dev ajeno o aprobada |
| `DELETE` | `/api/v1/projects/{project_id}/documentation/{id}` | Admin, Gerente | Borrado lógico de entrada de documentación | 200 OK: `'Entrada eliminada correctamente.'`; 403 Forbidden para Desarrollador |
| `GET` | `/api/v1/projects/{project_id}/documentation` | Auth (Admin, Gerente, Dev) | Listar entradas visibles del proyecto con entradas ancladas al inicio | 200 OK: lista de entradas (Dev solo aprobadas y propias); si vacío: `'No hay entradas de documentación.'` |
| `GET` | `/api/v1/projects/{project_id}/documentation/pending-approvals` | Admin, Gerente | Consultar cola de aprobación de entradas pendientes | 200 OK: lista de pendientes; si vacío: `'No hay entradas pendientes de aprobación.'`; 403 Forbidden para Desarrollador |
| `GET` | `/api/v1/projects/{project_id}/documentation/{id}` | Auth | Consulta directa por identificador | 200 OK; 403 Forbidden con `'No tiene acceso a esta entrada.'` si no es autor o entrada restringida |
| `PATCH` | `/api/v1/projects/{project_id}/documentation/{id}/visibility` | Admin, Gerente | Alternar visibilidad para desarrolladores | 200 OK: `'Visibilidad actualizada correctamente.'`; 400 si no aprobada: `'Solo se puede cambiar la visibilidad de entradas aprobadas.'`; 403 Dev |
| `POST` | `/api/v1/projects/{project_id}/documentation/{id}/approve` | Admin, Gerente | Aprobar entrada pendiente | 200 OK: `'Entrada aprobada correctamente.'`; 403 si autor intenta auto-aprobar: `'No puede aprobar su propia entrada.'` (RN-DOC-01) |
| `POST` | `/api/v1/projects/{project_id}/documentation/{id}/reject` | Admin, Gerente | Rechazar entrada pendiente con motivo opcional | 200 OK: `'Entrada rechazada correctamente.'`; 400 si no pendiente; 403 Dev |
| `POST` | `/api/v1/projects/{project_id}/documentation/{id}/resubmit` | Autor de entrada rechazada | Reenviar entrada rechazada a nueva revisión | 200 OK: `'Entrada reenviada a aprobación.'`; 400 si no rechazada: `'Solo se pueden reenviar entradas rechazadas.'`; 403 no autor |
| `PATCH` / `POST` | `/api/v1/projects/{project_id}/documentation/{id}/pin` | Admin, Gerente | Alternar anclado de entrada destacada al inicio (HU_DN_06_87, HU_DN_06_89) | 200 OK: `'Entrada anclada correctamente.'` / `'Entrada desanclada correctamente.'`; 403 Dev |

### Matriz de Trazabilidad y Verificación E2E

| Historia de Usuario | Frontend | Backend | Reglas y Criterios Verificados |
|---|---|---|---|
| **HU_DN_06_77** | Botón "Nueva entrada", modal `DocumentationModal`, validaciones locales, aviso RN-DOC-03 | `CreateDocumentationEntryUseCase`, `POST /projects/{id}/documentation` | Título obligatorio (<= 100 caracteres), categoría obligatoria (Técnica, Funcional, Reunión, General, Prompt), contenido o URL obligatorios, validación de URL, aviso de recurso externo (RN-DOC-03), estado inicial PENDING. Toast: `'Entrada registrada correctamente. Quedó pendiente de aprobación.'`. |
| **HU_DN_06_78** | Botón Editar en tarjeta (según `can_edit`), modal con datos precargados, aviso de reinicio de estado | `UpdateDocumentationEntryUseCase`, `PUT /projects/{id}/documentation/{id}` | Autor edita solo en PENDING/REJECTED; Admin/Gerente editan en cualquier estado. Si estaba APPROVED, regresa a PENDING (RN-DOC-05). Toast: `'Entrada actualizada correctamente.'`. |
| **HU_DN_06_79** | Botón Eliminar en tarjeta (según `can_delete`), modal `DeleteDocumentationModal` | `DeleteDocumentationEntryUseCase`, `DELETE /projects/{id}/documentation/{id}` | Diálogo de confirmación con texto exacto: `'¿Está seguro de que desea eliminar esta entrada?'`. Borrado lógico (`is_deleted = True`), solo Gerente/Admin. Toast: `'Entrada eliminada correctamente.'`. |
| **HU_DN_06_80** | Pestaña `ProjectKnowledgeTab`, grid de tarjetas, barra de filtros y búsqueda | `ListDocumentationEntriesUseCase`, `GET /projects/{id}/documentation` | Entradas ancladas (`is_pinned`) al inicio. Alcance de rol: Admin/Gerente ven todas; Desarrolladores solo aprobadas y propias. Filtros por búsqueda, categoría y estado. Estado vacío con `'No hay entradas de documentación.'`. |
| **HU_DN_06_81** | Manejo de error 403 Forbidden con toast y banner seguro | `GetDocumentationEntryUseCase`, `GET /projects/{id}/documentation/{id}` | Rechazo 403 con mensaje literal: `'No tiene acceso a esta entrada.'` ante consulta directa de entradas no autorizadas. |
| **HU_DN_06_82** | Botón/switch "Visible para devs" / "Oculto para devs" en tarjeta aprobada para Admin/Gerente | `ToggleDocumentationVisibilityUseCase`, `PATCH /projects/{id}/documentation/{id}/visibility` | Solo entradas en estado APPROVED permiten cambiar visibilidad. Admin y Gerente autorizados. Trazabilidad en `audit_logs` (RNF-SEG-07). Toast: `'Visibilidad actualizada correctamente.'`. |
| **HU_DN_06_83** | Subpestaña "Cola de aprobación" con badge de conteo en `ProjectKnowledgeTab` y `ApprovalQueueView` | `ListPendingDocumentationEntriesUseCase`, `GET /projects/{id}/documentation/pending-approvals` | Visualización exclusiva para Admin/Gerente. Lista con título, autor, categoría, fecha y botones directos Aprobar/Rechazar. Desarrollador denegado con HTTP 403 Forbidden. Estado vacío: `'No hay entradas pendientes de aprobación.'`. |
| **HU_DN_06_84** | Botón "Aprobar" directo en la cola de aprobación | `ApproveDocumentationEntryUseCase`, `POST /projects/{id}/documentation/{id}/approve` | Solo entradas en estado PENDING. Restricción RN-DOC-01: auto-aprobación deshabilitada en UI y rechazada con 403 `'No puede aprobar su propia entrada.'`. Transición a `APPROVED`, `is_visible_to_devs=True` por defecto, salida de cola, auditoría RNF-SEG-07. Toast: `'Entrada aprobada correctamente.'`. |
| **HU_DN_06_85** | Botón "Rechazar" y modal `RejectDocumentationModal` con motivo de rechazo opcional | `RejectDocumentationEntryUseCase`, `POST /projects/{id}/documentation/{id}/reject` | Solo entradas en estado PENDING. Transición a `REJECTED`, guardado de `rejection_reason`, salida de cola, ocultamiento a otros desarrolladores y auditoría RNF-SEG-07. Toast: `'Entrada rechazada correctamente.'`. |
| **HU_DN_06_86** | Botón "Reenviar a aprobación" en tarjeta rechazada y modal `DocumentationModal` (modo resubmit) | `ResubmitDocumentationEntryUseCase`, `POST /projects/{id}/documentation/{id}/resubmit` | Exclusivo para el autor de la entrada. Solo entradas en estado `REJECTED` (error `'Solo se pueden reenviar entradas rechazadas.'`). Retroalimentación previa consultable. Paso a `PENDING`, retorno a la cola y auditoría. Toast: `'Entrada reenviada a aprobación.'`. |
| **HU_DN_06_87** | Control de anclado con ícono Pin en tarjeta, título dinámico "Anclar al inicio" / "Desanclar", tarjeta con fondo y borde destacado (`border-amber-500/30 bg-[#161722]`), insignia "Anclado" y toast de éxito | `ToggleDocumentationPinUseCase`, `PATCH/POST /projects/{id}/documentation/{id}/pin` | Restricción estricta para Admin y Gerente. Desarrolladores bloqueados (403 Forbidden). Al anclar, la entrada pasa al inicio de la lista destacada. Mensajes exactos: `'Entrada anclada correctamente.'` / `'Entrada desanclada correctamente.'`. Fallo técnico: `'No fue posible completar la operación. Intente nuevamente.'`. Auditoría RNF-SEG-07 (`action: PIN / UNPIN`). |
| **HU_DN_06_89** | Conmutación directa sin modal ni formulario, reordenamiento instantáneo de entradas con ancladas en la cabecera y restauración al orden normal al desanclar | `ToggleDocumentationPinUseCase`, ordenamiento `is_pinned.desc(), created_at.desc()` | Sin captura de datos. Las entradas ancladas aparecen destacadas al inicio; al desanclar vuelven a su posición cronológica original. Mensajes de confirmación y soporte de respuesta corta (`'Entrada anclada.'` / `'Entrada desanclada.'`). |

### Resumen de Quality Gates

| Repositorio | Verificación | Resultado | Estado |
|---|---|---|---|
| Backend | `pytest` | 349 pruebas pasadas (0 fallos) | APROBADO |
| Backend | `ruff check .` | 0 errores | APROBADO |
| Backend | `ruff format --check .` | 271 archivos formateados correctamente | APROBADO |
| Backend | `lint-imports` | 3 contratos cumplidos (BR-1, BR-2, BR-4) | APROBADO |
| Backend | `scan_secrets.py` | 0 secretos detectados | APROBADO |
| Frontend | `npm run typecheck` | 0 errores TypeScript | APROBADO |
| Frontend | `npm run lint` | 0 errores / 0 advertencias ESLint | APROBADO |
| Frontend | `npm run format:check` | 100% código formateado con Prettier | APROBADO |
| Frontend | `npm run test:coverage` | 333 pruebas pasadas en 42 suites (statements 81.3%, lines 84.25%) | APROBADO |
| Frontend | `scan-secrets.mjs` | 0 secretos detectados | APROBADO |



---

## Épica 11: Issues y evidencias (HU_DN_07_97 … HU_DN_07_101)

### Contrato Compartido de API y Respuestas

| Método | Endpoint | Rol Mínimo | Propósito | Respuesta Esperada |
|---|---|---|---|---|
| `POST` | `/api/v1/projects/{project_id}/issues` | Miembro activo (Admin, Gerente, Dev) | Crear un nuevo issue (Fix) | 201 Created: `{"message": "Issue creado correctamente.", "issue": {...}}`; 400 Validation Error; Idempotency-Key soportada |
| `GET` | `/api/v1/projects/{project_id}/issues` | Miembro activo | Listar issues con orden por defecto, filtros y cursor | 200 OK: `{"items": [...], "next_cursor": "...", "total": N}`; si vacío: `'El proyecto no tiene issues.'` o `'No se encontraron issues con los filtros aplicados.'` |
| `GET` | `/api/v1/projects/{project_id}/issues/{issue_id}` | Miembro activo | Consultar detalle de un issue | 200 OK: `IssueDetail` con evidencias firmadas (expiran en 5 min) y resumen consultivo de IA; 404 si no existe |
| `POST` | `/api/v1/projects/{project_id}/issues/{issue_id}/evidences` | Miembro activo | Adjuntar evidencia (multipart/form-data) | 201 Created: `{"message": "Evidencia adjuntada correctamente.", "evidence": {...}}`; 400 si formato no admitido o límite excedido; 409 si duplicado SHA-256 |
| `GET` | `/api/v1/projects/{project_id}/issues/{issue_id}/evidences/{id}/content` | Público con URL firmada | Descarga/visualización de contenido | 200 OK con binary content y mime-type; 403 si firma HMAC alterada o timestamp expirado (> 5 min) |

### Matriz de Trazabilidad y Verificación E2E

| Historia de Usuario | Frontend | Backend | Reglas y Criterios Verificados |
|---|---|---|---|
| **HU_DN_07_97** | Botón "Nuevo fix" en pestaña "Issues", modal `CreateIssueModal`, validaciones locales de título (1-100), descripción (<=5000), severidad y tipo. Toast de éxito. | `CreateIssueUseCase`, `POST /projects/{id}/issues` | Título obligatorio, longitud máx 100 caracteres; descripción opcional máx 5000 caracteres; severidad obligatoria (Baja, Media, Alta, Crítica); tipo obligatorio (Bug, Regresión, Rendimiento, Seguridad, UX). Idempotency-Key devuelve el issue sin duplicar. Notificación encolada. Estado inicial `open`. |
| **HU_DN_07_98** | Botón "Adjuntar evidencia", modal `AddEvidenceModal`, barra de progreso, validación de tipo y peso. Toast de éxito. | `AttachEvidenceUseCase`, `POST /projects/{id}/issues/{id}/evidences` | Formatos admitidos: Imagen (<= 5MB, JPG/PNG/WEBP), Video (<= 25MB y 60s, MP4/WEBM), Registro (<= 1MB, LOG/TXT). Rechazo de polyglots. Stripping de EXIF en imágenes. Detección de duplicados por hash SHA-256 (`'Ya existe una evidencia idéntica asociada a este issue.'`). Almacenamiento privado seguro con UUID. |
| **HU_DN_07_99** | Pestaña `ProjectIssuesTab`, listado en columna izquierda con badges de severidad, estado, tipo, fecha, responsable y conteo de evidencias. Paginación con cursor. | `ListIssuesUseCase`, `GET /projects/{id}/issues` | Orden por defecto: abiertos primero (`open`, `in-progress`), severidad (`critical` > `high` > `medium` > `low`), fecha desc. Paginación por cursor de 25 elementos. Restricción para miembros activos. Estado vacío: `'El proyecto no tiene issues.'`. |
| **HU_DN_07_100** | Vista de detalle de issue en columna derecha con campos generales, nota de resolución, responsable, previsualización de evidencias y sección consultiva de IA (DA-08). | `GetIssueDetailUseCase` y `DownloadEvidenceUseCase` | URLs de evidencia firmadas con HMAC SHA-256 y vencimiento estricto de 5 minutos (300 s). Rechazo con 403 Forbidden ante firmas inválidas o expiradas. Descarga y vista previa de evidencias funcional. |
| **HU_DN_07_101** | Barra de filtros combinables (Estado, Severidad, Tipo) sincronizada en URL con `useSearchParams` y reseteo de cursor. | `ListIssuesUseCase` con filtros en queries | Filtrado combinado en servidor con AND lógico. Mensaje literal sin coincidencias: `'No se encontraron issues con los filtros aplicados.'`. |

### Resumen de Quality Gates y Scripts QA

| Repositorio | Verificación | Resultado | Estado |
|---|---|---|---|
| Backend | `tests/unit/test_fixes_domain.py` | 9 pruebas unitarias pasando | APROBADO |
| Backend | `tests/api/test_issues_api.py` | 5 pruebas integrales de API pasando | APROBADO |
| Backend | `scripts/qa_console_ep11_runner.py` | 7 pasos de QA automatizados (100% OK) | APROBADO |
| Backend | `scripts/scan_secrets.py --all` | 0 secretos detectados (349 archivos) | APROBADO |
| Backend | `BR-4 Module Isolation` | `app.modules.fixes` aislado e independiente | APROBADO |
| Frontend | `src/features/issues/validation.test.ts` | Pruebas de validación unitarias pasando | APROBADO |
| Frontend | `src/features/issues/api.test.ts` | Pruebas de cliente API pasando | APROBADO |
| Frontend | `src/features/issues/ProjectIssuesTab.test.tsx` | Pruebas de integración de componentes pasando | APROBADO |
| Frontend | Escaneo de secretos | 0 secretos detectados (213 archivos) | APROBADO |

---

## Continuación Épica 11: Ciclo de vida de issues y vínculo con tareas (HU_DN_07_102 … HU_DN_07_105)

### Contrato Compartido de API y Respuestas

| Método | Endpoint | Rol Mínimo | Propósito | Respuesta Esperada |
|---|---|---|---|---|
| `PATCH` | `/api/v1/projects/{project_id}/issues/{issue_id}/assignee` | Administrador o Gerente | Asignar responsable (desarrollador miembro activo) | 200 OK: `{"message": "...", "issue": {...}}`; 403 si rol es Desarrollador; 409 Conflict si `version` obsoleta |
| `POST` | `/api/v1/projects/{project_id}/issues/{issue_id}/resolve` | Miembro activo del proyecto | Resolver issue con nota y actualizar tarea si era el último issue abierto | 200 OK: `{"message": "...", "issue": {...}, "task_status": ...}`; 400/422 si nota vacía o > 2000 chars; 409 Conflict por concurrencia |
| `POST` | `/api/v1/projects/{project_id}/issues/{issue_id}/close` | Administrador o Gerente | Cerrar un issue en estado `resolved` y restaurar tarea si aplica | 200 OK: `{"message": "...", "issue": {...}, "task_status": ...}`; 403 si Desarrollador; 409 si no está `resolved` o `version` desactualizada |
| `POST` | `/api/v1/projects/{project_id}/tasks/{task_id}/report-fix` | Administrador, Gerente o asignado | Reportar fix desde Backlog/Kanban y mover tarea atómicamente a `CORRECTION` | 201 Created: `{"message": "...", "issue": {...}, "task_status": "CORRECTION"}`; soporta `Idempotency-Key`; rollback total ante fallo |

### Matriz de Trazabilidad y Verificación E2E

| Historia de Usuario | Frontend | Backend | Reglas y Criterios Verificados |
|---|---|---|---|
| **HU_DN_07_102** | Selector `Responsable` en `ProjectIssuesTab` cargado con desarrolladores activos y recarga automática ante HTTP 409. Deshabilitado para desarrolladores. | `AssignIssueUseCase`, `PATCH /projects/{id}/issues/{id}/assignee` | Solo Administrador o Gerente pueden asignar. Destinatario debe ser desarrollador miembro activo. Bloqueo optimista por `version`. Notificación al asignado y registro transaccional en `outbox_events`. |
| **HU_DN_07_103** | Modal `ResolveIssueModal` (nota obligatoria <=2000 chars), botones `Resolver` y `Cerrar issue` (solo Admin/Gerente). | `ResolveIssueUseCase`, `CloseIssueUseCase` | Nota de resolución obligatoria (1..2000 chars). Cierre (`resolved` -> `closed`) exclusivo de Admin/Gerente. Bloqueo optimista en ambas transiciones y notificación al creador. |
| **HU_DN_07_104** | Botón `Reportar fix` en Backlog (`TaskWorkModal`) y Kanban (`KanbanCard`/`ProjectKanbanTab`), título `Fix: ${task.name}` e insignia `En corrección`. | `ReportTaskFixUseCase`, `POST /projects/{id}/tasks/{id}/report-fix` | Transacción atómica que crea issue con `task_id` y pasa tarea a `CORRECTION` guardando `status_before_correction` solo en el primer fix activo; rollback completo ante fallos (verificado con inyección de fallo en outbox). |
| **HU_DN_07_105** | Selector condicional `Estado de la tarea` en `ResolveIssueModal` prellenado con `task_previous_status` o `IN_PROGRESS`; bloqueado si `other_open_issues_count > 0`. | `ResolveIssueUseCase`, `CloseIssueUseCase`, `resolve_restorable_task_status` | La tarea solo sale de `CORRECTION` al resolver/cerrar su último issue abierto vinculado; respaldo con `status_before_correction` o `'IN_PROGRESS'` cuando es nulo. |

### Resumen de Quality Gates y Scripts QA (Continuación EP-11)

| Repositorio | Verificación | Resultado | Estado |
|---|---|---|---|
| Backend | `pytest tests/unit/test_fixes_domain.py tests/api/test_issues_api.py tests/api/test_issues_lifecycle_api.py -v` | 22 pruebas unitarias y de API pasando | APROBADO |
| Backend | `python -m pytest --cov=app --cov-fail-under=80` | 482 passed, 2 skipped, cobertura 81.39% | APROBADO |
| Backend | `tests/integration/test_postgres_schema_and_registration.py` + `test_postgres_login_sessions.py` | 10 passed, migración `021_ep11_issue_task_outbox` verificada | APROBADO |
| Backend | `ruff check .`, `ruff format --check .`, `mypy .`, `lint-imports` | 0 errores lint/tipos (317 archivos), 3 contratos cumplidos | APROBADO |
| Backend | `scripts/qa_console_ep11_part2_runner.py` | Ejecución HTTP en vivo (`HU_DN_07_102`..`105` PASSED, 8 outbox events) | APROBADO |
| Backend | `python scripts/scan_secrets.py --all` | 0 secretos detectados (365 archivos) | APROBADO |
| Frontend | `npx vitest run src/features/issues src/features/backlog src/features/kanban` | 8 archivos, 56/56 pruebas pasando | APROBADO |
| Frontend | `npm run typecheck` y `npm run build` | 0 errores TS, bundle Vite generado (2037 módulos, 1.46s) | APROBADO |
| Frontend | `node scripts/scan-secrets.mjs` | 0 secretos detectados (226 archivos) | APROBADO |

---

## Épica 12: Análisis de IA por imagen y video (HU_DN_07_106 … HU_DN_07_110)

### Contrato Compartido de API y Respuestas

| Método | Endpoint | Rol Mínimo | Propósito | Respuesta Esperada |
|---|---|---|---|---|
| `POST` | `/api/v1/projects/{projectId}/issues/{issueId}/ai-analyses` | Miembro activo del proyecto | Solicitar análisis visual de IA sobre imagen/video con checkbox de privacidad | 202 Accepted (`{"analysis_id": "...", "status": "PENDING"}`); 200 OK con `reused: True` si ya existe análisis previo idéntico; 400 si checkbox es falso; 429 si cuota agotada |
| `GET` | `/api/v1/projects/{projectId}/issues/{issueId}/ai-analyses/{analysisId}` | Miembro activo del proyecto | Consultar estado y resultado del análisis | 200 OK con 3 bloques estructurados (`problem_description`, `probable_cause`, `suggested_solution` <= 150 palabras), distintivo rojo de advertencia y fallback de contexto insuficiente |
| `GET` | `/api/v1/projects/{projectId}/issues/{issueId}/ai-analyses` | Miembro activo del proyecto | Historial de respuestas de IA almacenadas para el issue | 200 OK: `{"items": [{"id": "...", "requested_by": {...}, "created_at": "...", "validation_status": "...", "summary": "..."}]}`; excluye eliminados lógicos |
| `DELETE` | `/api/v1/projects/{projectId}/issues/{issueId}/ai-analyses/{analysisId}` | Administrador, Gerente o Creador | Eliminación lógica de una respuesta de IA | 200 OK: `{"message": "Respuesta de IA eliminada correctamente."}`; 403 si otro usuario; 400 si `status == 'PROCESSING'`; registra en `audit_logs` |
| `POST` | `/api/v1/ai/voice-transcribe` | Usuario autenticado | Transcripción de voz híbrida y resiliente (Whisper/Gemini REST) | 200 OK: `{"recognized_text": "..."}`; fallback automático sin error al usuario; cuotas separadas de chat y cooldown |

### Matriz de Trazabilidad y Verificación E2E

| Historia de Usuario | Frontend | Backend | Reglas y Criterios Verificados |
|---|---|---|---|
| **HU_DN_07_106** | `AiAnalysisSection`: Casilla obligatoria *"Confirmo que la evidencia no contiene contraseñas, tokens ni datos personales."*, botón *Analizar con IA* reactivo, sondeo de estado cada 2s hasta 30s. | `RequestAiAnalysisUseCase`: Encolado asíncrono no bloqueante, cálculo de `reuse_key = SHA-256(evidence.sha256 \|\| prompt_version)`, cuotas diarias independientes (`ai_user_daily_limit`, `ai_vision_daily_limit`). | El análisis no se inicia sin confirmación explícita. Respuestas previas con idéntico hash son reutilizadas instantáneamente sin llamadas a APIs de pago externas. |
| **HU_DN_07_107** | Renderizado de tarjeta con 3 bloques destacados, distintivo rojo en cabecera *"Sugerencia generada por IA no verificada"*, fallback *"No hay contexto suficiente para proponer una solución."*, texto plano sin ejecución de scripts. | `GetAiAnalysisStatusUseCase` y `DefaultVisionAnalysisProvider`: Extracción estructurada y validación de longitud <= 150 palabras totales, escape estricto de HTML y marcado. | Cumplimiento del límite de 150 palabras y advertencia visual permanente requerida por el estándar de seguridad y privacidad. |
| **HU_DN_07_108** | Sección *"Historial de análisis de IA"* con nombre del solicitante, fecha formateada, etiqueta de estado de validación humana (`Pendiente de validación`, `Validada`, `Rechazada`) y resumen expandible. | `ListAiAnalysesUseCase`: Filtrado con `deleted_at IS NULL`, orden cronológico descendente, control de membresía activa de proyecto. | Visualización ordenada del historial; estado vacío literal *"Este issue no tiene respuestas de IA."*. Acceso restringido a miembros. |
| **HU_DN_07_109** | Botón de eliminar con diálogo modal de confirmación `ProjectModal` (*"¿Está seguro de que desea eliminar esta respuesta de IA?"*), control de roles para ocultar botón si no corresponde. | `DeleteAiAnalysisUseCase`: Restricción a Admin, Gerente o Creador, bloqueo si `status == 'PROCESSING'`, soft delete (`deleted_at`, `deleted_by`) y auditoría en `audit_logs` (`ai_analysis.deleted`). | Eliminación lógica sin mutación colateral de estado del issue ni de la tarea asociada. |
| **HU_DN_07_110** | Manejo de códigos de error (`NO_EVIDENCE`, `UNSUPPORTED_FORMAT`, `AI_QUOTA_EXHAUSTED`, etc.) con mensajes amigables y botón *"Reintentar"* que preserva la evidencia y checkbox. | Mapeo tipado en `_translate_issue_error` y códigos de error normalizados en `app/orchestration/error_handling.py`. | Permite reintentar de inmediato sin tener que volver a cargar la evidencia en el formulario. |
| **HU_DN_07_111** | Botón *"Validar"* visible solo para Admin y Gerente cuando la propuesta está en estado `PENDING_VALIDATION`, toast `'Respuesta de IA validada correctamente.'` y cambio de insignia a `Validada`. | `ValidateAiAnalysisUseCase`: Restricción RBAC (Admin/Manager), validación de estado previo `PENDING_VALIDATION` (409 ante otro estado), transición a `VALIDATED`, registro de `validated_by` y `validated_at`. | Validación humana formal registrada con usuario y timestamp. Bloqueo 409 si ya está validada. |
| **HU_DN_07_112** | Botón *"Rechazar"* visible para Admin y Gerente en estados pendientes y validadas, toast `'Respuesta de IA rechazada.'` y cambio de insignia a `Rechazada`. | `RejectAiAnalysisUseCase`: Restricción RBAC (Admin/Manager), bloqueo de re-rechazo (409 si ya está `REJECTED`), transición a `REJECTED`, registro de `rejected_by` y `rejected_at`. | Permite rechazar propuestas incorrectas e invalidar propuestas previamente validadas. |
| **HU_DN_07_113** | Banner visible `'Esta propuesta de IA no ha sido validada. Requiere validación de un Administrador o Gerente antes de actuar.'` con icono `AlertTriangle` mientras no esté validada; nota informativa `'Validada por {name} el {date}.'` con `CheckCircle`. | `GetAiAnalysisStatusUseCase`: Cálculo server-side de `requires_human_validation = (validation_status != VALIDATED)` y resolución de nombres de auditoría. Contrato DA-08 Mutación Cero garantizado (sin cambios en `fixes` ni `story_tasks`). | Advertencia constante y garantía arquitectural de que la IA nunca muta datos de incidencias ni tareas. |
| **Resilient Voice** | `useVoiceCapture`: Captura de audio en navegador WebM/Opus enviada en memoria a `POST /ai/voice-transcribe`. | `HybridTranscriptionService`: Whisper con fallback silencioso a cadena Gemini REST (`gemini-3.5-transcribe` o multimodales), cooldown de fallos y filtro de silencio (`[SILENCIO]`). | Transcripción de voz tolerante a fallos de cuota, red o proveedor sin interrumpir al usuario. |

## EP-13 — Métricas de IA e interacciones (IAM)

| Método | Endpoint | Rol | Propósito |
|---|---|---|---|
| `GET` | `/api/v1/ai/metrics/summary` | Admin, Gerente | Totales (excluye `METRICS_QUERY` y `counts_as_usage=false`) |
| `GET` | `/api/v1/ai/metrics/by-user` | Admin, Gerente | Desglose por usuario |
| `GET` | `/api/v1/ai/metrics/interactions` | Admin, Gerente | Listado paginado del registro |
| `GET` | `/api/v1/ai/interactions/{id}` | Admin, Gerente (alcance) | Detalle con pasos y valoración |
| `PUT` | `/api/v1/ai/interactions/{id}/rating` | Autor de la interacción | Valoración 1–5 |

Períodos: `today`, `7d`, `30d`, `month`, `custom` (`from`/`to` UTC). Desarrollador: HTTP 403 con mensaje IAM. Asistente (HU 118): intents `METRICS_*` resueltos por `AiMetricsService` sin LLM.

### Resumen de Quality Gates y Scripts QA (Épica 12)

| Repositorio | Verificación | Resultado | Estado |
|---|---|---|---|
| Backend | `pytest tests/unit/test_hybrid_transcription.py tests/unit/test_ai_analysis_domain.py tests/unit/test_ai_analysis_stress_audit.py tests/api/test_ai_analysis_api.py` | 42 pruebas unitarias, de API y estrés pasando | APROBADO |
| Backend | `pytest tests/` | 524 passed, 2 skipped (100% pasando) | APROBADO |
| Backend | Migraciones PostgreSQL | Migraciones `022_ep12_ai_analyses` y `023_ep12_ai_usage_len` aplicadas e índices verificados | APROBADO |
| Backend | `ruff check .`, `ruff format --check .`, `mypy app`, `lint-imports` | 0 errores (231 archivos app, 3 contratos cumplidos) | APROBADO |
| Backend | `scripts/qa_console_ep12_runner.py` | QA interactivo en vivo contra Uvicorn con suite de estrés (100% OK, 0 errores) | APROBADO |
| Backend | `python scripts/scan_secrets.py` | 0 secretos detectados | APROBADO |
| Frontend | `npx vitest run src/features/issues` | 5 suites, 37 pruebas pasando | APROBADO |
| Frontend | `npm run test` (suite completa) | 52 archivos, 393 pruebas pasando | APROBADO |
| Frontend | `npm run typecheck` y `npm run build` | 0 errores TypeScript, build Vite de producción exitoso en < 1s | APROBADO |
| Frontend | `npm run lint` y `npm run format:check` | 0 errores/warnings ESLint, Prettier verificado | APROBADO |
| Frontend | `node scripts/scan-secrets.mjs` | 0 secretos detectados (228 archivos) | APROBADO |

## EP-14 — Notificaciones (contrato API)

| Método | Ruta | Uso |
|---|---|---|
| `GET` | `/api/v1/notifications` | Bandeja paginada (`items`, `next_cursor`) |
| `GET` | `/api/v1/notifications/unread-count` | Insignia (`Cache-Control: no-store`) |
| `POST` | `/api/v1/notifications/read` | Marcar lote (máx. 100) |
| `POST` | `/api/v1/notifications/read-all` | Marcar todas |
| `POST` | `/api/v1/notifications/{id}/open` | Ruta segura + marcar leída |
| `POST` | `/api/v1/notifications/delete-all` | Borrado con `{ "confirm": true }` |

Creación solo por eventos de dominio (sin `POST /notifications`). Frontend: campana global + `/notificaciones`, polling 30 s (rama `feature/ep-14-notificaciones`).

## EP-15 — Paleta de comandos (contrato API)

| Método | Ruta | Auth | Respuesta |
|---|---|---|---|
| `GET` | `/api/v1/commands` | Sesión válida | `catalog_version`, `commands[]`, `projects[]`; `Cache-Control: no-store` |
| | | | 401 `UNAUTHENTICATED` sin sesión |

El catálogo visible lo decide el servidor (`CMD-01`). El cliente indexa una vez por sesión y busca en memoria (RNF-REN-09).

## EP-16 — DevOps simulado (contrato API)

| Método | Ruta | Auth | Respuesta |
|---|---|---|---|
| `GET` | `/api/v1/projects/{projectId}/devops/pipeline/latest` | Miembro activo | Última ejecución simulada o `run_id: null` |
| `POST` | `/api/v1/projects/{projectId}/devops/pipeline/runs` | Admin/Gerente miembro | 201 nueva ejecución; 429 `COOLDOWN_ACTIVE`; 403 desarrollador |

Frontend: `/proyectos/:id/devops`, distintivo **Simulado**, polling 5 s mientras haya etapa `EN_EJECUCION`.

## EP-17 — Diseño a historias de usuario (DIS — contrato API)

| Método | Ruta | Auth / Rol | Respuesta |
|---|---|---|---|
| `POST` | `/api/v1/projects/{p}/design-intake/uploads` | Miembro activo | 201 carga (1–8 imágenes, EXIF fuera, URLs firmadas); 413/415/422 |
| `GET` | `/api/v1/projects/{p}/design-intake/uploads` | Miembro activo | Lista de cargas y último análisis |
| `GET` | `/api/v1/projects/{p}/design-intake/images/{img}/content` | Miembro + firma HMAC | Binario imagen privada (`Cache-Control: no-store`) |
| `POST` | `/api/v1/projects/{p}/design-intake/uploads/{u}/analyses` | Miembro activo | 202 `PENDING` (`BackgroundTasks`) o 200 `reused: true` (DIS-10); 429 cuota |
| `GET` | `/api/v1/projects/{p}/design-intake/analyses/{a}` | Miembro activo | Estado (`PENDING`/`PROCESSING`/`DONE`/`FAILED`), pantallas, flujos, observaciones |
| `POST` | `/api/v1/projects/{p}/design-intake/analyses/{a}/validate` | Admin o Gerente | 200 `VALIDATED`; 403 desarrollador |
| `POST` | `/api/v1/projects/{p}/design-intake/analyses/{a}/reject` | Admin o Gerente | 200 `REJECTED`; 403 desarrollador |
| `POST` | `/api/v1/projects/{p}/design-intake/analyses/{a}/drafts` | Miembro activo | 202/generación textual `dis-draft-v1`; 409 si análisis no validado |
| `GET` | `/api/v1/projects/{p}/design-intake/analyses/{a}/drafts` | Miembro activo | `items[]`, `trace_coverage_percent`, contadores |
| `PATCH` | `/api/v1/projects/{p}/design-intake/drafts/{d}` | Autor / Admin / Gerente | 200 versión +1; 409 `VERSION_CONFLICT` o `DRAFT_IMPORTED` |
| `POST` | `/api/v1/projects/{p}/design-intake/drafts/{d}/confirm` | Autor / Admin / Gerente | 200 `CONFIRMED`; 409 `DUPLICATE_UNRESOLVED` si ≥ 0,9 sin override |
| `POST` | `/api/v1/projects/{p}/design-intake/drafts/{d}/discard` | Autor / Admin / Gerente | 200 `DISCARDED` (conservado para auditoría) |
| `POST` | `/api/v1/projects/{p}/design-intake/drafts/{d}/clone` | Autor / Admin / Gerente | 201 nueva versión editable de borrador confirmado |
| `GET` | `/api/v1/projects/{p}/design-intake/drafts/{d}/history` | Miembro activo | Historial de cambios del borrador |
| `GET` | `/api/v1/projects/{p}/design-intake/drafts/{d}/placement` | Miembro activo | Épica/sprint sugeridos y duplicados `pg_trgm` del proyecto |
| `POST` | `/api/v1/projects/{p}/design-intake/drafts/import` | Admin o Gerente (`Idempotency-Key`) | 200 `{ imported[], failed[], message }` (parcial + idempotente) |
| `GET` | `/api/v1/projects/{p}/design-intake/drafts/{d}/markdown` | Miembro activo | `text/markdown` descargable con plantilla determinista del proyecto |

Frontend: `/proyectos/:projectId/diseno-historias` enlazado desde la barra de pestañas del proyecto, desde Backlog (`ProjectBacklogTab`) y desde Conocimiento (`ProjectKnowledgeTab`).

## EP-18 — Asesor de marketing para campañas (MKT — contrato API)

| Método | Ruta | Auth / Rol | Respuesta |
|---|---|---|---|
| `POST` | `/api/v1/projects/{p}/marketing/queries` | Miembro activo | 201 consulta (`1–3` imágenes/videos, brief 20–2000 con PII redactado, checkbox obligatorio); 413/415/422 |
| `GET` | `/api/v1/projects/{p}/marketing/queries` | Miembro activo | Historial paginado (20/página) filtrable por `author_id`, `language`, `status` |
| `GET` | `/api/v1/projects/{p}/marketing/queries/{q}` | Miembro activo | Detalle completo de solo lectura (adjuntos firmados, snapshot, análisis, sugerencia, reconocimientos) |
| `DELETE` | `/api/v1/projects/{p}/marketing/queries/{q}` | Autor o Admin | 200 eliminación en cascada (BD + disco) y registro sin contenido en `audit_logs`; 403 otros roles |
| `GET` | `/api/v1/projects/{p}/marketing/assets/{a}/content` | Miembro + firma HMAC | Binario privado (`Cache-Control: no-store`, `X-Content-Type-Options: nosniff`); 403 firma inválida/expirada |
| `GET` | `/api/v1/projects/{p}/marketing/completed-features` | Miembro activo | Solo historias terminadas (todas las tareas `DONE`, ≥ 1 tarea) sin tareas/logs |
| `POST` | `/api/v1/projects/{p}/marketing/queries/{q}/context/preview` | Miembro activo | Vista previa exacta del texto de contexto y conteo de caracteres (≤ 12 000) |
| `POST` | `/api/v1/projects/{p}/marketing/queries/{q}/context/confirm` | Miembro activo | Congela snapshot inmutable (≤ 10 historias); 409 si ya existe snapshot |
| `POST` | `/api/v1/projects/{p}/marketing/queries/{q}/analyze-assets` | Miembro activo | Análisis `mkt-asset-v1` (1 fps máx. 30 frames en video), reuso por SHA-256 (MKT-13), cuota 15/día |
| `POST` | `/api/v1/projects/{p}/marketing/queries/{q}/suggest` | Miembro activo | Sugerencia bilingüe `mkt-suggestion-v1` (canales = 100%, MKT-10), referencias HTTPS opcionales, hallazgos `mkt-compliance-v1`, cuota 10/día |
| `POST` | `/api/v1/projects/{p}/marketing/queries/{q}/acknowledge` | Miembro activo | Registra reconocimiento obligatorio de cumplimiento (`user_id`, `rules_version`, `had_high_severity`, timestamp) |
| `GET` | `/api/v1/projects/{p}/marketing/queries/{q}/markdown` | Miembro activo | `text/markdown` determinista con cabecera de IA no verificada; 409 `COMPLIANCE_ACK_REQUIRED` antes de reconocer |

Eventos transversales: `PATCH /api/v1/projects/{p}/tasks/{t}/status` → `DONE` (última tarea de historia) emite `FEATURE_COMPLETED` en `notifications` con `POST /api/v1/notifications/{id}/open` → `/proyectos/{p}/marketing?story={id}`; `GET /api/v1/commands` incluye `CMD-PRJ-MARKETING`.
Frontend: `/proyectos/:projectId/marketing` (pestaña `Marketing` en `projectWorkspaceTabs.ts`), límite Nginx actualizado a `55m` y `media-src 'self' blob:`.
