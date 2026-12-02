# Historias de usuario implementadas — EP-01 Autenticación y sesiones

> Texto original de las 5 HU de la épica (idéntico en `dashnode-backend` y
> `dashnode-frontend`). Estado del lote: COMPLETED (2026-10-11).
> Cada repositorio documenta en `code-structure.md` e `implementation-report.md`
> solo su capa; `integration-report.md` es el mismo en ambos.

## Matriz de trazabilidad HU → código → pruebas → evidencia

| HU | Capacidad | Código principal | Pruebas | Evidencia |
|---|---|---|---|---|
| HU_DN_01_01 | Página de presentación | Solo frontend (el backend no participa; la ruta pública no consulta datos protegidos) | Ver repositorio frontend | `docs/integration-report.md` |
| HU_DN_01_02 | Registro de Gerente | `app/modules/auth/application/use_cases.py` (`RegisterManagerUseCase`), `app/modules/auth/domain/{rules,errors,messages}.py`, `app/modules/auth/api/routes.py` (`POST /api/v1/auth/register`), `app/shared/infrastructure/hasher.py` | `tests/application/test_register_manager_use_case.py`, `tests/api/test_register_api.py`, `tests/unit/test_auth_rules.py` (hypothesis), `tests/integration/test_postgres_schema_and_registration.py` | `docs/implementation-report.md` |
| HU_DN_01_03 | Inicio de sesión | `app/modules/auth/application/session_use_cases.py` (`LoginUseCase`), `app/modules/auth/infrastructure/{models,repositories,session_tokens}.py`, `migrations/versions/002_*.py`, `POST /api/v1/auth/login` | `tests/application/test_login_use_case.py`, `tests/api/test_login_api.py`, `tests/integration/test_postgres_login_sessions.py` | `docs/implementation-report.md` |
| HU_DN_01_04 | Cerrar sesión | `LogoutUseCase`, `POST /api/v1/auth/logout` | `tests/application/test_logout_use_case.py`, `tests/api/test_logout_api.py`, integración PostgreSQL | `docs/implementation-report.md` |
| HU_DN_01_05 | Conservar sesión al recargar | `AuthenticateSessionUseCase`, `app/orchestration/security.py`, `GET /api/v1/auth/session` | `tests/api/test_session_api.py`, `test_login_api.py::test_session_expires_exactly_8_hours_after_login` | `docs/implementation-report.md` |
| Transversal | Contrato de error, CSRF por Origin, cabeceras, salud, configuración segura, scripts | `app/orchestration/{error_handling,middleware}.py`, `app/config.py`, `scripts/` | `tests/api/test_platform_api.py`, `tests/unit/test_shared_infrastructure_foundation.py`, `tests/unit/test_scripts_and_seed.py` | `docs/implementation-report.md` |

### Cobertura de tareas técnicas de backend / seguridad / BD / QA

| Tarea | Resolución |
|---|---|
| TK_DN_01_02_1 (BD) | Tabla `users` (nombre, correo único, hash, rol, estado) — migración 001; tipo `UtcDateTime` |
| TK_DN_01_02_3 / 4 / 6 | `RegisterManagerUseCase`: validaciones en servidor, Argon2id con sal, rol forzado a Gerente, error técnico genérico |
| TK_DN_01_02_7 / 8 | Pruebas listadas arriba; endpoint documentado en `docs/api-auth.md` y OpenAPI (`/docs`) |
| TK_DN_01_03_1 (BD) | Migración 002: `sessions` (solo digest SHA-256 del token) y `login_attempts` |
| TK_DN_01_03_3 / 4 / 5 | `LoginUseCase`: sesión en servidor, 5 intentos/15 min por cuenta, mensajes genéricos y cuenta desactivada |
| TK_DN_01_03_8 | `test_login_use_case.py`, `test_login_api.py`, integración PostgreSQL (concurrencia) |
| TK_DN_01_04_2 / 5 | `LogoutUseCase` y pruebas de rechazo de la sesión previa |
| TK_DN_01_05_1 / 2 / 5 | Cookie HttpOnly (`Max-Age` = 8 h + retención), `GET /auth/session`, pruebas de expiración |

### Decisiones y supuestos (no definidos literalmente por las HU)

| Tema | Decisión |
|---|---|
| Sesión vs. JWT del arquetipo | Las HU exigen sesión revocable en servidor + cookie HttpOnly: se retiró el flujo JWT (y `pyjwt`). |
| Mensajes no redactados por las HU | `NOT_AUTHENTICATED`: «Debe iniciar sesión para continuar.»; nombre > 100: «El nombre completo no puede superar los 100 caracteres.»; campos vacíos en login reutilizan «Todos los campos obligatorios deben ser diligenciados.» |
| Cuenta desactivada | Solo se revela con contraseña correcta (evita enumeración de cuentas). |
| Intentos fallidos | Se registran antes de verificar (seguro bajo concurrencia); los intentos rechazados no prolongan el bloqueo; un login correcto reinicia el contador; también aplica a correos inexistentes. |
| Expiración | Absoluta a las 8 h desde el login (sin renovación). La cookie vive `SESSION_COOKIE_RETENTION_HOURS` más para poder responder «Su sesión ha expirado…». |
| Cierre de sesión | Idempotente: una sesión desconocida/expirada también termina en «Sesión cerrada correctamente.» y limpia la cookie. |
| Ramas Git | El repositorio documenta trunk-based, pero la instrucción explícita del propietario exige `develop` + rama de épica; se sigue la instrucción. |
| Fuera de alcance | Recuperación de contraseña (HU_DN_01_06), desactivación de usuarios (HU_DN_01_17), redirección HU_DN_01_08: solo se dejó configuración de correo preparada. |

---

## Texto original de las historias de usuario (literal)

# Mitad de la Épica 1: Autenticación y Sesiones (EP-01)

---

## HU_DN_01_01 — Visualizar la página de presentación del producto antes de iniciar sesión

* **Épica**: EP-01 Autenticación y sesiones (AUT)
* **MVP**: MVP 1
* **Sprint**: Sprint 1
* **Rol**: Yo como Visitante
* **Característica / Funcionalidad**: Visualizar la página de presentación del producto antes de iniciar sesión
* **Razón / Resultado**: para conocer DashNode y llegar al formulario de ingreso o de registro sin necesitar una cuenta
* **Estado de validación**: Lista
* **Observación**: RF-AUT-07 (Prioridad SRS: Media). Pendiente cerrado: P-18.
* **Estimación**: 2 Puntos de Historia (Fibonacci)
* **Justificación de estimación**: Página estática pública con dos accesos y un mensaje de fallo, sin lógica de negocio.
* **Prioridad MoSCoW**: Should have
* **Justificación de prioridad**: Prioridad SRS Media; aporta la entrada pública al flujo, pero el MVP funciona accediendo directamente al inicio de sesión.
* **Notas del analista**: Los destinos de los accesos dependen de HU_DN_01_03 y HU_DN_01_02 del mismo sprint.

### Criterios de Aceptación

1. **Dónde**: Pantalla inicial pública, accesible sin sesión; desde ella se llega al inicio de sesión y al registro de Gerente.
2. **Campos (controles de la página)**:
* 2.1 Botón 'Iniciar sesión': abre HU_DN_01_03.
* 2.2 Enlace 'Registrarme como Gerente': abre HU_DN_01_02.
* 2.3 Contenido descriptivo del producto: nombre DashNode, propuesta de valor en una frase y resumen de los módulos principales (proyectos, backlog y sprints, reuniones, documentación, issues y asistente de IA).


3. **Validación**: Sin sesión válida la página se muestra completa.
4. **Restricción**: La página no muestra ni solicita datos de proyectos, usuarios ni páginas protegidas.
5. **Éxito**: Al cargar, el visitante ve la presentación con los dos accesos.
6. **Fallo técnico**: Si la información no puede cargarse se muestra 'No fue posible cargar la información. Intente nuevamente.'

### Definition of Ready (DoR)

* HU con rol, funcionalidad y razón definidos.
* Criterios de aceptación completos y sin pendientes por aclarar.
* Mensajes de éxito y fallo definidos.
* Estimada por el equipo.
* Priorizada.
* Sin dependencias bloqueantes sin resolver.
* Mockup o diseño de Figma de la página de presentación disponible.
* Textos de propuesta de valor y resumen de módulos aprobados por el interesado (P-18).

### Definition of Done (DoD)

* Código en la rama de desarrollo con revisión por pares.
* Todos los criterios de aceptación verificados.
* Pruebas unitarias y de aceptación pasando.
* Validaciones repetidas en el servidor.
* Mensajes literales exactos a los del backlog.
* Accesibilidad básica (no depender solo del color, operable con teclado).
* Sin errores de lint.
* Documentación actualizada.
* Demo aprobada por el Product Owner.
* La ruta pública no realiza ninguna solicitud de datos protegidos.
* Los accesos abren HU_DN_01_03 y HU_DN_01_02.

### Tareas Técnicas

* **TK_DN_01_01_1**: Maquetar la página pública de presentación con nombre, propuesta de valor y resumen de módulos
* *Tipo*: Frontend
* *Cubre criterios*: 1, 2.3


* **TK_DN_01_01_2**: Implementar el botón 'Iniciar sesión' y el enlace 'Registrarme como Gerente' con su navegación
* *Tipo*: Frontend
* *Cubre criterios*: 2.1, 2.2, 5


* **TK_DN_01_01_3**: Configurar la ruta como pública sin solicitar ni renderizar datos protegidos
* *Tipo*: Seguridad
* *Cubre criterios*: 3, 4


* **TK_DN_01_01_4**: Mostrar 'No fue posible cargar la información. Intente nuevamente.' ante fallo de carga
* *Tipo*: Frontend
* *Cubre criterios*: 6


* **TK_DN_01_01_5**: Escribir pruebas de aceptación de carga sin sesión, accesos y ausencia de datos protegidos
* *Tipo*: QA
* *Cubre criterios*: 3, 4, 5, 6



---

## HU_DN_01_02 — Registrar mi cuenta en la plataforma con el rol Gerente

* **Épica**: EP-01 Autenticación y sesiones (AUT)
* **MVP**: MVP 1
* **Sprint**: Sprint 1
* **Rol**: Yo como Visitante
* **Característica / Funcionalidad**: Registrar mi cuenta en la plataforma con el rol Gerente
* **Razón / Resultado**: para obtener una cuenta de Gerente y comenzar a organizar proyectos y equipos sin depender de un Administrador
* **Estado de validación**: Lista
* **Observación**: RF-AUT-01, RN-AUT-01, RN-AUT-02 (Prioridad SRS: Alta). Regla de negocio del cliente: registro público exclusivo Visitante → Gerente. Conflicto interno del SRS resuelto con K-01. Pendientes cerrados: P-01, P-19.
* **Estimación**: 5 Puntos de Historia (Fibonacci)
* **Justificación de estimación**: Formulario con cuatro campos validados en cliente y servidor, hash de contraseña y regla de rol resistente a manipulación.
* **Prioridad MoSCoW**: Must have
* **Justificación de prioridad**: Prioridad SRS Alta y regla explícita del cliente; es la única vía para crear el primer Gerente que habilita el flujo extremo a extremo.

### Criterios de Aceptación

1. **Dónde**: Pantalla 'Registro de Gerente', accesible desde la página de presentación y desde el inicio de sesión mediante el enlace 'Registrarme como Gerente'.
2. **Campos (el formulario contiene)**:
* 2.1 Nombre completo: texto, obligatorio, longitud máxima 100 caracteres. Si está vacío se muestra 'El nombre completo es obligatorio.'
* 2.2 Correo electrónico: texto, obligatorio, formato xxx@xxx.xxx y único en el sistema. Si el formato no es válido: 'El correo electrónico ingresado no tiene un formato válido.'; si ya existe: 'Ya existe una cuenta registrada con este correo electrónico.'
* 2.3 Contraseña: obligatoria, oculta por defecto con botón de visualización, de 8 a 64 caracteres con al menos una letra y un número. Si no cumple: 'La contraseña no cumple los requisitos mínimos de seguridad.'
* 2.4 Confirmar contraseña: obligatoria, mismas restricciones del campo 2.3 y debe coincidir con él; si no: 'Las contraseñas no coinciden.'
* 2.5 El formulario no incluye selector de rol: el rol asignado es siempre Gerente.
* 2.6 Botón 'Registrarme': inhabilitado mientras exista un campo obligatorio vacío.
* 2.7 Botón 'Cancelar': regresa al inicio de sesión sin guardar.


