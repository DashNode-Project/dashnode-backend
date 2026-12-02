# Estructura de código (backend) — cambios de EP-01

Arquitectura hexagonal por módulos, verificada con `import-linter` (BR-1 API sin acceso a ORM, BR-2 dominio puro,
BR-4 módulos independientes incluso de forma transitiva).

```
app/
  main.py                      Composición: handlers de error, middleware, routers, autenticador de sesión
  config.py                    Settings (solo variables de entorno, fail-fast, perfil de producción endurecido)
  cli/seed.py                  Usuarios locales desde SEED_* (bloqueado en producción)
  modules/auth/
    domain/                    entities (User, UserSession, LoginAttempt), rules, messages, errors, ports
    application/               use_cases (RegisterManager), session_use_cases (Login, Logout, AuthenticateSession),
                               dtos, mappers
    infrastructure/            models (users, sessions, login_attempts), repositories, session_tokens
    api/routes.py              /register /login /logout /session
  orchestration/
    auth_container.py          Cableado de casos de uso del módulo auth
    security.py                get_current_user/get_current_session (cookie) sin importar el módulo auth
    error_handling.py          Contrato de error único; sin eco de valores ni internos
    middleware.py              Cabeceras de seguridad + validación de Origin (CSRF)
  shared/
    domain/errors.py           AppError / ErrorKind
    application/identity.py    CurrentUser, CurrentSession
    infrastructure/            hasher (Argon2id con parámetros de entorno), types.UtcDateTime, database
migrations/versions/           001 esquema inicial, 002 sesiones e intentos de acceso
scripts/                       generate_env.py, scan_secrets.py
tests/
  unit/ application/ api/ integration/   fakes.py, support.py, conftest.py (fixtures SQLite y PostgreSQL)
```

## Dependencias entre capas relevantes

- `security.py` no conoce `auth`: `app.main` registra la fábrica del autenticador. Así los módulos
  `projects`, `tasks` y `notifications` solo dependen de `CurrentUser` (BR-4).
- Los casos de uso reciben puertos (`Clock`, `IdGenerator`, `PasswordHasher`, repositorios, `UnitOfWork`),
  por lo que se prueban con dobles en memoria (`tests/fakes.py`).

## Archivos retirados

`app/modules/auth/infrastructure/token_service.py` y la dependencia `pyjwt` (reemplazados por sesiones de servidor).

## EP-03 — Proyectos (HU_DN_02_22 … HU_DN_02_26)

```
app/modules/projects/
  domain/          entities (prioridad, estado), messages (literales HU), rules, ports (+ ManagerLookup)
  application/     use_cases (crear, editar, estado, gerente, soft delete), access.py, mappers.py, dtos.py
  infrastructure/  models (projects + deleted_at), repositories (cascada lógica tareas)
  api/routes.py    stub documental; HTTP real en orchestration
app/orchestration/
  project_routes.py           POST/PATCH/DELETE /api/v1/projects…
  project_manager_lookup.py   puerto ManagerLookup → repositorio auth (sin importar módulo auth desde projects)
  projects_container.py       fábricas de casos de uso
migrations/versions/005_project_ep03_fields.py
tests/api/test_projects_ep03_api.py
```

`GET /api/v1/auth/managers` lista gerentes activos para formularios (auth module).

## EP-04 / EP-05 — Disponibilidad y Reuniones (HU_DN_02_32 … HU_DN_02_34, HU_DN_03_35 … HU_DN_03_41)