3. **Validación**: Al presionar 'Registrarme' el servidor repite todas las validaciones; si falta algún campo obligatorio se muestra 'Todos los campos obligatorios deben ser diligenciados.'
4. **Restricción**: La contraseña se almacena solo como hash con sal (Argon2 o bcrypt) y nunca se devuelve en respuestas ni registros. Toda solicitud pública que intente crear un usuario con rol Desarrollador o Administrador (aunque se manipule la petición) se rechaza con 'El registro público solo está disponible para el rol Gerente.' y no crea cuenta.
5. **Éxito**: 'Su cuenta de Gerente ha sido registrada correctamente. Puede iniciar sesión.' y se redirige al inicio de sesión.
6. **Fallo técnico**: Ante un error no anticipado (caída del servicio o tiempo de espera agotado) se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

### Definition of Ready (DoR)

* HU con rol, funcionalidad y razón definidos.
* Criterios de aceptación completos y sin pendientes por aclarar.
* Mensajes de éxito y fallo definidos.
* Estimada por el equipo.
* Priorizada.
* Sin dependencias bloqueantes sin resolver.
* Mockup o diseño de Figma del formulario de registro disponible.
* Esquema de BD de usuarios y roles definido.
* Algoritmo de hash (Argon2 o bcrypt) acordado por el equipo.

### Definition of Done (DoD)

* Código en la rama de desarrollo con revisión por pares.
* Todos los criterios de aceptación verificados.
* Pruebas unitarias y de aceptación pasando.
* Validaciones repetidas en el servidor.
* Mensajes literales exactos a los del backlog.
* Accesibilidad básica (no depender solo del color, operable con teclado).
* Sin errores de lint.
* Documentación actualizada.
* Demo aprobada por el Product Owner.
* Contraseña almacenada solo como hash con sal y ausente de respuestas y registros.
* Una solicitud manipulada con rol Desarrollador o Administrador es rechazada y no crea cuenta.
* Correo único verificado en el servidor.

### Tareas Técnicas

* **TK_DN_01_02_1**: Definir el modelo de usuario con nombre, correo único, hash de contraseña, rol y estado
* *Tipo*: BD
* *Cubre criterios*: 2.2, 2.5, 4


* **TK_DN_01_02_2**: Construir el formulario 'Registro de Gerente' con validaciones de cliente y botones 'Registrarme' y 'Cancelar'
* *Tipo*: Frontend
* *Cubre criterios*: 1, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7


* **TK_DN_01_02_3**: Implementar el endpoint de registro que repite en el servidor todas las validaciones de campos y unicidad
* *Tipo*: Backend
* *Cubre criterios*: 2.1, 2.2, 2.3, 2.4, 3


* **TK_DN_01_02_4**: Aplicar hash con sal (Argon2 o bcrypt) y forzar el rol Gerente rechazando cualquier otro rol enviado
* *Tipo*: Seguridad
* *Cubre criterios*: 4


* **TK_DN_01_02_5**: Mostrar el mensaje de éxito y redirigir al inicio de sesión
* *Tipo*: Frontend
* *Cubre criterios*: 5


* **TK_DN_01_02_6**: Manejar el error no anticipado mostrando 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos
* *Tipo*: Backend
* *Cubre criterios*: 6


* **TK_DN_01_02_7**: Escribir pruebas unitarias y de aceptación, incluida la petición manipulada con rol Desarrollador o Administrador
* *Tipo*: QA
* *Cubre criterios*: 2, 3, 4, 5, 6


* **TK_DN_01_02_8**: Documentar el endpoint de registro y sus códigos de respuesta
* *Tipo*: Documentación
* *Cubre criterios*: 3, 4



---

## HU_DN_01_03 — Iniciar sesión con mi correo y contraseña

* **Épica**: EP-01 Autenticación y sesiones (AUT)
* **MVP**: MVP 1
* **Sprint**: Sprint 1
* **Rol**: Yo como Administrador, Gerente o Desarrollador
* **Característica / Funcionalidad**: Iniciar sesión con mi correo y contraseña
* **Razón / Resultado**: para acceder únicamente a las funciones y datos que corresponden a mi rol
* **Estado de validación**: Lista
* **Observación**: RF-AUT-02 (Prioridad SRS: Crítica); RN-USU-08. Consolidada para los tres roles (sin diferencia funcional). Límite de intentos adoptado como definitivo.
* **Estimación**: 5 Puntos de Historia (Fibonacci)
* **Justificación de estimación**: Autenticación con hash, sesión en servidor, limitación de intentos, cuenta desactivada y redirección por tres roles.
* **Prioridad MoSCoW**: Must have
* **Justificación de prioridad**: Prioridad SRS Crítica; toda la funcionalidad autenticada del MVP depende de ella.
* **Notas del analista**: Los usuarios desactivados provienen de HU_DN_01_17 del mismo sprint; para probar el criterio 6 se requiere un usuario desactivado de prueba.

### Criterios de Aceptación

1. **Dónde**: Pantalla 'Inicio de sesión', accesible desde la presentación y desde la redirección por falta de sesión.
2. **Campos (el formulario contiene)**:
* 2.1 Correo electrónico: texto, obligatorio, formato xxx@xxx.xxx. Si el formato no es válido: 'El correo electrónico ingresado no tiene un formato válido.'
* 2.2 Contraseña: obligatoria, oculta por defecto con botón de visualización.
* 2.3 Botón 'Iniciar sesión': inhabilitado mientras algún campo esté vacío.
* 2.4 Enlace '¿Olvidó su contraseña?': abre HU_DN_01_06.


3. **Validación**: Con credenciales válidas y cuenta activa se concede el acceso según el rol (Administrador, Gerente o Desarrollador).
4. **Restricción**: La contraseña se compara contra su hash y la sesión se crea y valida en el servidor. Se permiten máximo 5 intentos fallidos en 15 minutos por cuenta (RNF-SEG-06); el sexto se rechaza con 'Ha superado el número de intentos permitidos. Intente nuevamente más tarde.'
5. **Éxito**: El sistema dirige a la pantalla de inicio del rol del usuario.
6. **Fallo**: Correo inexistente o contraseña incorrecta muestran el mismo mensaje 'Credenciales no válidas. Verifique su correo y contraseña.'; con credenciales correctas y cuenta desactivada se rechaza con 'Su cuenta está desactivada. Contacte al Administrador.' y no se inicia sesión.
7. **Fallo técnico**: Ante un error no anticipado (caída del servicio o tiempo de espera agotado) se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

### Definition of Ready (DoR)

* HU con rol, funcionalidad y razón definidos.
* Criterios de aceptación completos y sin pendientes por aclarar.
* Mensajes de éxito y fallo definidos.
* Estimada por el equipo.
* Priorizada.
* Sin dependencias bloqueantes sin resolver.
* Mockup o diseño de Figma del inicio de sesión disponible.
* Esquema de BD de usuarios definido (TK_DN_01_02_1).
* Pantalla de inicio por rol definida.
* Mecanismo de sesión en servidor acordado (cookie HttpOnly, RNF-SEG-09).

### Definition of Done (DoD)

* Código en la rama de desarrollo con revisión por pares.
* Todos los criterios de aceptación verificados.
* Pruebas unitarias y de aceptación pasando.
* Validaciones repetidas en el servidor.
* Mensajes literales exactos a los del backlog.
* Accesibilidad básica (no depender solo del color, operable con teclado).
* Sin errores de lint.
* Documentación actualizada.
* Demo aprobada por el Product Owner.
* Contraseña comparada solo contra su hash.
* Sesión creada y validada en el servidor.
* Sexto intento fallido en 15 minutos rechazado (RNF-SEG-06).
* Mismo mensaje para correo inexistente y contraseña incorrecta.
* Cuenta desactivada no inicia sesión.

### Tareas Técnicas

* **TK_DN_01_03_1**: Crear el almacenamiento de sesiones y del contador de intentos fallidos por cuenta
* *Tipo*: BD
* *Cubre criterios*: 4


* **TK_DN_01_03_2**: Construir el formulario 'Inicio de sesión' con validación de formato, botón inhabilitado y enlace '¿Olvidó su contraseña?'
* *Tipo*: Frontend
* *Cubre criterios*: 1, 2.1, 2.2, 2.3, 2.4


* **TK_DN_01_03_3**: Implementar el endpoint que compara la contraseña contra su hash y crea la sesión en el servidor
* *Tipo*: Backend
* *Cubre criterios*: 3, 4


* **TK_DN_01_03_4**: Limitar a 5 intentos fallidos en 15 minutos por cuenta con el mensaje de bloqueo
* *Tipo*: Seguridad
* *Cubre criterios*: 4


* **TK_DN_01_03_5**: Devolver el mensaje genérico de credenciales no válidas y rechazar cuentas desactivadas con su mensaje
* *Tipo*: Backend
* *Cubre criterios*: 6


* **TK_DN_01_03_6**: Redirigir a la pantalla de inicio correspondiente al rol del usuario
* *Tipo*: Frontend
* *Cubre criterios*: 5


* **TK_DN_01_03_7**: Mostrar 'No fue posible completar la operación. Intente nuevamente.' ante error no anticipado
* *Tipo*: Frontend
* *Cubre criterios*: 7


* **TK_DN_01_03_8**: Escribir pruebas de credenciales válidas por rol, inválidas, cuenta desactivada y sexto intento
* *Tipo*: QA
* *Cubre criterios*: 3, 4, 5, 6, 7



---

## HU_DN_01_04 — Cerrar mi sesión

* **Épica**: EP-01 Autenticación y sesiones (AUT)
* **MVP**: MVP 1
* **Sprint**: Sprint 1
* **Rol**: Yo como Administrador, Gerente o Desarrollador
* **Característica / Funcionalidad**: Cerrar mi sesión
* **Razón / Resultado**: para evitar que otra persona use mi cuenta en el mismo equipo
* **Estado de validación**: Lista
* **Observación**: RF-AUT-03 (Prioridad SRS: Crítica); RN-AUT-03.
* **Estimación**: 2 Puntos de Historia (Fibonacci)
* **Justificación de estimación**: Acción única sin formulario: invalidar sesión en servidor y limpiar cliente.
* **Prioridad MoSCoW**: Must have
* **Justificación de prioridad**: Prioridad SRS Crítica; sin cierre de sesión el acceso no es seguro.

### Criterios de Aceptación

1. **Dónde**: Opción 'Cerrar sesión' del menú de usuario, visible en todas las vistas autenticadas.
2. **Campos**: No aplica captura de datos; la acción no requiere formulario.
3. **Validación**: Al activar la opción se invalida la sesión en el servidor y se limpia la sesión del cliente.
4. **Restricción**: Tras cerrar sesión, cualquier solicitud con la sesión previa se rechaza y ningún dato protegido permanece visible.
5. **Éxito**: El usuario regresa al inicio de sesión y se muestra 'Sesión cerrada correctamente.'
6. **Fallo técnico**: Ante un error no anticipado (caída del servicio o tiempo de espera agotado) se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

### Definition of Ready (DoR)

* HU con rol, funcionalidad y razón definidos.
* Criterios de aceptación completos y sin pendientes por aclarar.
* Mensajes de éxito y fallo definidos.
* Estimada por el equipo.
* Priorizada.
* Sin dependencias bloqueantes sin resolver.
* Mockup o diseño de Figma del menú de usuario disponible.
* HU_DN_01_03 terminada (existe sesión que cerrar).

### Definition of Done (DoD)

* Código en la rama de desarrollo con revisión por pares.
* Todos los criterios de aceptación verificados.
* Pruebas unitarias y de aceptación pasando.
* Validaciones repetidas en el servidor.
* Mensajes literales exactos a los del backlog.
* Accesibilidad básica (no depender solo del color, operable con teclado).
* Sin errores de lint.
* Documentación actualizada.
* Demo aprobada por el Product Owner.
* Tras cerrar sesión, una solicitud con la sesión previa es rechazada.
* Ningún dato protegido permanece visible tras el cierre.

### Tareas Técnicas

* **TK_DN_01_04_1**: Agregar la opción 'Cerrar sesión' al menú de usuario en todas las vistas autenticadas
* *Tipo*: Frontend
* *Cubre criterios*: 1, 2


* **TK_DN_01_04_2**: Implementar el endpoint que invalida la sesión en el servidor
* *Tipo*: Backend
* *Cubre criterios*: 3, 4


* **TK_DN_01_04_3**: Limpiar la sesión del cliente y redirigir al inicio de sesión mostrando 'Sesión cerrada correctamente.'
* *Tipo*: Frontend
* *Cubre criterios*: 3, 4, 5


* **TK_DN_01_04_4**: Mostrar 'No fue posible completar la operación. Intente nuevamente.' ante error no anticipado
* *Tipo*: Frontend
* *Cubre criterios*: 6


* **TK_DN_01_04_5**: Escribir pruebas que verifiquen el rechazo de solicitudes con la sesión previa
* *Tipo*: QA
* *Cubre criterios*: 4, 5



---

## HU_DN_01_05 — Conservar mi sesión activa al recargar el navegador