```
app/modules/availability/
  domain/          entities (TimeSlot, UserAvailability, Meeting, MeetingParticipant, VALID_MEETING_TYPES, VALID_PARTICIPANT_RESPONSES), rules, messages, ports (AvailabilityRepository, TeamMembersLookup, ProjectLookup, NotificationSender, UserLookup)
  application/     use_cases (SaveUserAvailability, GetUserAvailability, GetTeamAvailability, SearchMeetingSlots, CreateMeeting, ListMeetings, GetMeetingDetail, CancelMeeting, RespondMeeting, UpdateMeetingSummary), dtos.py
  infrastructure/  models (user_availabilities, meetings [type, summary, minutes_url], meeting_participants [response]), repositories (SqlAlchemyAvailabilityRepository)
app/orchestration/
  availability_routes.py     POST/GET /api/v1/availability/mine, GET /availability/team, POST /availability/search-slots, POST/GET /availability/meetings, GET /availability/meetings/{id}, POST /availability/meetings/{id}/cancel, POST /availability/meetings/{id}/respond, POST /availability/meetings/{id}/summary, GET /availability/projects
  team_members_lookup.py     puerto TeamMembersLookup → resuelve usuarios visibles por rol (BR-4)
  meeting_adapters.py        puertos ProjectLookup, UserLookup, NotificationSender (BR-4)
migrations/versions/
  006_availability_and_meetings.py
  007_meeting_fields_and_responses.py
tests/
  unit/test_availability_domain.py
  application/test_availability_use_cases.py
  api/test_availability_api.py
  api/test_meetings_ep05_api.py
```

## EP-06 — Backlog TAR (HU_DN_04_47 … HU_DN_04_55)

```
app/modules/backlog/
  domain/          entities (Epic, UserStory, StoryTask), messages (literales HU), rules, ports (BacklogRepository)
  application/     access.py (ProjectContext ports), use_cases (CRUD épica/HU/tarea, Fibonacci, horas, asignación)
  infrastructure/  models (epics, user_stories, story_tasks), repositories
app/orchestration/
  backlog_routes.py      GET /projects/{id}/backlog, POST epics, PATCH epics, user-stories, story-points, story-tasks
  backlog_adapters.py      ProjectLookup + ActiveMemberLookup (BR-4)
migrations/versions/009_ep06_backlog_tar.py
migrations/versions/010_ep06_time_status_invites.py
tests/api/test_backlog_api.py
tests/unit/test_backlog_rules.py
```

HU_DN_04_56–61: `task_time_logs`, `task_status_history`, `logged_hours`, `POST /projects/{id}/tasks/{taskId}/time-logs`, `PATCH .../status`, `GET /projects/{id}/backlog/tree`, `GET /users/me/tasks`.

Invitación de desarrollador: `users.invitation_status`, código hasheado, `POST /auth/invitations/decision`, `POST /auth/invitations/activate`, renovación y borrado administrativo. El API no devuelve contraseñas.

## EP-07 — Sprints SPR (HU_DN_05_63 … HU_DN_05_67)

```
app/modules/sprints/
  domain/          Sprint, SprintStatus, messages, rules, SprintRepository port
  application/     access (admin/manager), metrics (puntos y progreso), use_cases
  infrastructure/  SprintModel, SqlAlchemySprintRepository
app/orchestration/sprint_routes.py
  POST   /projects/{id}/sprints
  GET    /projects/{id}/sprints
  GET    /projects/{id}/sprints/current
  POST   /projects/{id}/sprints/{sprintId}/start
  PATCH  /projects/{id}/user-stories/{storyId}/sprint
migrations/versions/012_ep07_sprints.py   (índice único ACTIVE por proyecto)
tests/api/test_sprints_api.py
tests/unit/test_sprint_rules.py
```

## EP-07 — Sprints SPR (HU_DN_05_68 … HU_DN_05_71)

```
app/modules/sprints/application/burndown.py     líneas ideal/real por día
app/modules/backlog/infrastructure/repositories.py
  latest_done_date_by_task(project_id)            histórico DONE por tarea
app/orchestration/sprint_routes.py
  GET    /projects/{id}/sprints/history
  GET    /projects/{id}/sprints/{sprintId}/burndown
  POST   /projects/{id}/sprints/{sprintId}/close
migrations/versions/013_ep07_sprint_closed_at.py
app/modules/sprints/infrastructure/models.py    índice parcial unique_active_sprint_per_project (ORM)
tests/unit/test_burndown.py
tests/api/test_sprints_api.py                   HU 68–71
```