* **Épica**: EP-01 Autenticación y sesiones (AUT)
* **MVP**: MVP 1
* **Sprint**: Sprint 1
* **Rol**: Yo como Administrador, Gerente o Desarrollador
* **Característica / Funcionalidad**: Conservar mi sesión activa al recargar el navegador
* **Razón / Resultado**: para no repetir el ingreso de credenciales durante mi jornada de trabajo
* **Estado de validación**: Lista
* **Observación**: RF-AUT-06 (Prioridad SRS: Alta); RNF-SEG-09. Pendiente cerrado: P-20.
* **Estimación**: 3 Puntos de Historia (Fibonacci)
* **Justificación de estimación**: Configuración de cookie segura, expiración de 8 h y restauración de vista sin formulario.
* **Prioridad MoSCoW**: Must have
* **Justificación de prioridad**: Prioridad SRS Alta; condición técnica de la sesión de la que dependen todas las vistas autenticadas.

### Criterios de Aceptación

1. **Dónde**: Cualquier vista autenticada.
2. **Campos**: No aplica captura de datos; la acción no requiere formulario.
3. **Validación**: Al recargar con una sesión vigente el usuario permanece autenticado en la misma vista.
4. **Restricción**: La sesión termina solo al cerrar sesión o al expirar; el almacenamiento local del navegador no contiene contraseñas ni credenciales en claro y el token no es legible por scripts (cookie HttpOnly, RNF-SEG-09). Duración de la sesión: 8 horas desde el inicio de sesión; al expirar se redirige al inicio de sesión (HU_DN_01_08).
5. **Éxito**: Tras recargar, el usuario continúa autenticado sin volver a iniciar sesión.
6. **Fallo**: Si la sesión expiró se redirige al inicio de sesión con 'Su sesión ha expirado. Inicie sesión nuevamente.'; si la información no puede cargarse se muestra 'No fue posible cargar la información. Intente nuevamente.'

### Definition of Ready (DoR)

* HU con rol, funcionalidad y razón definidos.
* Criterios de aceptación completos y sin pendientes por aclarar.
* Mensajes de éxito y fallo definidos.
* Estimada por el equipo.
* Priorizada.
* Sin dependencias bloqueantes sin resolver.
* HU_DN_01_03 terminada (existe sesión en servidor).
* Coordinación con HU_DN_01_08 para la redirección al expirar.

### Definition of Done (DoD)

* Código en la rama de desarrollo con revisión por pares.
* Todos los criterios de aceptación verificados.
* Pruebas unitarias y de aceptación pasando.
* Validaciones repetidas en el servidor.
* Mensajes literales exactos a los del backlog.
* Accesibilidad básica (no depender solo del color, operable con teclado).
* Sin errores de lint.
* Documentación actualizada.
* Demo aprobada por el Product Owner.
* Token en cookie HttpOnly no legible por scripts (RNF-SEG-09).
* Almacenamiento local sin contraseñas ni credenciales en claro.
* Sesión expira a las 8 horas del inicio.

### Tareas Técnicas

* **TK_DN_01_05_1**: Configurar la cookie de sesión HttpOnly con expiración de 8 horas desde el inicio de sesión
* *Tipo*: Seguridad
* *Cubre criterios*: 4


* **TK_DN_01_05_2**: Implementar el endpoint que valida la sesión vigente al cargar cualquier vista
* *Tipo*: Backend
* *Cubre criterios*: 1, 3


* **TK_DN_01_05_3**: Restaurar el estado autenticado en la misma vista al recargar el navegador
* *Tipo*: Frontend
* *Cubre criterios*: 2, 3, 5


* **TK_DN_01_05_4**: Redirigir al inicio de sesión con el mensaje de sesión expirada y mostrar el mensaje de fallo de carga
* *Tipo*: Frontend
* *Cubre criterios*: 6


* **TK_DN_01_05_5**: Escribir pruebas de recarga con sesión vigente, sesión expirada y ausencia de credenciales en almacenamiento local
* *Tipo*: QA
* *Cubre criterios*: 3, 4, 5, 6

---

## Estado de implementación — HU_DN_01_06 … HU_DN_01_10 (Sprint 1)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_01_06 | Implementado | `POST /api/v1/auth/password-reset/request`, tests `test_password_reset_*` |
| HU_DN_01_07 | Implementado | `POST /api/v1/auth/password-reset/confirm`, migración `003_password_credential_tokens` |
| HU_DN_01_08 | Implementado (servidor) | Endpoints protegidos con `get_current_user` / 401; cliente: guard `returnTo` |
| HU_DN_01_09 | Implementado | `AccessDeniedError` → HTTP 403 mensaje literal en proyectos y admin |
| HU_DN_01_10 | Implementado | `POST /api/v1/auth/admin/users/{id}/password-reset`, `GET /api/v1/auth/admin/users` |

---

## Estado de implementación — EP-02 (HU_DN_01_11 … HU_DN_01_16, Sprint 1)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_01_11 | Implementado | `POST /api/v1/auth/admin/users`, activación por correo (`CredentialTokenPurpose.ACTIVATION`), tests `test_user_administration_*` |
| HU_DN_01_12 | Implementado | `POST /api/v1/auth/manager/users/invite`, rol Desarrollador forzado en servidor |
| HU_DN_01_13 | Implementado | Rechazo 403 `AccessDeniedError` al enviar rol `admin` en creación |
| HU_DN_01_14 | Implementado | `GET /api/v1/auth/admin/users?name=&role=`, proyección sin hash |
| HU_DN_01_16 | Implementado | `PATCH /api/v1/auth/admin/users/{id}` vía `user_administration_routes`, guardia Gerente con proyectos |

---

## Estado de implementación — EP-02 (HU_DN_01_17 … HU_DN_01_21, Sprint 1)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_01_17 | Implementado | `POST /api/v1/auth/admin/users/{id}/deactivate`, revocado de sesiones, tests `test_user_lifecycle_api.py` |
| HU_DN_01_18 | Implementado | `POST /api/v1/auth/admin/users/{id}/reactivate`, mensaje `USER_REACTIVATED` |
| HU_DN_01_19 | Implementado | `GET /api/v1/auth/admin/users/{id}/pending-assignments`, conteo tareas no completadas |
| HU_DN_01_20 | Implementado (frontend) | Matriz estática alineada con `can()` / reglas EP-02 |
| HU_DN_01_21 | Implementado | `GET/PATCH /api/v1/auth/profile`, avatar local 2 MB, migración `004_user_avatar` |

---

## Estado de implementación — EP-03 (HU_DN_02_22 … HU_DN_02_26, Sprint 2)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_02_22 | Implementado | `POST /api/v1/projects`, `GET /api/v1/auth/managers`, migración `005_project_ep03_fields`, tests `test_hu_22_*` en `test_projects_ep03_api.py` |
| HU_DN_02_23 | Implementado | `PATCH /api/v1/projects/{id}`, autorización admin o gerente responsable, tests `test_hu_23_*` |
| HU_DN_02_24 | Implementado | `PATCH /api/v1/projects/{id}/status`, estados SRS, tests `test_hu_24_*` |
| HU_DN_02_25 | Implementado | `POST /api/v1/projects/{id}/manager`, validación rol Gerente activo, tests `test_hu_25_*` |
| HU_DN_02_26 | Implementado | `DELETE /api/v1/projects/{id}` (soft delete en cascada + `audit_logs`), solo admin, tests `test_hu_26_*` |
| HU_DN_02_27 | Implementado | `POST /api/v1/projects/{id}/members`, `GET /auth/active-users`, tests `test_hu_27_*` |
| HU_DN_02_28 | Implementado | `DELETE /api/v1/projects/{id}/members/{user_id}`, tests `test_hu_28_*` |
| HU_DN_02_29 | Implementado | `GET /api/v1/projects` con alcance por rol + `manager_name`, mensaje vacío en frontend |
| HU_DN_02_30 | Implementado | Espacio de trabajo con pestañas (`ProjectWorkspaceLayout`), módulos futuros vía toast |
| HU_DN_02_31 | Implementado | `GET /api/v1/projects/{id}/health`, tarjetas Progreso/Velocidad/Issues en Resumen |

Mensajes literales en `app/modules/projects/domain/messages.py`. Rutas HTTP en `app/orchestration/project_routes.py` (BR-4).

---

## Estado de implementación — EP-04 Disponibilidad del equipo (HU_DN_02_32 … HU_DN_02_34)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_02_32 | Implementado | `GET/POST /api/v1/availability/mine`, cuadrícula 7 días x 24h, bloques de 1h, fusión de intervalos contiguos sin solapes, almacenamiento en UTC, respuesta `AVAILABILITY_SAVED` y rechazo `NO_CHANGES_TO_SAVE`. Tests: `test_save_user_availability_success_and_no_changes`, `test_availability_mine_save_and_retrieve_and_no_changes`. |
| HU_DN_02_33 | Implementado | Reutilización/herencia automática de disponibilidad previa en semanas posteriores sin registro propio (`is_inherited: true`). Tests: `test_get_user_availability_inheritance`. |
| HU_DN_02_34 | Implementado | `GET /api/v1/availability/team?week=`, solo Admin y Manager (Desarrollador 403 `AccessDeniedError`), visibilidad por rol (Admin: todos; Gerente: miembros de sus proyectos) vía `TeamMembersLookup` (BR-4). Tests: `test_get_team_availability_permissions`, `test_availability_team_permissions`. |

---

## Estado de implementación — EP-05 Agendamiento y reuniones (HU_DN_03_35 … HU_DN_03_36)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_03_35 | Implementado | Validación estricta de criterios de búsqueda: intervalo 24h inicio < fin, días >= 1, participantes >= 1, duración en horas completas >= 1h que quepa en el intervalo. Mensajes de validación de dominio literales. Tests: `test_search_meeting_slots_validation` en dominio y API. |
| HU_DN_03_36 | Implementado | `POST /api/v1/availability/search-slots`, intersección de disponibilidad común para participantes en los días e intervalo solicitados, exclusión de franjas con reuniones ya programadas, respuesta rápida, error `NO_AVAILABLE_SLOTS`. Creación de reunión vía `POST /api/v1/availability/meetings`. Tests: `test_search_meeting_slots_and_create_meeting`, `test_search_meeting_slots_no_slots_found`. |

Mensajes literales en `app/modules/availability/domain/messages.py`. Migración `006_availability_and_meetings.py`. Rutas HTTP en `app/orchestration/availability_routes.py` (BR-4).

---

## HU_DN_03_37 — Seleccionar horario disponible para abrir la ventana de confirmación
**Como** Gerente  
**Quiero** Seleccionar un horario disponible para abrir la ventana de confirmación  
**Para** fijar la reunión directamente, sin pedir a los participantes que elijan

### Criterios de aceptación
1. Dónde: lista de horarios resultante de HU_DN_03_36.
2. Campos: control:
   2.1 Cada horario disponible es un elemento seleccionable.
3. Validación: solo se pueden seleccionar horarios de la lista de resultados.
4. Restricción: los participantes no tienen ninguna acción para elegir horario (RN-AGE-01).
5. Éxito: al seleccionar un horario se abre la ventana de confirmación con fecha, hora, duración y participantes en solo lectura.
6. Fallo técnico: ante un error no anticipado (caída del servicio o tiempo de espera agotado) se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-13  
**Estado:** COMPLETED

---

## HU_DN_03_38 — Programar una reunión desde la ventana de confirmación
**Como** Gerente  
**Quiero** Programar una reunión desde la ventana de confirmación  
**Para** dejar registrada la reunión y avisar a los participantes

### Criterios de aceptación
1. Dónde: ventana de confirmación abierta desde HU_DN_03_37.
2. Campos: la ventana contiene:
   2.1 Título: texto, obligatorio, longitud máxima 100 caracteres. Si está vacío: 'El título de la reunión es obligatorio.'
   2.2 Tipo: lista desplegable obligatoria con Daily, Planning, Review, Retro y General. Si falta: 'Seleccione el tipo de reunión.'
   2.3 Ubicación o enlace: texto opcional, prellenado y editable con el enlace predeterminado del proyecto cuando existe. Si tiene formato de URL inválido: 'El enlace de la reunión no tiene un formato de URL válido.'
   2.4 Proyecto asociado: lista desplegable obligatoria con los proyectos que el usuario gestiona (Administrador: todos), que prellena el enlace predeterminado del proyecto; todos los participantes deben ser miembros del proyecto. Si falta: 'Debe seleccionar un proyecto.'; si algún participante no es miembro: 'Todos los participantes deben ser miembros del proyecto seleccionado.'
   2.5 Fecha, hora, duración y participantes: solo lectura.
   2.6 Botón 'Confirmar reunión' y botón 'Cancelar'.