Cierre (`CLOSED` + `closed_at`): historias incompletas → backlog (`sprint_id` NULL) o sprint planificado; sprint cerrado inmutable para asignaciones.

## EP-08 — Tablero Kanban (HU_DN_05_72 … HU_DN_05_76)

```
app/modules/kanban/
  domain/          entities (KanbanBoard, KanbanColumn, KanbanCard, KanbanWipLimit), messages, ports
  application/     dtos (KanbanBoardResponse, UpdateWipLimitCommand, UpdateTaskBlockCommand), use_cases
  infrastructure/  models (KanbanColumnSettingsModel), repositories (SqlAlchemyKanbanRepository)
app/orchestration/kanban_routes.py
  GET    /projects/{id}/kanban                          (HU_DN_05_72, HU_DN_05_75, HU_DN_05_76)
  PUT    /projects/{id}/kanban/columns/{colId}/wip      (HU_DN_05_74)
  PATCH  /projects/{id}/tasks/{taskId}/block            (HU_DN_05_76)
migrations/versions/014_ep08_kanban_wip_and_blocks.py
tests/unit/test_kanban_rules.py
tests/api/test_kanban_api.py
```

## EP-09 — Documentación y base de conocimiento (HU_DN_06_77 … HU_DN_06_89)

```
app/modules/documentation/
  domain/          entities (DocumentationEntry [con is_pinned, can_pin, is_visible_to_devs, rejection_reason], DocumentationCategory, DocumentationApprovalStatus, permission methods), messages, ports
  application/     dtos (CreateDocumentationCommand, UpdateDocumentationCommand, UpdateVisibilityCommand, TogglePinCommand, RejectDocumentationCommand, ResubmitDocumentationCommand, DocumentationEntryDTO), use_cases (ToggleDocumentationPinUseCase, ToggleDocumentationVisibilityUseCase, etc.)
  infrastructure/  models (DocumentationEntryModel with is_pinned, is_visible_to_devs, rejection_reason), repositories (SqlAlchemyDocumentationRepository con ordenamiento is_pinned.desc(), created_at.desc())
app/orchestration/documentation_routes.py
  POST   /projects/{id}/documentation                      (HU_DN_06_77)
  PUT    /projects/{id}/documentation/{id}                 (HU_DN_06_78)
  DELETE /projects/{id}/documentation/{id}                 (HU_DN_06_79)
  GET    /projects/{id}/documentation                      (HU_DN_06_80)
  GET    /projects/{id}/documentation/pending-approvals    (HU_DN_06_83)
  GET    /projects/{id}/documentation/{id}                 (HU_DN_06_81)
  PATCH  /projects/{id}/documentation/{id}/visibility      (HU_DN_06_82)
  POST   /projects/{id}/documentation/{id}/approve         (HU_DN_06_84)
  POST   /projects/{id}/documentation/{id}/reject          (HU_DN_06_85)
  POST   /projects/{id}/documentation/{id}/resubmit        (HU_DN_06_86)
  PATCH  /projects/{id}/documentation/{id}/pin             (HU_DN_06_87, HU_DN_06_89)
  POST   /projects/{id}/documentation/{id}/pin             (HU_DN_06_87, HU_DN_06_89)
migrations/versions/
  015_ep09_documentation_entries.py
  016_ep09_doc_approvals.py
tests/unit/test_documentation_rules.py                     (reglas de permisos, can_pin, visibilidad y aprobaciones)
tests/api/test_documentation_api.py                        (12 tests integrales para endpoints de documentación)
```

## EP-10 — Asistente de IA por voz (HU_DN_06_90 … HU_DN_06_96)

```
app/modules/ai/
  domain/          messages (literales), ports (TranscriptionPort, GenerationPort, QuotaPort, ProjectContextPort)
  application/     prompt_builder (contexto RBAC + sanitización), use_cases (ProcessVoiceUseCase, GenerateTextUseCase)
  infrastructure/  whisper_client, gemini_client, quota_repository, models (system_configs, ai_daily_usage)
app/orchestration/ai_context.py                            (contexto de proyecto, sprint activo, docs aprobadas)
app/orchestration/ai_routes.py
  POST /ai/voice-process                                     (multipart audio + project_id opcional)
  POST /ai/text-generate                                     (reintento Gemini / consulta por texto)
migrations/versions/017_ep10_ai_quotas.py
tests/unit/test_ai_prompt.py
tests/unit/test_ai_use_cases.py
tests/api/test_ai_api.py
```