3. Validación: título, tipo y proyecto son obligatorios; se puede confirmar sin enlace.
4. Restricción: el enlace es opcional y el predeterminado del proyecto es solo una sugerencia (RN-AGE-03); no se modifica ningún calendario externo (RN-AGE-04). Una reunión concurrente de un mismo participante se rechaza con 'Uno o más participantes ya tienen una reunión en ese horario.'
5. Éxito: 'Reunión programada correctamente.'; se redirige al apartado de reuniones donde aparece, y cada participante recibe una notificación.
6. Fallo técnico: ante un error no anticipado (caída del servicio o tiempo de espera agotado) se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-13  
**Estado:** COMPLETED

---

## HU_DN_03_39 — Consultar la lista de reuniones próximas y pasadas
**Como** Gerente o Desarrollador participante  
**Quiero** Consultar la lista de reuniones próximas y pasadas  
**Para** conocer mis compromisos y revisar las reuniones ya realizadas

### Criterios de aceptación
1. Dónde: apartado 'Reuniones', vista 'Lista'.
2. Campos: la lista muestra:
   2.1 Filtro con las opciones 'Próximas' y 'Pasadas'.
   2.2 Por reunión: título, tipo, fecha y hora, duración y estado.
   2.3 Orden: las próximas por fecha ascendente; las pasadas, separadas.
3. Validación: el alcance depende del rol: el Administrador ve todas; el Gerente, las propias y las de sus proyectos; el Desarrollador, solo aquellas en las que participa.
4. Restricción: «próxima» significa fecha y hora futuras (S-06); una reunión cancelada deja de contarse como próxima.
5. Éxito: se muestran las reuniones del alcance del usuario; si no hay: 'No hay reuniones para mostrar.'
6. Fallo técnico: si la información no puede cargarse se muestra 'No fue posible cargar la información. Intente nuevamente.'

**Fecha recepción:** 2026-10-13  
**Estado:** COMPLETED

---

## HU_DN_03_40 — Visualizar las reuniones en una vista de calendario
**Como** Gerente o Desarrollador participante  
**Quiero** Visualizar las reuniones en una vista de calendario  
**Para** ver mis reuniones distribuidas en el tiempo y alternar con la lista

### Criterios de aceptación
1. Dónde: apartado 'Reuniones', conmutador 'Lista / Calendario'.
2. Campos: controles:
   2.1 Conmutador entre las vistas 'Lista' y 'Calendario'.
   2.2 En el calendario cada reunión muestra título y tipo en texto distinguible.
3. Validación: ambas vistas muestran exactamente el mismo conjunto de reuniones del usuario.
4. Restricción: se respeta el mismo alcance por rol de la lista de reuniones.
5. Éxito: al alternar la vista se muestra el calendario con las reuniones del usuario.
6. Fallo técnico: si la información no puede cargarse se muestra 'No fue posible cargar la información. Intente nuevamente.'

**Fecha recepción:** 2026-10-13  
**Estado:** COMPLETED

---

## HU_DN_03_41 — Consultar el detalle de una reunión
**Como** Gerente o Desarrollador participante  
**Quiero** Consultar el detalle de una reunión  
**Para** conocer sus datos completos y acceder a las acciones disponibles

### Criterios de aceptación
1. Dónde: al seleccionar una reunión en la lista o el calendario.
2. Campos: el detalle muestra:
   2.1 Título, tipo, proyecto, fecha y hora, duración, ubicación o enlace y estado.
   2.2 Creador y participantes con su respuesta (pendiente, aceptada o rechazada).
   2.3 Resumen y URL del acta cuando existan.
   2.4 Acciones según el rol: 'Enviar a Google Calendar', 'Aceptar / Rechazar', 'Cancelar reunión' (solo creador) y 'Registrar resumen y acta'.
3. Validación: el tipo de reunión se muestra con texto distinguible.
4. Restricción: un Desarrollador solo accede al detalle de reuniones en las que participa; en otro caso recibe acceso denegado.
5. Éxito: se muestra el detalle completo de la reunión.
6. Fallo técnico: si la información no puede cargarse se muestra 'No fue posible cargar la información. Intente nuevamente.'

**Fecha recepción:** 2026-10-13  
**Estado:** COMPLETED

---

## HU_DN_03_42 — Abrir Google Calendar con un evento prellenado de la reunión, con copia de sus datos si la apertura falla
**Como** Gerente o Desarrollador participante  
**Quiero** Abrir Google Calendar con un evento prellenado de la reunión, con copia de sus datos si la apertura falla  
**Para** guardar la reunión en mi calendario con un solo paso y no perder la información si la integración externa falla

### Criterios de aceptación
1. Dónde: detalle de la reunión, acción 'Enviar a Google Calendar'; tras un fallo al abrir Google Calendar, el mismo detalle de la reunión.
2. Campos: datos prellenados en el evento (2.1) y controles que aparecen si la apertura falla (2.2):
   2.1 Título, fecha y hora, duración, enlace y correos de los integrantes.
   2.2 Mensaje de error y botón 'Copiar datos de la reunión'.
3. Validación: el usuario confirma la creación del evento dentro de Google Calendar; el fallo de la integración no cambia el estado ni los datos de la reunión.
4. Restricción: el sistema no crea ni modifica eventos sin acción y autorización del usuario (RN-AGE-04); no almacena credenciales de Google (RNF-COM-02); el relleno de invitados no está garantizado (R-04); la reunión permanece registrada (RNF-FIA-01). Puede enviar cualquier participante de la reunión (Administrador, Gerente o Desarrollador participante), no solo quien la programa.
5. Éxito: al pulsar la acción se abre Google Calendar con el evento prellenado; al copiar se muestra 'Datos de la reunión copiados.'
6. Fallo: al fallar la apertura: 'No fue posible abrir Google Calendar. Puede copiar los datos de la reunión.'; si el portapapeles no está disponible: 'No fue posible copiar los datos. Cópielos manualmente.'
7. Fallo técnico: ante un error no anticipado (caída del servicio o tiempo de espera agotado) se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-13  
**Estado:** COMPLETED

---

## HU_DN_03_44 — Responder la invitación a una reunión aceptándola o rechazándola
**Como** Gerente o Desarrollador participante  
**Quiero** Responder la invitación a una reunión aceptándola o rechazándola  
**Para** informar al organizador si asistiré

### Criterios de aceptación
1. Dónde: detalle de una reunión en la que soy invitado.
2. Campos: controles:
   2.1 Botón 'Aceptar' y botón 'Rechazar'.
3. Validación: la respuesta pasa de pendiente a aceptada o rechazada y puede modificarse antes de que la reunión ocurra.
4. Restricción: no se puede responder una reunión cancelada ni ya realizada.
5. Éxito: 'Su respuesta ha sido registrada.' y el organizador la ve en la lista de participantes.
6. Fallo: reunión cancelada: 'La reunión fue cancelada; no es posible responder.'
7. Fallo técnico: ante un error no anticipado (caída del servicio o tiempo de espera agotado) se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-13  
**Estado:** COMPLETED

---

## HU_DN_03_45 — Cancelar una reunión que programé
**Como** Gerente creador de la reunión  
**Quiero** Cancelar una reunión que programé  
**Para** avisar al equipo cuando una reunión ya no se realizará

### Criterios de aceptación
1. Dónde: detalle de la reunión, acción 'Cancelar reunión' (visible solo para el creador).
2. Campos: diálogo de confirmación:
   2.1 Mensaje: '¿Está seguro de que desea cancelar esta reunión? Se notificará a los participantes.'
   2.2 Botón 'Confirmar' y botón 'Cancelar'.
3. Validación: sin confirmación no se cancela.
4. Restricción: solo quien creó la reunión puede cancelarla, sin importar su rol; un Administrador no puede cancelar una reunión creada por un Gerente: se rechaza con 'Solo el creador de la reunión puede cancelarla.' (RN-AGE-05).
5. Éxito: 'Reunión cancelada correctamente.'; la reunión pasa a Cancelada, deja de contarse como próxima y los participantes reciben una notificación.
6. Fallo técnico: ante un error no anticipado (caída del servicio o tiempo de espera agotado) se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-13  
**Estado:** COMPLETED

---

## HU_DN_03_46 — Registrar el resumen y la URL del acta de una reunión realizada
**Como** Gerente  
**Quiero** Registrar el resumen y la URL del acta de una reunión realizada  
**Para** dejar constancia de lo tratado y los acuerdos de la reunión

### Criterios de aceptación
1. Dónde: detalle de una reunión realizada, acción 'Registrar resumen y acta'.
2. Campos: el formulario contiene:
   2.1 Resumen: texto, obligatorio, longitud máxima 2000 caracteres. Si está vacío: 'El resumen es obligatorio.'
   2.2 URL del acta: texto con formato de URL, opcional. Si no es válida: 'La URL del acta no tiene un formato válido.'
   2.3 Botón 'Guardar' y botón 'Cancelar'.
3. Validación: una URL inválida se rechaza.
4. Restricción: solo aplica a reuniones realizadas; una reunión pasa a «realizada» automáticamente cuando su hora de fin ya transcurrió, sin acción manual.
5. Éxito: 'Resumen y acta guardados correctamente.' y ambos datos se muestran en el detalle.
6. Fallo técnico: ante un error no anticipado (caída del servicio o tiempo de espera agotado) se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-13  
**Estado:** COMPLETED

---

## EP-06 — Backlog TAR (HU_DN_04_47 … HU_DN_04_55)

Lote Sprint 4 / MVP 2 recibido 2026-10-20. Implementación en rama `feature/ep-06-backlog-tar`.

| ID | Estado |
|---|---|
| HU_DN_04_47 | COMPLETED |
| HU_DN_04_48 | COMPLETED |
| HU_DN_04_49 | COMPLETED |
| HU_DN_04_50 | COMPLETED |
| HU_DN_04_51 | COMPLETED |
| HU_DN_04_52 | COMPLETED |
| HU_DN_04_53 | COMPLETED |
| HU_DN_04_54 | COMPLETED |
| HU_DN_04_55 | COMPLETED |

## EP-06 — Backlog TAR (HU_DN_04_56 … HU_DN_04_61)

Recibidas 2026-10-20. Registro de horas, estado de tarea, permisos de gerente, árbol filtrado y Mis tareas.

| ID | Estado |
|---|---|
| HU_DN_04_56 | COMPLETED |
| HU_DN_04_57 | COMPLETED |
| HU_DN_04_58 | COMPLETED |
| HU_DN_04_59 | COMPLETED |
| HU_DN_04_60 | COMPLETED |
| HU_DN_04_61 | COMPLETED |

La invitación de desarrollador ya no entrega una contraseña en claro. El correo lleva enlace y código de 6 dígitos; la cuenta permanece inactiva hasta autorizar, verificar el código y definir la contraseña.

## EP-07 — Sprints SPR (HU_DN_05_63 … HU_DN_05_71)

| ID | Estado | Backend | Pruebas |
|---|---|---|---|
| HU_DN_05_63 … 67 | COMPLETED | Crear/listar/iniciar sprint, asignar HU | `tests/api/test_sprints_api.py` |
| HU_DN_05_68 | COMPLETED | Burndown ideal/real | `tests/unit/test_burndown.py`, API burndown |
| HU_DN_05_69 | COMPLETED | Cierre sprint `CLOSED` | API close + inmutabilidad |
| HU_DN_05_70 | COMPLETED | Migración masiva incompletas | API close (backlog / sprint destino) |
| HU_DN_05_71 | COMPLETED | Historial sprints cerrados | API history |

---

## EP-08 — Tablero Kanban (HU_DN_05_72 … HU_DN_05_76)

| ID | Título | Estado |
|---|---|---|
| HU_DN_05_72 | Visualizar el tablero Kanban del sprint activo en columnas | COMPLETED |
| HU_DN_05_73 | Mover tarjetas de tarea entre columnas mediante drag & drop o menú | COMPLETED |
| HU_DN_05_74 | Aplicar límites de trabajo en progreso (WIP) por columna | COMPLETED |
| HU_DN_05_75 | Filtrar las tarjetas del tablero Kanban | COMPLETED |
| HU_DN_05_76 | Visualizar bloqueos o dependencias en las tarjetas del tablero | COMPLETED |