## EP-11 — Issues y evidencias (HU_DN_07_97 … HU_DN_07_101)

```
app/modules/fixes/
  domain/          entities (Issue, Evidence, IssueSeverity, IssueType, IssueStatus, EvidenceType), messages (literales), ports (IssueRepository, EvidenceRepository, EvidenceFileStorage, SignedUrlGenerator, ProjectLookupPort, UserDisplayLookupPort, IssueNotificationPort)
  application/     dtos (CreateIssueCommand, IssueDTO, IssueDetailDTO, EvidenceDTO, AIAnalysisSummaryDTO, IssueListResponse, IssueOperationResponse, EvidenceOperationResponse), file_validation (inspección binaria, stripping EXIF, polyglots, duración video), use_cases (CreateIssueUseCase, ListIssuesUseCase, GetIssueDetailUseCase, AttachEvidenceUseCase, DownloadEvidenceUseCase)
  infrastructure/  models (FixModel, EvidenceModel), repositories (SqlAlchemyFixRepository, SqlAlchemyEvidenceRepository, LocalEvidenceFileStorage, HmacSignedUrlGenerator)
app/orchestration/issue_routes.py
  POST /projects/{project_id}/issues                               (HU_DN_07_97: Creación con Idempotency-Key y notificación)
  GET  /projects/{project_id}/issues                               (HU_DN_07_99, HU_DN_07_101: Listado, orden por defecto, paginación cursor y filtros)
  GET  /projects/{project_id}/issues/{issue_id}                    (HU_DN_07_100: Detalle de issue, resumen IA y evidencias firmadas)
  POST /projects/{project_id}/issues/{issue_id}/evidences          (HU_DN_07_98: Subida de archivo, validaciones de peso/formato y hash SHA-256)
  GET  /projects/{project_id}/issues/{issue_id}/evidences/{id}/content (HU_DN_07_100: Descarga con firma HMAC SHA-256 y vencimiento de 5 min)
migrations/versions/
  020_ep11_issues_and_evidences.py
  021_ep11_issue_task_outbox.py                                    (Columnas task_id, resolved_by, version en fixes; status_before_correction, version en story_tasks; tabla outbox_events)
app/shared/infrastructure/outbox.py                                (OutboxEventModel y SqlAlchemyOutboxStore para eventos transaccionales de issues y tareas)
tests/unit/test_fixes_domain.py                                    (13 pruebas unitarias: validaciones de dominio, stripping EXIF, polyglots, video duration, HMAC, nota de resolución y restauración)
tests/api/test_issues_api.py                                       (5 tests integrales para HU_DN_07_97 a HU_DN_07_101)
tests/api/test_issues_lifecycle_api.py                             (4 tests integrales para HU_DN_07_102 a HU_DN_07_105: roles, 409, rollback atómico y vínculo con tareas)
scripts/qa_console_ep11_runner.py                                  (Script de QA automatizado para validaciones locales exhaustivas HU_DN_07_97 a HU_DN_07_101)
scripts/qa_console_ep11_part2_runner.py                            (Script de QA HTTP en vivo contra uvicorn para HU_DN_07_102 a HU_DN_07_105)
```

## EP-12 — Análisis de IA por imagen y video (HU_DN_07_106 … HU_DN_07_113)