### HU_DN_05_72 — Visualizar el tablero Kanban del sprint activo en columnas
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Visualizar el tablero Kanban del sprint activo en columnas  
**Para** monitorear el flujo visual de trabajo de las tareas del sprint en tiempo real
**Criterios de aceptación:**
1. Dónde: Pestaña “Tablero Kanban” dentro del proyecto activo.
2. Campos: La vista organiza las tarjetas de tarea en 6 columnas estándar: 2.1 Por hacer (TODO), 2.2 En progreso (IN_PROGRESS), 2.3 Revisión de código (CODE_REVIEW), 2.4 Pruebas (TESTING), 2.5 Corrección (CORRECTION), 2.6 Completada (DONE).
3. Validación: Cada tarjeta de tarea muestra: título, tipo de tarea, avatar del responsable, etiqueta de HU padre y contador de horas (estimadas vs. trabajadas).
4. Restricción: El Desarrollador visualiza únicamente las tarjetas correspondientes a sus propias tareas dentro del proyecto; Administrador y Gerente visualizan la totalidad de tarjetas del sprint activo.
5. Éxito: Muestra las columnas renderizadas con sus tarjetas; si no hay sprint activo: 'No hay ningún sprint activo en este proyecto.'
6. Fallo técnico: Si la información no puede cargarse se muestra 'No fue posible cargar la información. Intente nuevamente.'

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_05_73 — Mover tarjetas de tarea entre columnas mediante drag & drop o menú
**Como** Administrador, Gerente o Desarrollador (solo mis tareas)  
**Quiero** Mover tarjetas de tarea entre columnas mediante drag & drop o menú  
**Para** actualizar el estado del trabajo de manera ágil e intuitiva
**Criterios de aceptación:**
1. Dónde: Tablero Kanban del sprint activo.
2. Campos: Arrastre de tarjeta o menú contextual de la tarjeta con opción "Mover a...".
3. Validación: Al soltar la tarjeta en una nueva columna, el sistema invoca la transición de estado correspondiente (HU_DN_04_57).
4. Restricción: El Desarrollador solo puede arrastrar o mover sus propias tareas. Si intenta mover una tarjeta ajena: 'Solo puede cambiar el estado de sus propias tareas.' No se permite arrastrar manualmente hacia o desde la columna Corrección (mensaje: 'El estado Corrección solo cambia al reportar o resolver un fix.').
5. Éxito: 'Estado de la tarea actualizado.' y la tarjeta se fija en la columna destino.
6. Fallo técnico: Si la API rechaza el movimiento, la tarjeta regresa automáticamente (rollback visual) a su columna de origen y se muestra el mensaje de error.

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_05_74 — Aplicar límites de trabajo en progreso (WIP) por columna
**Como** Administrador o Gerente  
**Quiero** Aplicar límites de trabajo en progreso (WIP) por columna  
**Para** prevenir cuellos de botella y evitar la sobrecarga de trabajo en fases del flujo
**Criterios de aceptación:**
1. Dónde: Configuración de cabecera de cada columna del tablero Kanban.
2. Campos: 2.1 Límite WIP: campo numérico entero positivo o "Sin límite".
3. Validación: Si el número de tarjetas en una columna supera su límite WIP configurado, la cabecera de la columna cambia a color de advertencia (rojo/naranja) y muestra 'Límite WIP superado ([Actual]/[Límite])'.
4. Restricción: El límite WIP es de carácter informativo/advertencia (soft-limit) y no bloquea el movimiento de tarjetas, permitiendo flexibilidad operativa.
5. Éxito: 'Límite WIP actualizado correctamente.'
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_05_75 — Filtrar las tarjetas del tablero Kanban
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Filtrar las tarjetas del tablero Kanban  
**Para** enfocar la vista en tareas específicas por responsable, historia o tipo
**Criterios de aceptación:**
1. Dónde: Barra superior de herramientas del tablero Kanban.
2. Campos: 2.1 Texto libre: búsqueda por título de tarea. 2.2 Responsable: desplegable con miembros del proyecto. 2.3 Historia de Usuario: desplegable con HUs del sprint actual. 2.4 Tipo de tarea: Frontend, Backend, BD, QA, etc.
3. Validación: Oculta dinámicamente las tarjetas que no coincidan con los criterios seleccionados.
4. Restricción: El Desarrollador filtra únicamente entre las tarjetas que tiene visibles.
5. Éxito: Muestra solo las tarjetas coincidentes en sus respectivas columnas.
6. Fallo: Sin coincidencias: las columnas se muestran vacías con el aviso 'No se encontraron tarjetas con los filtros aplicados.'

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_05_76 — Visualizar bloqueos o dependencias en las tarjetas del tablero
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Visualizar bloqueos o dependencias en las tarjetas del tablero  
**Para** identificar rápidamente los impedimentos que detienen el avance del trabajo
**Criterios de aceptación:**
1. Dónde: Tarjeta de tarea dentro del tablero Kanban.
2. Campos: 2.1 Badge de bloqueo: ícono distintivo (candado/alerta roja) en la esquina de la tarjeta. 2.2 Detalle al hacer clic/hover: muestra el motivo del bloqueo o la tarea dependiente no completada.
3. Validación: Se activa cuando la tarea tiene un flag de impedimento reportado o una tarea predecesora pendiente.
4. Restricción: Visible para todos los usuarios que tengan acceso a la tarjeta.
5. Éxito: Muestra la insignia visual de bloqueo claramente diferenciada en la tarjeta.
6. Fallo técnico: Si los datos del bloqueo no cargan se omiten los detalles adicionales manteniendo el ícono de alerta básico.

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

## Épica 09: Documentación y base de conocimiento

### HU_DN_06_77 — Registrar una entrada de documentación en un proyecto
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Registrar una entrada de documentación en un proyecto  
**Para** dejar el conocimiento del proyecto disponible, previa aprobación
**Criterios de aceptación:**
1. Dónde: Pestaña “Conocimiento” del proyecto, botón “Nueva entrada”.
2. Campos: El formulario contiene:
   2.1 Título: texto, obligatorio, longitud máxima 100 caracteres. Si está vacío: 'El título es obligatorio.'
   2.2 Categoría: lista desplegable obligatoria con Técnica, Funcional, Reunión, General y Prompt. Si falta: 'Seleccione una categoría.'
   2.3 Objetivo: texto, opcional.
   2.4 Etiquetas: texto, opcionales.
   2.5 Contenido: texto propio.
   2.6 Enlace externo: URL con formato válido. Si no es válida: 'El enlace no tiene un formato de URL válido.'
   2.7 Botón “Registrar entrada” y botón “Cancelar”.
3. Validación: Debe existir contenido de texto o enlace externo; si faltan ambos: 'Ingrese contenido o un enlace externo.'
4. Restricción: No se almacenan archivos, solo texto y/o enlace (S-07); el sistema avisa que la visibilidad en DashNode no controla los permisos del recurso externo (RN-DOC-03); todo texto se escapa al mostrarse (RNF-SEG-10).
5. Éxito: 'Entrada registrada correctamente. Quedó pendiente de aprobación.'; la entrada queda en estado Pendiente y no es visible para otros desarrolladores hasta ser aprobada (RN-DOC-05).
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_78 — Editar una entrada de documentación
**Como** autor de la entrada, Administrador o Gerente  
**Quiero** Editar una entrada de documentación  
**Para** corregir o completar la información registrada
**Criterios de aceptación:**
1. Dónde: Pestaña “Conocimiento”, acción “Editar” de la entrada.
2. Campos: El formulario contiene:
   2.1 Los mismos campos y reglas de HU_DN_06_77, precargados.
   2.2 Botón “Guardar cambios” y botón “Cancelar”.
3. Validación: El autor edita sus entradas Pendientes o Rechazadas; el Administrador y el Gerente editan cualquier entrada del proyecto.
4. Restricción: Un Desarrollador no edita entradas ajenas ni aprobadas y recibe acceso denegado. Al editar una entrada ya aprobada, esta vuelve al estado Pendiente y deja de ser visible para el Desarrollador hasta que otro aprobador la apruebe de nuevo.
5. Éxito: 'Entrada actualizada correctamente.'
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_79 — Eliminar una entrada de documentación
**Como** Administrador o Gerente  
**Quiero** Eliminar una entrada de documentación  
**Para** retirar entradas erróneas u obsoletas de la base de conocimiento
**Criterios de aceptación:**
1. Dónde: Pestaña “Conocimiento”, acción “Eliminar” de la entrada.
2. Campos: Diálogo de confirmación:
   2.1 Mensaje: '¿Está seguro de que desea eliminar esta entrada?'
   2.2 Botón “Confirmar” y botón “Cancelar”.
3. Validación: Sin confirmación no se elimina.
4. Restricción: Solo Administrador y Gerente eliminan entradas; el Desarrollador recibe acceso denegado. El borrado es lógico: la entrada deja de listarse y consultarse, pero se conserva en base de datos.
5. Éxito: 'Entrada eliminada correctamente.' y deja de listarse.
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_80 — Consultar el listado de entradas de documentación del proyecto
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Consultar el listado de entradas de documentación del proyecto  
**Para** encontrar la información documentada del proyecto
**Criterios de aceptación:**
1. Dónde: Pestaña “Conocimiento” del proyecto.
2. Campos: El listado muestra por entrada:
   2.1 Título, categoría, objetivo, estado de aprobación (Pendiente, Aprobada o Rechazada) y enlace.
   2.2 Las entradas ancladas aparecen destacadas al inicio.
3. Validación: El Administrador y el Gerente ven todas las entradas del proyecto; el Desarrollador, solo las aprobadas con visibilidad habilitada y las propias.
4. Restricción: Una entrada restringida o no aprobada no aparece al Desarrollador (RN-DOC-02).
5. Éxito: Se listan las entradas permitidas; sin entradas: 'No hay entradas de documentación.' con la acción sugerida “Nueva entrada”.
6. Fallo técnico: Si la información no puede cargarse se muestra 'No fue posible cargar la información. Intente nuevamente.'

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_81 — Recibir acceso denegado al consultar directamente una entrada restringida o no aprobada
**Como** Desarrollador  
**Quiero** Recibir acceso denegado al consultar directamente una entrada restringida o no aprobada  
**Para** que la información no autorizada no se exponga aunque conozca su identificador
**Criterios de aceptación:**
1. Dónde: Solicitud directa de una entrada por su identificador o ruta.
2. Campos: No aplica captura de datos; la acción no requiere formulario.
3. Validación: Si la entrada está restringida o no aprobada y no es del solicitante, el servidor deniega la consulta.
4. Restricción: La respuesta no incluye contenido ni enlace externo; el autor conserva acceso a sus propias entradas (RN-DOC-02).
5. Éxito: Se muestra 'No tiene acceso a esta entrada.'
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_82 — Control de visibilidad de documentación para desarrolladores
**Como** Administrador o Gerente  
**Quiero** Alternar la visibilidad de una entrada de documentación aprobada para los desarrolladores  
**Para** controlar qué información aprobada está disponible para el equipo de desarrollo

**Criterios de aceptación:**
1. Dónde: Pestaña “Conocimiento” del proyecto, conmutador de visibilidad en la tarjeta de entrada aprobada.
2. Campos: Interruptor/conmutador “Visible para desarrolladores” (activo/inactivo).
3. Validación: Solo se puede alternar la visibilidad de entradas en estado Aprobada (`APPROVED`).
4. Restricción: Solo Administrador y Gerente pueden modificar la visibilidad. Una entrada no aprobada no puede ser visible para desarrolladores (`is_visible_to_devs = False`). El cambio genera trazabilidad en registro de auditoría (`audit_logs`, RNF-SEG-07).
5. Éxito: Se muestra 'Visibilidad actualizada correctamente.' y el estado visual se actualiza de inmediato.
6. Fallo: Si la entrada no está aprobada, se rechaza con 'Solo se puede cambiar la visibilidad de entradas aprobadas.' Ante error técnico: 'No fue posible completar la operación. Intente nuevamente.'

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_83 — Visualización de cola de aprobación de documentación
**Como** Administrador o Gerente  
**Quiero** Consultar la cola de entradas de documentación pendientes de aprobación  
**Para** revisar y gestionar las solicitudes de documentación enviadas por el equipo

**Criterios de aceptación:**
1. Dónde: Pestaña “Cola de aprobación” en la sección de Conocimiento del proyecto.
2. Campos: Lista de entradas pendientes con: título, autor, categoría, fecha de creación y acciones directas (Aprobar, Rechazar).
3. Validación: Si no hay entradas pendientes, se muestra el estado vacío: 'No hay entradas pendientes de aprobación.'
4. Restricción: Si un Desarrollador intenta acceder a la cola, el servidor deniega el acceso con HTTP 403 Forbidden.
5. Éxito: Se listan todas las entradas en estado `PENDING` del proyecto con contador visual.
6. Fallo técnico: Ante un error de conexión se muestra 'No fue posible cargar la información. Intente nuevamente.'

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_84 — Aprobación de entrada de documentación
**Como** Administrador o Gerente  
**Quiero** Aprobar una entrada de documentación pendiente  
**Para** validar su contenido y ponerla a disposición del proyecto

**Criterios de aceptación:**
1. Dónde: Cola de aprobación de documentación, botón “Aprobar” de la entrada.
2. Campos: Acción directa (sin formulario adicional requerido).
3. Validación: Solo se pueden procesar entradas en estado Pendiente (`PENDING`).
4. Restricción (RN-DOC-01): Si el usuario que intenta aprobar es el mismo autor de la entrada, la acción se deshabilita y se muestra 'No puede aprobar su propia entrada.' (también validado en backend con 403 Forbidden).
5. Éxito: Se muestra 'Entrada aprobada correctamente.', el estado pasa a `APPROVED`, `is_visible_to_devs` queda habilitado por defecto y la entrada sale de la cola de aprobación. Registra trazabilidad en `audit_logs` (RNF-SEG-07).
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.'

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_85 — Rechazo de entrada de documentación con retroalimentación
**Como** Administrador o Gerente  
**Quiero** Rechazar una entrada de documentación pendiente indicando observaciones  
**Para** que el autor conozca los motivos del rechazo y realice las correcciones necesarias

**Criterios de aceptación:**
1. Dónde: Cola de aprobación de documentación, botón “Rechazar” de la entrada.
2. Campos: Modal con:
   2.1 Campo de texto multilínea “Motivo de rechazo (opcional)”.
   2.2 Botón “Confirmar rechazo” y botón “Cancelar”.
3. Validación: Solo se pueden rechazar entradas en estado Pendiente (`PENDING`).
4. Restricción: Solo Administrador y Gerente pueden rechazar. La entrada pasa a `REJECTED`, sale de la cola de aprobación y se oculta para otros desarrolladores. El autor conserva acceso exclusivo para consultar el motivo, editarla y reenviarla. Registra auditoría (RNF-SEG-07).
5. Éxito: Se muestra 'Entrada rechazada correctamente.'
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.'

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_86 — Reenvío de entrada rechazada a nueva revisión
**Como** Desarrollador, Gerente o Administrador (autor de la entrada rechazada)  
**Quiero** Reenviar una entrada de documentación rechazada a aprobación tras realizar ajustes  
**Para** que sea nuevamente revisada por el Administrador o Gerente

**Criterios de aceptación:**
1. Dónde: Tarjeta de entrada en estado Rechazada (`REJECTED`) en la base de conocimiento o modal de edición.
2. Campos: El formulario muestra el motivo de rechazo previo como referencia y permite actualizar título, categoría, objetivo, contenido o recurso externo. Botón “Reenviar a aprobación”.
3. Validación: Solo se pueden reenviar entradas en estado Rechazada (si no: 'Solo se pueden reenviar entradas rechazadas.').
4. Restricción: Solo el autor original de la entrada puede reenviarla. Al confirmar el reenvío, el estado cambia a Pendiente (`PENDING`), `is_visible_to_devs` se mantiene activo para el ciclo de revisión, y reaparece en la cola de aprobación.
5. Éxito: Se muestra 'Entrada reenviada a aprobación.'
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.'

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_87 — Anclar o desanclar una entrada de documentación al inicio de la lista
**Como** Administrador o Gerente  
**Quiero** Anclar o desanclar una entrada de documentación al inicio de la lista  
**Para** destacar información relevante o de consulta frecuente

**Criterios de aceptación:**
1. Dónde: Pestaña “Conocimiento”, acción “Anclar” / “Desanclar” en la entrada.
2. Campos: Control: 2.1 Ícono / Botón “Anclar al inicio” o “Desanclar”.
3. Validación: Al anclar, la entrada pasa a mostrarse destacada al inicio del listado.
4. Restricción: Solo Administrador y Gerente pueden anclar o desanclar entradas.
5. Éxito: 'Entrada anclada correctamente.' o 'Entrada desanclada correctamente.'
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

### HU_DN_06_89 — Anclar una entrada importante al inicio de la lista
**Como** Administrador o Gerente  
**Quiero** Anclar una entrada importante al inicio de la lista  
**Para** destacar la documentación clave del proyecto

**Criterios de aceptación:**
1. Dónde: Pestaña “Conocimiento”, acción “Anclar” de la entrada; la misma acción alterna a “Desanclar”.
2. Campos: No aplica captura de datos; la acción no requiere formulario.
3. Validación: Las entradas ancladas aparecen destacadas al inicio de la lista; al desanclar vuelven a su posición normal.
4. Restricción: Solo Administrador y Gerente anclan o desanclan.
5. Éxito: 'Entrada anclada.' o 'Entrada desanclada.' según la acción.
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.' sin alterar datos.

**Fecha recepción:** 2026-10-28  
**Estado:** COMPLETED

---

## Estado de implementación — EP-09 Documentación y base de conocimiento (HU_DN_06_77 … HU_DN_06_89)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_06_77 | Implementado | `POST /api/v1/projects/{projectId}/documentation`, validaciones de título (<= 100), categoría (Técnica, Funcional, Reunión, General, Prompt), contenido o URL obligatorios, formato URL válido, estado inicial `PENDING`, aviso de recurso externo (RN-DOC-03). Tests: `test_hu_77_*`, `test_validate_optional_url`. |
| HU_DN_06_78 | Implementado | `PUT /api/v1/projects/{projectId}/documentation/{id}`, permisos de autor en estado PENDING/REJECTED, Gerente y Admin en cualquier estado, transición de APPROVED a PENDING al editar (RN-DOC-05). Tests: `test_hu_78_*`, `test_documentation_can_edit_rules`. |
| HU_DN_06_79 | Implementado | `DELETE /api/v1/projects/{projectId}/documentation/{id}`, borrado lógico (`is_deleted = True`), solo Gerente y Admin, confirmación con texto literal. Tests: `test_hu_79_*`, `test_documentation_can_delete_rules`. |
| HU_DN_06_80 | Implementado | `GET /api/v1/projects/{projectId}/documentation`, listado ordenado con entradas ancladas (`is_pinned`) al inicio, alcance por rol (Admin/Gerente ven todas; Desarrolladores solo aprobadas y propias), filtros de búsqueda y categoría, estado vacío con mensaje literal. Tests: `test_hu_80_*`, `test_documentation_can_view_rules`. |
| HU_DN_06_81 | Implementado | `GET /api/v1/projects/{projectId}/documentation/{id}`, rechazo 403 Forbidden con mensaje exacto `'No tiene acceso a esta entrada.'` para entradas restringidas/no aprobadas de otros usuarios. Tests: `test_hu_81_*`. |
| HU_DN_06_82 | Implementado | `PATCH /api/v1/projects/{projectId}/documentation/{id}/visibility`, conmutador de visibilidad `is_visible_to_devs` solo para entradas aprobadas y roles Admin/Gerente, trazabilidad RNF-SEG-07 en `audit_logs`. Tests: `test_hu_82_*`. |
| HU_DN_06_83 | Implementado | `GET /api/v1/projects/{projectId}/documentation/pending-approvals`, cola de aprobación para Admin y Gerente, 403 para Desarrolladores, mensaje literal de cola vacía `'No hay entradas pendientes de aprobación.'`. Tests: `test_hu_83_*`. |
| HU_DN_06_84 | Implementado | `POST /api/v1/projects/{projectId}/documentation/{id}/approve`, aprobación directa, restricción RN-DOC-01 de auto-aprobación (`'No puede aprobar su propia entrada.'`), paso a `APPROVED` y salida de cola. Tests: `test_hu_84_*`. |
| HU_DN_06_85 | Implementado | `POST /api/v1/projects/{projectId}/documentation/{id}/reject`, rechazo con feedback opcional `rejection_reason`, paso a `REJECTED`, ocultamiento a terceros y acceso reservado al autor. Tests: `test_hu_85_*`. |
| HU_DN_06_86 | Implementado | `POST /api/v1/projects/{projectId}/documentation/{id}/resubmit`, reenvío exclusivo por el autor de entradas en estado `REJECTED`, consulta de feedback previo y retorno a `PENDING`. Tests: `test_hu_86_*`. |
| HU_DN_06_87 | Implementado | `PATCH /api/v1/projects/{projectId}/documentation/{id}/pin` y `POST .../pin`, conmutador de anclado de entrada, restricción exclusiva para Admin y Gerente, ordenamiento destacado al inicio, trazabilidad RNF-SEG-07 en `audit_logs`. Mensajes exactos: `'Entrada anclada correctamente.'` / `'Entrada desanclada correctamente.'`. Tests: `test_hu_87_89_*`, `test_documentation_can_pin_rules`. |
| HU_DN_06_89 | Implementado | `PATCH /api/v1/projects/{projectId}/documentation/{id}/pin`, acción directa sin formulario, entradas ancladas destacadas al inicio y retorno a posición normal al desanclar, soporte de respuesta corta `'Entrada anclada.'` / `'Entrada desanclada.'` y extendida. Tests: `test_hu_87_89_*`, `test_documentation_can_pin_rules`. |

Mensajes literales en `app/modules/documentation/domain/messages.py`. Migraciones `015_ep09_documentation_entries.py` y `016_ep09_doc_approvals.py`. Rutas HTTP en `app/orchestration/documentation_routes.py`.


---

# Épica 11: Issues y evidencias (HU_DN_07_97 … HU_DN_07_101)

## HU_DN_07_97 — Crear un issue (Fix) en un proyecto
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Crear un issue (Fix) en un proyecto  
**Para** registrar un problema del proyecto y darle seguimiento  

### Criterios de aceptación:
1. Dónde: Pestaña “Issues” del proyecto, botón “Nuevo fix”.
2. Campos: El formulario contiene:
   2.1 Título: texto, obligatorio, máximo 100 caracteres. Si está vacío: 'El título es obligatorio.'
   2.2 Descripción: texto, opcional, máximo 5000 caracteres. Si excede: 'La descripción no puede superar 5000 caracteres.'
   2.3 Severidad: lista desplegable obligatoria con Baja, Media, Alta y Crítica. Si falta: 'Debe seleccionar la severidad.'
   2.4 Tipo: lista desplegable obligatoria con Bug, Regresión, Rendimiento, Seguridad y UX. Si falta: 'Debe seleccionar el tipo.'
   2.5 Botón “Crear fix” y botón “Cancelar”.
3. Validación: Un issue sin título, severidad o tipo se rechaza.
4. Restricción: El usuario debe ser miembro activo del proyecto. El estado inicial es Abierto (OPEN). Un reintento con la misma Idempotency-Key devuelve el issue ya creado.
5. Éxito: 'Issue creado correctamente.'; el issue aparece en la lista del proyecto y se encola el evento de notificación.
6. Fallo técnico: Ante un error no anticipado se muestra 'No fue posible completar la operación. Intente nuevamente.'

**Fecha recepción:** 2026-11-07  
**Estado:** COMPLETED

---

## HU_DN_07_98 — Asociar evidencia a un issue
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Asociar evidencia a un issue  
**Para** respaldar el problema con imágenes, videos o registros  

### Criterios de aceptación:
1. Dónde: Detalle del issue, botón “Adjuntar evidencia”.
2. Campos: Archivo (Imagen <= 5MB, Video <= 25MB y 60s, Registro <= 1MB), Título (opcional), Botones Adjuntar/Cancelar con barra de progreso.
3. Validación: Tamaño, formato real (firma binaria), decodificación y eliminación de metadata EXIF. Detección de duplicados con hash SHA-256.
4. Restricción: El archivo falso se rechaza (polyglots). Evidencias almacenadas en buckets privados con nombre UUID.
5. Éxito: 'Evidencia adjuntada correctamente.'
6. Fallo: Mensajes específicos para formato no admitido, tamaño excesivo, video muy largo o evidencia duplicada.
7. Fallo técnico: Error 500 estándar. Sin archivos parciales almacenados.

**Fecha recepción:** 2026-11-07  
**Estado:** COMPLETED

---

## HU_DN_07_99 — Consultar la lista de issues de un proyecto
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Consultar la lista de issues de un proyecto  
**Para** conocer los problemas abiertos y resueltos  

### Criterios de aceptación:
1. Dónde: Pestaña “Issues” del proyecto.
2. Campos: Lista de issues mostrando título, severidad, tipo, estado, responsable, fecha de creación y cantidad de evidencias.
3. Validación: Orden por defecto (abiertos primero, luego severidad, luego fecha). Paginación por cursor de 25 elementos.
4. Restricción: Solo miembros del proyecto.
5. Éxito: Muestra la tabla de issues. Si vacío: 'El proyecto no tiene issues.'
6. Fallo técnico: Mensaje de error estándar.

**Fecha recepción:** 2026-11-07  
**Estado:** COMPLETED

---

## HU_DN_07_100 — Consultar el detalle de un issue con su evidencia, respuestas de IA, responsable y nota de resolución
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Consultar el detalle de un issue con su evidencia, respuestas de IA, responsable y nota de resolución  
**Para** tener toda la información del problema en un solo lugar  