```
app/modules/fixes/
  domain/          entities (AiAnalysis, AiAnalysisStatus, AiValidationStatus), messages (AI_CONFIRMATION_REQUIRED, AI_ANALYSIS_DELETED, AI_UNVERIFIED_LABEL, AI_VALIDATE_SUCCESS, AI_REJECT_SUCCESS, AI_HUMAN_VALIDATION_NOTICE, etc.), ports (AiAnalysisRepository, AiQuotaLookup, VisionAnalysisProvider, AuditLogRecorder)
  application/     ai_use_cases (RequestAiAnalysisUseCase, GetAiAnalysisStatusUseCase, ListAiAnalysesUseCase, DeleteAiAnalysisUseCase, ValidateAiAnalysisUseCase, RejectAiAnalysisUseCase), vision_pipeline (DefaultVisionAnalysisProvider, DefaultPromptRenderer, GeminiVisionClient, estructuración 3 bloques <= 150 palabras, redacción de datos sensibles)
  infrastructure/  models (AiAnalysisModel con índices compuestos y claves foráneas), repositories (SqlAlchemyAiAnalysisRepository con exclusión de eliminados lógicos)
app/modules/ai/
  infrastructure/  gemini_transcribe_client (GeminiTranscriptionClient con smart mode, custom_vocabulary), hybrid_transcription_service (HybridTranscriptionService con Whisper, Gemini REST fallback y cooldown)
app/orchestration/issue_routes.py
  POST   /projects/{project_id}/issues/{issue_id}/ai-analyses                 (HU_DN_07_106: Solicitar análisis visual, checkbox de privacidad, hash reuse)
  GET    /projects/{project_id}/issues/{issue_id}/ai-analyses/{id}            (HU_DN_07_107, HU_DN_07_110, HU_DN_07_113: Detalle estructurado 3 bloques, distintivo rojo y errores)
  GET    /projects/{project_id}/issues/{issue_id}/ai-analyses                 (HU_DN_07_108: Historial de análisis guardados, autor, fecha y resumen)
  DELETE /projects/{project_id}/issues/{issue_id}/ai-analyses/{id}            (HU_DN_07_109: Eliminación lógica, RBAC y auditoría en audit_logs)
  POST   /projects/{project_id}/issues/{issue_id}/ai-analyses/{id}/validate   (HU_DN_07_111: Validar propuesta de IA por Admin/Gerente)
  POST   /projects/{project_id}/issues/{issue_id}/ai-analyses/{id}/reject     (HU_DN_07_112: Rechazar propuesta de IA por Admin/Gerente)
app/orchestration/ai_routes.py
  POST   /ai/voice-transcribe                                                 (Transcripción híbrida resiliente Whisper/Gemini con filtro de silencio)
migrations/versions/
  022_ep12_ai_analyses.py                                                     (Tabla ai_analyses con índices ix_ai_analyses_issue_created, ix_ai_analyses_evidence, ix_ai_analyses_reuse_key)
  023_ep12_ai_usage_len.py                                                    (Ampliación de longitud de columna service en ai_daily_usage)
tests/unit/test_ai_analysis_domain.py                                         (14 tests: dominio, entidades, conteo <= 150 palabras, sanitización, transiciones de validación/rechazo y contrato DA-08)
tests/unit/test_hybrid_transcription.py                                      (8 tests: fallback whisper->gemini, smart mode, cooldown, silencio)
tests/api/test_ai_analysis_api.py                                             (8 tests integrales de API: checkbox, encolado, reuso, listado, eliminación, validación y rechazo)
scripts/qa_console_ep12_runner.py                                             (QA interactivo live HTTP verificando los 8 HUs de EP-12, contrato DA-08 y la transcripción resiliente)
```

## EP-13 — Métricas de IA, registro e interacciones (HU_DN_08_118+ v1)