### Criterios de aceptación:
1. Dónde: Pestaña “Issues”, al seleccionar un issue.
2. Campos: Detalles generales (título, descripción, severidad, tipo, estado), evidencias (miniatura, tamaño), resumen respuestas IA y nota de resolución/responsable.
3. Validación: Muestra los componentes cuando existen.
4. Restricción: Las URLs de evidencia deben ser URLs firmadas generadas en backend y con vencimiento de 5 min.
5. Éxito: Renderizado completo del issue.
6. Fallo técnico: Mensaje de error estándar o 404/403 según permisos.

**Fecha recepción:** 2026-11-07  
**Estado:** COMPLETED

---

## HU_DN_07_101 — Filtrar los issues por estado, severidad y tipo
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Filtrar los issues por estado, severidad y tipo  
**Para** priorizar los problemas que requieren atención  

### Criterios de aceptación:
1. Dónde: Barra de filtros de la pestaña “Issues”.
2. Campos: Desplegables de Estado, Severidad y Tipo.
3. Validación: Combinables (AND lógico), filtrado aplicado en servidor y URL sincronizada.
4. Restricción: No modifican datos. Paginación mantenida (pero reseteo de cursor al cambiar).
5. Éxito: Lista actualizada de issues.
6. Fallo: Si no hay matches: 'No se encontraron issues con los filtros aplicados.'
7. Fallo técnico: Error estándar.

**Fecha recepción:** 2026-11-07  
**Estado:** COMPLETED

---

## Estado de implementación — EP-11 Issues y evidencias (HU_DN_07_97 … HU_DN_07_101)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_07_97 | Implementado | `POST /api/v1/projects/{projectId}/issues`, validación de campos obligatorios, Idempotency-Key para reintentos, encolado de notificación a miembros. Tests: `test_hu_97_*`. |
| HU_DN_07_98 | Implementado | `POST /api/v1/projects/{projectId}/issues/{issueId}/evidences`, validación de límites de peso, firma binaria, eliminación de EXIF, detección de duplicados SHA-256, rechazo de polyglots. Tests: `test_hu_98_*`. |
| HU_DN_07_99 | Implementado | `GET /api/v1/projects/{projectId}/issues`, ordenamiento por defecto (abiertos primero, severidad, fecha desc), paginación por cursor de 25 elementos, mensaje literal de estado vacío. Tests: `test_hu_99_*`. |
| HU_DN_07_100 | Implementado | `GET /api/v1/projects/{projectId}/issues/{issueId}` y `.../content`, generación de URLs firmadas HMAC con vencimiento de 5 minutos, renderizado de evidencias y respuestas de IA. Tests: `test_hu_100_*`. |
| HU_DN_07_101 | Implementado | `GET /api/v1/projects/{projectId}/issues?status=...&severity=...&type=...`, filtrado combinado AND en servidor, sincronización con URL, mensaje literal sin coincidencias. Tests: `test_hu_101_*`. |

## Estado de implementación — EP-11 Ciclo de vida de issues y vínculo con tareas (HU_DN_07_102 … HU_DN_07_105)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_07_102 | Implementado | `PATCH /api/v1/projects/{project_id}/issues/{issue_id}/assignee`, asignación restringida a Administrador o Gerente hacia desarrollador miembro activo, bloqueo optimista por `version` (HTTP 409), evento en `outbox_events` y notificación transaccional. Tests: `tests/api/test_issues_lifecycle_api.py`. |
| HU_DN_07_103 | Implementado | `POST /api/v1/projects/{project_id}/issues/{issue_id}/resolve` y `POST /api/v1/projects/{project_id}/issues/{issue_id}/close`, nota de resolución obligatoria (máx. 2000 caracteres), transición de cierre exclusiva de Administrador o Gerente (`resolved` -> `closed`), bloqueo optimista y notificación al creador. Tests: `tests/unit/test_fixes_domain.py`, `tests/api/test_issues_lifecycle_api.py`. |
| HU_DN_07_104 | Implementado | `POST /api/v1/projects/{project_id}/tasks/{task_id}/report-fix`, creación atómica de issue vinculado a `task_id` y transición de la tarea a `CORRECTION` preservando `status_before_correction` en reportes sucesivos, rollback atómico ante fallos y soporte de `Idempotency-Key`. Tests: `tests/api/test_issues_lifecycle_api.py`. |
| HU_DN_07_105 | Implementado | Restauración automática/condicional de tareas en `CORRECTION` al resolver o cerrar el último issue abierto vinculado (`other_open_issues_count == 0`), preselección/respaldo de `status_before_correction` o `'IN_PROGRESS'` cuando es nulo, mantenimiento en `CORRECTION` si aún existen otros issues abiertos. Tests: `tests/unit/test_fixes_domain.py`, `tests/api/test_issues_lifecycle_api.py`. |

---

# ÉPICA 12: ANÁLISIS DE IA POR IMAGEN Y VIDEO

## HU_DN_07_106 — Solicitar análisis visual de IA sobre la evidencia de un issue
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Solicitar un análisis visual de IA sobre una imagen o video adjunto como evidencia  
**Para** Obtener una descripción del problema, causa probable y sugerencia de solución  

### Criterios de aceptación:
1. Dónde: Detalle del issue, sección de respuestas de IA.
2. Campos: Casilla de verificación de privacidad ("Confirmo que la evidencia no contiene contraseñas, tokens ni datos personales."), botón "Analizar con IA".
3. Validación: El botón permanece deshabilitado hasta marcar la casilla. En backend, se rechaza la solicitud si `user_confirmed_no_sensitive_data` es falso.
4. Restricción: Encolamiento no bloqueante con timeout de 30s. Si ya existe un análisis previo con idéntico hash SHA-256 de evidencia y versión de prompt (`reuse_key`), se retorna la respuesta almacenada sin invocar API de pago externa (`reused: True`). Cuotas diarias independientes por usuario y servicio (`AI_USER_DAILY_LIMIT`, `AI_VISION_DAILY_LIMIT`).
5. Éxito: Código 202 Accepted con `analysis_id`, o 200 OK en caso de reuso por hash.
6. Fallo: 400 Bad Request si no hay confirmación o no hay evidencia visual; 429 Too Many Requests si se agotó la cuota diaria.

**Estado:** COMPLETED

---

## HU_DN_07_107 — Visualizar la respuesta estructurada del análisis de IA con advertencia de no verificación
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Ver la respuesta del análisis de IA estructurada en 3 bloques con un aviso visual de que es una sugerencia no verificada  
**Para** Comprender el problema y evaluar la solución propuesta de forma crítica  

### Criterios de aceptación:
1. Dónde: Detalle del issue, tarjeta de resultado del análisis.
2. Campos: `problem_description` (descripción del problema), `probable_cause` (causa probable) y `suggested_solution` (solución sugerida). Máximo 150 palabras en total.
3. Validación: Distintivo visual rojo `'Sugerencia generada por IA no verificada'`. Si el modelo no puede inferir la solución, fallback literal: `'No hay contexto suficiente para proponer una solución.'`.
4. Restricción: Renderizado como texto plano escapado, sin interpretación de HTML/Markdown potencialmente malicioso (prevención de XSS y Prompt Injection indirecto).
5. Éxito: Visualización clara de los 3 bloques y el distintivo de advertencia.

**Estado:** COMPLETED

---

## HU_DN_07_108 — Consultar las respuestas de IA almacenadas para un issue
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Ver el historial de análisis de IA generados para el issue  
**Para** Conocer las sugerencias previas sin tener que reejecutar el análisis  

### Criterios de aceptación:
1. Dónde: Pestaña o sección de historial de análisis en el detalle del issue (`GET /api/v1/projects/{projectId}/issues/{issueId}/ai-analyses`).
2. Campos: Nombre del solicitante, fecha de solicitud, estado de validación humana (`Pendiente de validación`, `Validada`, `Rechazada`) y resumen del análisis.
3. Validación: Excluye registros con eliminación lógica (`deleted_at IS NULL`). Solo accesible para miembros activos del proyecto.
4. Restricción: Estado vacío literal cuando no hay análisis: `'Este issue no tiene respuestas de IA.'`.
5. Éxito: Listado ordenado cronológicamente descendente de análisis guardados.

**Estado:** COMPLETED

---

## HU_DN_07_109 — Eliminar una respuesta de IA almacenada (eliminación lógica)
**Como** Administrador, Gerente o Desarrollador que solicitó el análisis  
**Quiero** Eliminar una respuesta de IA que ya no sea relevante o contenga información errónea  
**Para** Mantener limpio el historial de análisis del issue  

### Criterios de aceptación:
1. Dónde: Detalle o historial de respuestas de IA en el issue (`DELETE /api/v1/projects/{projectId}/issues/{issueId}/ai-analyses/{analysisId}`).
2. Campos: Botón de eliminar con diálogo de confirmación: `'¿Está seguro de que desea eliminar esta respuesta de IA?'`.
3. Validación: Restringido a Administradores, Gerentes o el usuario autor que solicitó el análisis. Bloqueado si el análisis está en estado de procesamiento (`status == 'PROCESSING'`).
4. Restricción: Eliminación lógica (`deleted_at`, `deleted_by`), registro obligatorio en `audit_logs` con `action = 'ai_analysis.deleted'`. No modifica el estado del issue ni de tareas asociadas.
5. Éxito: Mensaje literal `'Respuesta de IA eliminada correctamente.'`.

**Estado:** COMPLETED

---

## HU_DN_07_110 — Manejo de errores específicos en el análisis de IA y reintento
**Como** Administrador, Gerente o Desarrollador  
**Quiero** Recibir mensajes de error comprensibles cuando falle el análisis de IA y poder reintentarlo  
**Para** Saber qué ocurrió y reintentar sin necesidad de volver a subir la evidencia  

### Criterios de aceptación:
1. Dónde: Sección de análisis de IA ante fallos de procesamiento o validación.
2. Campos: Mensaje de error tipado según código de falla y botón "Reintentar".
3. Mapeo de errores:
   - `EVIDENCE_LOAD_ERROR`: `'No fue posible cargar la evidencia.'`
   - `UNSUPPORTED_FORMAT`: `'El formato de la evidencia no es admitido para el análisis.'`
   - `AI_PROVIDER_ERROR`: `'El servicio de IA no pudo procesar la solicitud.'`
   - `AI_OUTPUT_INVALID`: `'El servicio de IA no pudo procesar la solicitud.'`
   - `AI_TIMEOUT`: `'El análisis excedió el tiempo de espera.'`
   - `AI_QUOTA_EXHAUSTED`: `'Se agotó la cuota gratuita del servicio de IA. Intente más tarde.'`
   - `NO_EVIDENCE`: `'El issue no tiene evidencia para analizar.'`
   - `DAILY_LIMIT_REACHED`: `'Alcanzó el límite diario de solicitudes de IA.'`
4. Validación: El reintento conserva la evidencia y el checkbox marcado, reintentando la llamada sin requerir subida de nuevo archivo.
5. Éxito: Reintento exitoso o visualización de error amigable.

**Estado:** COMPLETED

---

## Estado de implementación — EP-12 Análisis de IA por imagen y video (HU_DN_07_106 … HU_DN_07_113)