```
app/modules/ai_metrics/
  domain/          messages (textos IAM), deferrals v1 en comentarios de modelos
  application/     interaction_registry (fail-closed PENDING→SUCCESS/ERROR), ai_metrics_service (resumen, por usuario, listado, detalle, valoración), period (UTC)
  infrastructure/  models (ai_interactions, ai_interaction_steps, ai_ratings, ai_registry_access_log)
app/orchestration/ai_metrics_routes.py
  GET  /ai/metrics/summary, /ai/metrics/by-user, /ai/metrics/interactions
  GET  /ai/interactions/{id}
  PUT  /ai/interactions/{id}/rating
app/modules/ai/application/
  assistant/intent_parser.py + intent_models.py (METRICS_* sin Gemini para cifras)
  assistant/orchestrator.py (ruta determinística → AiMetricsService)
  use_cases.py (registro ASSISTANT_TEXT / ASSISTANT_VOICE)
app/modules/fixes/application/ai_use_cases.py (ISSUE_ANALYSIS + interaction_id en ai_analyses)
migrations/versions/024_ep13_ai_interactions.py
tests/unit/test_ai_metrics_service.py, tests/unit/test_assistant_metrics_intent_parser.py, tests/api/test_ai_metrics_api.py
```

**Fuera de alcance v1 (documentado):** `ai_metrics_daily`, jobs Celery/cron, exportación del registro, trigger PG de inmutabilidad (upsert en repositorio).

## EP-15 — Paleta de comandos (CMD)

```
app/orchestration/command_catalog.py   # catálogo cmd-v1.0.0 estático
app/orchestration/command_routes.py  # GET /api/v1/commands (filtrado por rol y membresía)
tests/api/test_commands_api.py, tests/unit/test_command_catalog*.py
```

## EP-16 — DevOps pipeline simulado (DVO)

```
app/modules/devops/
  domain/entities.py, messages.py, ports.py
  application/pipeline_simulator.py, use_cases.py, dtos.py
  infrastructure/models.py, repositories.py
app/orchestration/devops_routes.py   # latest + disparo manual
migrations/versions/027_ep15_16_cmd_devops.py
tests/api/test_devops_api.py, tests/unit/test_devops_*.py, tests/application/test_devops_use_cases.py
```

## EP-14 — Notificaciones

```
app/modules/notifications/
  application/catalog.py, notification_service.py
  infrastructure/models.py
app/orchestration/notification_routes.py
app/orchestration/notification_adapters.py (destinatarios + puente transaccional)
migrations/versions/026_ep14_notifications.py
tests/unit/test_notification_service.py, tests/api/test_notifications_api.py
```

## EP-17 — Diseño a historias de usuario (DIS)

```
app/modules/design_intake/
  api/schemas.py                       # DTOs Pydantic de entrada/salida (sin ORM - BR-1)
  domain/design_analysis.py            # Entidades de carga/análisis, estados y compute_reuse_key (DIS-10)
  domain/story_draft.py                # Entidades de borrador, historial, importación y reglas RBAC
  domain/schemas.py                    # Esquemas dis-analysis-v1, dis-draft-v1 y renderizador Markdown determinista (DIS-04)
  domain/rules.py                      # Validación binaria/Pillow/EXIF/polyglot/40MP, DIS-11 inyección visual, Fibonacci III.4
  domain/messages.py                   # Literales exactos en español (HU_DN_10_134..139)
  ports/design_vision_provider.py, draft_text_provider.py, design_storage.py, draft_repository.py, backlog_gateway.py
  application/upload_design.py         # UploadDesignUseCase, ListDesignUploadsUseCase, GetDesignImageContentUseCase, PurgeExpiredUploadsUseCase
  application/analyze_design.py        # AnalyzeDesignUseCase, GetDesignAnalysisUseCase, ValidateDesignAnalysisUseCase
  application/generate_drafts.py       # GenerateStoryDraftsUseCase, ListStoryDraftsUseCase
  application/review_draft.py          # EditDraftUseCase, ConfirmDraftUseCase, DiscardDraftUseCase, CloneDraftVersionUseCase, GetDraftHistoryUseCase
  application/suggest_placement.py     # SuggestPlacementUseCase (épica, sprint, duplicados)
  application/import_drafts.py         # ImportDraftsUseCase, ExportDraftMarkdownUseCase
  infrastructure/models.py             # design_uploads, design_images, design_analyses, story_drafts, story_draft_history, draft_imports
  infrastructure/repositories.py       # SqlAlchemyDesignIntakeRepository
  adapters/local_design_storage.py     # LocalDesignStorage + HmacDesignSignedUrlGenerator
  adapters/gemini_design_vision.py     # GeminiDesignVisionProvider (Interactions API + cooldown)
  adapters/gemini_draft_text.py        # GeminiDraftTextProvider (Interactions API)
app/orchestration/design_intake_adapters.py  # Puentes BR-4: Projects, Quotas, InteractionRegistry, BacklogGateway (pg_trgm)
app/orchestration/design_intake_routes.py    # 17 endpoints REST bajo /api/v1/projects/{project_id}/design-intake
migrations/versions/029_ep17_design_intake.py
scripts/qa_console_ep17_runner.py
tests/design_intake/test_domain_and_properties.py, test_api_e2e_and_security.py
```