| HU | Estado | Evidencia |
| --- | --- | --- |
| HU_DN_07_106 | Implementado | `POST /api/v1/projects/{projectId}/issues/{issueId}/ai-analyses`, validación obligatoria de checkbox de privacidad, hash reuse `SHA-256(evidence.sha256 \|\| prompt_version)`, cuotas diarias independientes (`ai_user_daily_limit`, `ai_vision_daily_limit`), zero paid API calls. Tests: `test_ai_analysis_api.py`, `qa_console_ep12_runner.py`. |
| HU_DN_07_107 | Implementado | `GET /api/v1/projects/{projectId}/issues/{issueId}/ai-analyses/{analysisId}`, 3 bloques estructurados (`problem_description`, `probable_cause`, `suggested_solution`) con límite estricto <= 150 palabras, distintivo rojo `'Sugerencia generada por IA no verificada'`, fallback de contexto insuficiente y escape de texto plano. Tests: `test_ai_analysis_domain.py`, `AiAnalysisSection.test.tsx`. |
| HU_DN_07_108 | Implementado | `GET /api/v1/projects/{projectId}/issues/{issueId}/ai-analyses`, listado de análisis con autor, fecha, estado de validación humana y resumen, exclusión de soft-deleted (`deleted_at IS NULL`), restricción de miembros de proyecto y mensaje de estado vacío. Tests: `test_ai_analysis_api.py`, `AiAnalysisSection.test.tsx`. |
| HU_DN_07_109 | Implementado | `DELETE /api/v1/projects/{projectId}/issues/{issueId}/ai-analyses/{analysisId}`, confirmación modal, control RBAC (Admin, Gerente o Autor), bloqueo si `status == 'PROCESSING'`, soft delete con `deleted_at`/`deleted_by` y registro auditable en `audit_logs` (`ai_analysis.deleted`). Tests: `test_ai_analysis_api.py`, `qa_console_ep12_runner.py`. |
| HU_DN_07_110 | Implementado | Mapeo tipado de errores por código (`NO_EVIDENCE`, `UNSUPPORTED_FORMAT`, `AI_QUOTA_EXHAUSTED`, etc.) con botón reintentar conservando contexto de evidencia. Tests: `test_ai_analysis_api.py`, `AiAnalysisSection.test.tsx`, `qa_console_ep12_runner.py`. |
| HU_DN_07_111 | Implementado | `POST /api/v1/projects/{projectId}/issues/{issueId}/ai-analyses/{analysisId}/validate`, control RBAC (solo Admin o Gerente), transición a `VALIDATED`, registro de `validated_by` y `validated_at`, protección 409 `INVALID_VALIDATION_STATE` si no está en estado pendiente. Mensaje literal: `'Respuesta de IA validada correctamente.'`. Tests: `test_ai_analysis_domain.py`, `test_ai_analysis_api.py`, `qa_console_ep12_runner.py`. |
| HU_DN_07_112 | Implementado | `POST /api/v1/projects/{projectId}/issues/{issueId}/ai-analyses/{analysisId}/reject`, control RBAC (solo Admin o Gerente), transición a `REJECTED`, registro de `rejected_by` y `rejected_at`, protección 409 `INVALID_VALIDATION_STATE` si ya fue rechazada. Mensaje literal: `'Respuesta de IA rechazada.'`. Tests: `test_ai_analysis_domain.py`, `test_ai_analysis_api.py`, `qa_console_ep12_runner.py`. |
| HU_DN_07_113 | Implementado | Cálculo server-side de `requires_human_validation` (booleano) y resolución de nombres de validadores/rechazadores. Aviso visible en UI `'Esta propuesta de IA no ha sido validada. Requiere validación de un Administrador o Gerente antes de actuar.'` con icono de advertencia (`AlertTriangle`) y `'Validada por {name} el {date}.'` con icono de éxito. Contrato DA-08 Mutación Cero garantizado (sin mutación de fixes ni story_tasks). Tests: `test_ai_analysis_domain.py`, `AiAnalysisSection.test.tsx`, `qa_console_ep12_runner.py`. |
| Extra: Resilient Voice Transcribe | Implementado | `POST /api/v1/ai/voice-transcribe`, orquestador híbrido resiliente Whisper/Gemini REST, cooldown de fallas, soporte para `gemini-3.5-transcribe` con vocabulario personalizado y modelos multimodales, filtro de silencio/alucinaciones en memoria. Tests: `test_hybrid_transcription.py`. |

---

## HU_DN_07_111 — Validar una respuesta de IA antes de actuar sobre ella
**Como** Administrador o Gerente  
**Quiero** Validar formalmente la sugerencia generada por la IA  
**Para** Dejar constancia de que un humano calificado revisó y aprobó la solución propuesta  

### Criterios de aceptación:
1. Dónde: Sección de análisis de IA en la vista detallada de la incidencia.
2. Acción: Botón "Validar". Disponible únicamente para Administradores o Gerentes.
3. Validación de estado: Solo se pueden validar análisis en estado `PENDING_VALIDATION`. Si se intenta validar en otro estado, se retorna HTTP 409 `INVALID_VALIDATION_STATE`.
4. Registro de auditoría: Se registra el usuario validador y la fecha/hora exacta de validación (`validated_by`, `validated_at`).
5. Éxito: Mensaje literal `'Respuesta de IA validada correctamente.'` y el estado del análisis pasa a `VALIDATED`.

**Estado:** COMPLETED

---

## HU_DN_07_112 — Rechazar una respuesta de IA
**Como** Administrador o Gerente  
**Quiero** Rechazar una respuesta generada por la IA que considere incorrecta o inaplicable  
**Para** Evitar que el equipo actúe basándose en una sugerencia no adecuada  

### Criterios de aceptación:
1. Dónde: Sección de análisis de IA en la vista detallada de la incidencia.
2. Acción: Botón "Rechazar" con opción de motivo opcional. Disponible únicamente para Administradores o Gerentes.
3. Validación de estado: No se puede rechazar una respuesta que ya fue rechazada (HTTP 409 `INVALID_VALIDATION_STATE`). Puede rechazarse una pendiente o una previamente validada si se detectó un error posterior.
4. Registro de auditoría: Se registra el usuario que rechazó y la fecha/hora exacta (`rejected_by`, `rejected_at`).
5. Éxito: Mensaje literal `'Respuesta de IA rechazada.'` y el estado pasa a `REJECTED`.

**Estado:** COMPLETED

---

## EP-13 — Métricas de IA, registro y valoración (v1)

| ID | Estado | Notas |
|---|---|---|
| HU_DN_08_118 | Implementado (backend v1) | Consultas METRICS_* en asistente sin Gemini; API de métricas y registro; valoración PUT |
| HU_DN_08_119+ | Diferido | Rollups diarios, exportación, purga programada |

## HU_DN_07_113 — Visualizar un aviso de validación humana al generarse una propuesta de IA
**Como** Desarrollador, Gerente o Administrador  
**Quiero** Ver claramente una advertencia de que la propuesta de IA no está validada por humanos  
**Para** Tomar precauciones y no aplicar cambios automáticamente sin la debida revisión técnica  

### Criterios de aceptación:
1. Dónde: Directamente bajo el encabezado y contenido del análisis de IA.
2. Aviso: Mensaje literal `'Esta propuesta de IA no ha sido validada. Requiere validación de un Administrador o Gerente antes de actuar.'` acompañado de icono de advertencia (`AlertTriangle`), visible mientras `requires_human_validation` sea `true`.
3. Estado validado: Cuando un Administrador o Gerente valida la respuesta, el aviso cambia a una nota informativa: `'Validada por {name} el {date}.'` acompañada de icono de confirmación (`CheckCircle`).
4. DA-08 Mutación Cero: Ni la propuesta ni su validación/rechazo mutan de ninguna forma la incidencia (`fixes`) ni las tareas de usuario (`story_tasks`). Las acciones del análisis tocan únicamente la tabla `ai_analyses`.

**Estado:** COMPLETED

---

## EP-14 — Notificaciones in-app (HU_DN_09_118 … 123)

| ID | Estado | Notas |
|---|---|---|
| HU_DN_09_118 | Implementado | Creación transaccional en 8 eventos; exclusión del actor; idempotencia `event_key` |
| HU_DN_09_119 | Implementado | `GET /api/v1/notifications` con cursor y filtro no leídas |
| HU_DN_09_120 | Implementado | `GET /api/v1/notifications/unread-count`, rate limit 120/min |
| HU_DN_09_121 | Implementado | `POST read` y `POST read-all` |
| HU_DN_09_122 | Implementado | `POST /{id}/open` con revalidación de acceso y ruta |
| HU_DN_09_123 | Implementado | `POST delete-all` con `confirm: true` |

**Decisiones PO (v1):** Sin notificación por resubmit/reschedule/resolución de issue; retención 180 días; marcar leída al navegar; issue sin gerente → log, issue se crea igual.

---

## EP-15 — Paleta de comandos (HU_DN_09_124 … 126)

| ID | Estado | Notas |
|---|---|---|
| HU_DN_09_124 | Implementado | Ctrl/Cmd+K, Escape, foco atrapado/restaurado |
| HU_DN_09_125 | Implementado | Búsqueda local normalizada, ARIA combobox, máx. 8 resultados |
| HU_DN_09_126 | Implementado | `GET /api/v1/commands` filtrado por rol y membresía |

## EP-16 — DevOps pipeline simulado (HU_DN_09_128)

| ID | Estado | Notas |
|---|---|---|
| HU_DN_09_128 | Implementado | Cuatro etapas, estados derivados al leer, distintivo Simulado, cooldown manual 300 s |

---

## EP-17 — Diseño a historias de usuario (DIS: HU_DN_10_134 … HU_DN_10_139)

| ID | Estado | Notas |
|---|---|---|
| HU_DN_10_134 | Implementado | Carga múltiple 1–8 PNG/JPG/WEBP (5 MB c/u, 30 MB total, ≤ 40 MP), firma binaria + Pillow, EXIF eliminado, anti-polyglot, miniaturas, almacenamiento privado + URLs firmadas HMAC |
| HU_DN_10_135 | Implementado | Análisis visual asíncrono (`BackgroundTasks` acotado), esquema `dis-analysis-v1`, reintento único, `NOT_A_UI`, DIS-10 reuso por SHA-256, DIS-11 detección de inyección visual, cuotas atómicas y registro fail-closed en `ai_interactions`; validación humana por Admin/Gerente |
| HU_DN_10_136 | Implementado | Generación textual `dis-draft-v1` desde análisis validado + contexto mínimo, trazabilidad `source_ref` / `inferido` / `NO_TRAZABLE`, Fibonacci (1,2,3,5,8,13), sin IDs del modelo (DIS-05), renderizador Markdown determinista (DIS-04), cuota propia |
| HU_DN_10_137 | Implementado | Edición con bloqueo optimista (`version`, 409 `VERSION_CONFLICT`), `original_content` inmutable, `story_draft_history`, criterios nuevos marcados `manual`, confirmación/descarte con RBAC y clonación de borradores confirmados |
| HU_DN_10_138 | Implementado | Sugerencia de épica/sprint (excluyendo sprints `CLOSED`) y detección de duplicados por proyecto vía `pg_trgm` (≥ 0,6 alerta; ≥ 0,9 bloquea hasta override explícito) sin modificar el backlog |
| HU_DN_10_139 | Implementado | Importación por lote (Admin/Gerente, PA-DIS-04) transaccional por historia, idempotente (`UNIQUE draft_id`), reutilizando casos de uso de backlog, numeración concurrente segura `HU_DN_{épica}_{secuencia}` y exportación Markdown de solo lectura |

---

## EP-18 — Asesor de marketing para campañas (MKT: HU_DN_11_140 … HU_DN_11_147)

| ID | Estado | Notas |
|---|---|---|
| HU_DN_11_140 | Implementado | Carga de 1–3 adjuntos (PNG/JPG/WEBP ≤ 5 MB, MP4/WEBM ≤ 25 MB y ≤ 60 s, total ≤ 50 MB), firma binaria + Pillow sin EXIF + anti-polyglot + 40 MP, brief 20–2000 chars con redacción automática de PII (MKT-11), checkbox obligatorio sin datos sensibles, almacenamiento privado + URLs firmadas HMAC |
| HU_DN_11_141 | Implementado | Listado exclusivo de funcionalidades terminadas (todas las tareas en `DONE`, ≥ 1 tarea) sin tareas/logs, vista previa exacta y confirmación de snapshot inmutable (≤ 10 historias, ≤ 12 000 chars) protegido con trigger PostgreSQL `BEFORE UPDATE` |
| HU_DN_11_142 | Implementado | Análisis visual de imagen y video (plan 1 fps máx. 30 fotogramas) bajo esquema `mkt-asset-v1`, redacción PII en texto visible, detección de prompt injection, reutilización por SHA-256 (MKT-13) y cuota diaria por usuario (15/día) |
| HU_DN_11_143 | Implementado | Generación bilingüe `es`/`en` (`mkt-suggestion-v1`) con mezcla de canales sumando 100%, sin montos monetarios ni fechas absolutas de calendario (MKT-10), KPIs sin metas inventadas, registro fail-closed en `ai_interactions` (`MARKETING_QUERY`) y cuota diaria (10/día) |
| HU_DN_11_144 | Implementado | Referencias públicas opcionales (máx. 3 URLs HTTPS verificadas anti-SSRF sin descargar medios externos MKT-01) construidas solo con tipo de producto/sector y fallback no bloqueante ante indisponibilidad |
| HU_DN_11_145 | Implementado | Validador determinista bilingüe de cumplimiento (`mkt-compliance-v1`, severidad HIGH/MEDIUM), reconocimiento obligatorio persistido por usuario/versión antes de habilitar la exportación Markdown determinista con cabecera de IA no verificada |
| HU_DN_11_146 | Implementado | Historial paginado (20/página) con filtros (autor, idioma, estado), eliminación RBAC (autor o Admin) con cascada en BD/disco y auditoría sin contenido (`marketing_query.deleted`), y purga de retención (90 días videos / 365 días consultas) |
| HU_DN_11_147 | Implementado | Notificación transaccional EP-14 `FEATURE_COMPLETED` al completar la última tarea de una historia (`ChangeStoryTaskStatusUseCase`), idempotente por día (`FEATURE_COMPLETED:{story_id}:{date}`), rollback atómico ante fallo (DN-14-01), enlace profundo `/proyectos/{p}/marketing?story={id}` y comando `CMD-PRJ-MARKETING` en paleta |