## EP-18 — Asesor de marketing para campañas (MKT)

```
app/modules/marketing_advisor/
  api/schemas.py                       # DTOs Pydantic puros (sin ORM - BR-1)
  domain/entities.py                   # Entidades de consulta, adjunto, snapshot, análisis, sugerencia y reconocimiento
  domain/messages.py                   # Mensajes literales exactos (HU_DN_11_140..147)
  domain/rules.py                      # Validación imagen/video/EXIF/polyglot/60s, redacción PII (MKT-11), anti-SSRF (MKT-01), MKT-10, validador bilingüe mkt-compliance-v1
  domain/schemas.py                    # Esquemas mkt-asset-v1, mkt-suggestion-v1 y renderizador Markdown bilingüe determinista
  ports/storage.py, providers.py       # Puertos de almacenamiento, firma HMAC, visión, sugerencia, referencias, backlog, cuotas, métricas y auditoría
  application/create_query.py          # CreateMarketingQueryUseCase, GetMarketingQueryUseCase, ListMarketingHistoryUseCase, DeleteMarketingQueryUseCase, GetMarketingAssetContentUseCase, PurgeExpiredMarketingDataUseCase
  application/confirm_context.py       # ListCompletedFeaturesUseCase, PreviewContextSnapshotUseCase, ConfirmContextSnapshotUseCase
  application/analyze_assets.py        # AnalyzeMarketingAssetsUseCase (reuso por SHA-256 MKT-13)
  application/generate_suggestion.py   # GenerateMarketingSuggestionUseCase (bilingüe + referencias + cumplimiento + EP-13 fail-closed)
  application/compliance_export.py     # AcknowledgeComplianceUseCase, ExportMarketingMarkdownUseCase
  infrastructure/models.py             # marketing_queries, marketing_assets, marketing_context_snapshots, marketing_asset_analyses, marketing_suggestions, marketing_compliance_acknowledgements
  infrastructure/repositories.py       # SqlAlchemyMarketingRepository
  adapters/local_storage.py            # LocalMarketingStorage + HmacMarketingSignedUrlGenerator
  adapters/gemini_marketing.py         # GeminiMarketingAssetAnalyzer + GeminiMarketingSuggestionProvider (Interactions API)
  adapters/reference_search.py         # SafeMarketReferenceSearchAdapter (anti-SSRF, HTTPS público, sin descarga de medios)
app/orchestration/marketing_adapters.py # Puentes BR-4: acceso a proyecto, historias terminadas, cuotas, InteractionRegistry (MARKETING_QUERY) y AuditLogModel
app/orchestration/marketing_routes.py   # 12 endpoints REST bajo /api/v1/projects/{project_id}/marketing
app/orchestration/command_catalog.py    # CMD-PRJ-MARKETING (/proyectos/{projectId}/marketing)
app/modules/notifications/              # Evento FEATURE_COMPLETED + ruta /proyectos/{p}/marketing?story={id}
app/modules/backlog/application/task_flow.py # Disparo transaccional FEATURE_COMPLETED al completar última tarea (HU_DN_11_147)
migrations/versions/030_ep18_marketing_advisor.py # 6 tablas, trigger PG inmutabilidad de snapshots y claves system_configs
tests/marketing_advisor/test_domain_compliance_and_properties.py, test_api_e2e_security_and_notifications.py
```
