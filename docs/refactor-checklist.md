# Checklist de refactor del backend

Plan incremental para llegar a la estructura objetivo sin cambiar el
comportamiento del API ni perder cobertura durante los movimientos. Completar
las etapas en orden; migrar un dominio por vez y conservar compatibilidad hasta
que no queden consumidores de los imports antiguos.

## Reglas de seguridad del refactor

- [ ] Trabajar en una rama dedicada y empezar con el árbol de trabajo limpio.
- [ ] Antes de cada etapa, registrar el commit de referencia y ejecutar la suite
  completa.
- [ ] No combinar reorganización con cambios funcionales del contrato salvo que
  se documenten y prueben por separado.
- [ ] Antes de mover un módulo, buscar todos sus imports y usos en `app/`,
  `motor/` y `tests/`.
- [ ] Mantener adaptadores de compatibilidad en los módulos antiguos mientras
  existan imports que dependan de ellos.
- [ ] No borrar adaptadores ni archivos antiguos hasta migrar todos los imports
  y pasar las pruebas relevantes.
- [ ] Después de cada movimiento, ejecutar primero las pruebas del dominio
  afectado y luego la suite completa.
- [ ] Hacer un commit pequeño al cerrar cada etapa; no acumular una migración
  grande sin un punto de retorno.

## Etapa 0 — Inventario y línea base

- [ ] Crear una rama para el refactor.
- [ ] Ejecutar `python -m pytest --cov=app` y guardar el resultado como línea
  base.
- [ ] Inventariar rutas REST, métodos, autenticación, códigos HTTP y formas de
  respuesta.
- [ ] Inventariar rutas WebSocket, autenticación, tipos de eventos, orden de
  mensajes iniciales y payloads.
- [ ] Registrar el esquema actual de SQLite, ubicación de `usuarios.db` y las
  variables disponibles en `.env.example`.
- [ ] Localizar todos los imports de `app.models`, `app.schemas`,
  `app.database`, `app.auth.jwt`, `app.crud`, `app.routers` y
  `app.websoket`.
- [ ] Identificar efectos laterales actuales: commits, envío de emails,
  publicación de eventos, escritura de archivos y tareas de ligas/partidos.
- [ ] Confirmar que existe una prueba para cada flujo crítico antes de mover su
  implementación; agregar la prueba faltante sin cambiar el comportamiento.
- [ ] Definir qué cambios de contrato son explícitos y separarlos de los cambios
  puramente estructurales.

**Cierre de etapa:** línea base reproducible y lista de rutas, eventos,
dependencias y efectos laterales disponible para comparar durante el refactor.

## Etapa 1 — Infraestructura transversal (`app/core`)

- [ ] Crear `app/core/` y su `__init__.py`.
- [ ] Añadir `config.py` con `pydantic-settings` para DB, JWT, CORS, email, URLs
  y directorio de uploads.
- [ ] Mantener en `.env.example` todos los nombres actuales de variables y
  documentar los nuevos valores requeridos.
- [ ] Añadir `database.py` y mover allí `Base`, `engine`, `SessionLocal` y
  `get_db`; crear el engine usando `settings.DATABASE_URL`.
- [ ] Conservar temporalmente `app/database.py` como re-export de
  `app.core.database`.
- [ ] Añadir `security.py` para hash, verificación y creación/decodificación de
  tokens, sin `Depends` de FastAPI.
- [ ] Mantener temporalmente `app/auth/jwt.py` como adaptador: dependencias
  HTTP en `api/deps.py`, primitivas de token en `core/security.py`.
- [ ] Configurar explícitamente la clave JWT fuera del código. Documentar que
  cambiar la clave invalida los tokens emitidos con la clave anterior.
- [ ] Añadir `time.py` con `utc_now_naive()` y migrar timestamps de forma
  uniforme, conservando la semántica actual de SQLite.
- [ ] Añadir `storage.py` para validación, persistencia y normalización de rutas
  de imágenes; mover `app/media.py` y la escritura desde `routers/club.py`.
- [ ] Añadir excepciones de dominio en `exceptions.py`; traducirlas a HTTP en un
  handler central sin alterar códigos ni payloads observados.
- [ ] Probar carga de configuración, conexiones DB, hash/tokens, fechas,
  almacenamiento y handlers.

**Cierre de etapa:** las rutas actuales siguen levantando y las pruebas
existentes pasan usando la nueva infraestructura a través de adaptadores.

## Etapa 2 — Modelos (`app/models`)

> `app/models.py` ocupa el mismo nombre que el paquete `app/models/`. Hay que
> renombrar el módulo existente antes de crear el directorio; no intentar
> mantener ambos nombres simultáneamente en Windows.

- [ ] Mover el contenido de `app/models.py` al paquete `app/models/`, separando
  enums compartidos y modelos por dominio según el árbol objetivo.
- [ ] Asegurar que `app/models/__init__.py` importe y re-exporte todos los
  modelos antes de `Base.metadata.create_all()`.
- [ ] Conservar `from app import models` y `from app.models import ...` mediante
  re-exports compatibles.
- [ ] Revisar relaciones ORM, `ForeignKey`, nombres de tablas, constraints,
  cascadas, índices y enums: no cambiar nombres ni restricciones como parte de
  esta etapa.
- [ ] Verificar que todos los modelos están registrados en `Base.metadata`.
- [ ] Probar creación de esquema en DB nueva y lectura/escritura sobre una copia
  de una DB existente.
- [ ] No borrar ni regenerar la DB local para validar la migración.

**Cierre de etapa:** tablas y comportamiento ORM equivalentes; los módulos
antiguos siguen importando sin cambios para sus consumidores.

## Etapa 3 — Esquemas Pydantic (`app/schemas`)

> `app/schemas.py` también colisiona con el nuevo directorio `app/schemas/`.
> Renombrarlo primero y dejar un paquete que preserve los imports públicos.

- [ ] Mover los esquemas por dominio a los módulos propuestos.
- [ ] Añadir `app/schemas/__init__.py` que re-exporte las clases usadas desde
  `app.schemas`.
- [ ] Corregir la doble definición de `comportamientoresponse` sin cambiar el
  payload público accidentalmente: identificar primero cuál definición usa
  cada endpoint y escribir pruebas de contrato.
- [ ] Unificar `ConvocadoItem` y `DetalleConvocatoria*` solo después de comparar
  requests/responses de amistosos y ligas; conservar tipos/campos cuando tengan
  significados distintos.
- [ ] Comparar OpenAPI antes/después: rutas, aliases, campos requeridos,
  nulabilidad, defaults y códigos de respuesta.
- [ ] Mantener un adaptador `app/schemas.py` únicamente si la compatibilidad de
  imports puede preservarse sin conflicto con el paquete; de lo contrario, usar
  `app/schemas/__init__.py` como punto de compatibilidad.

**Cierre de etapa:** JSON y OpenAPI sin cambios no intencionales; tests de
serialización y validación pasan.

## Etapa 4 — Repositorios de datos

- [ ] Crear `app/repositories/`.
- [ ] Migrar las consultas de `app/crud/club.py` a `club_repo.py`.
- [ ] Migrar consultas de `app/crud/amistosos.py` a `amistoso_repo.py`.
- [ ] Migrar consultas de `app/crud/comportamientos.py` a
  `comportamiento_repo.py`; ubicar defaults conforme a su responsabilidad de
  negocio.
- [ ] Migrar consultas de `app/crud/liga.py` a `liga_repo.py`.
- [ ] Añadir repositorios de usuario, jugador y partido.
- [ ] Mantener repositorios limitados a persistencia/consultas: sin
  `HTTPException`, envío de email, WebSockets ni reglas de negocio.
- [ ] Definir explícitamente quién controla cada transacción. Evitar commits
  ocultos en repositorios; el caso de uso debe delimitar commit/rollback.
- [ ] Mantener adaptadores temporales en `app/crud/` y migrar imports dominio
  por dominio.
- [ ] Probar queries, filtros, ordenamientos, eager loading y límites/paginación.

**Cierre de etapa:** routers y lógica anterior funcionan usando los repositorios;
ninguna consulta cambió de semántica inadvertidamente.

## Etapa 5 — Servicios y reglas de negocio

- [ ] Crear `app/services/` y mover un dominio a la vez.
- [ ] Migrar autenticación y usuario: registro, login, verificación, recuperación,
  cooldown y confirmación de cambios.
- [ ] Migrar clubes, jugadores y comportamientos: conservar validaciones,
  defaults y reglas de bloqueo.
- [ ] Extraer la validación de convocatorias compartida por amistosos y ligas;
  mantener los requisitos actuales de titulares, suplentes, pertenencia y
  comportamientos.
- [ ] Migrar amistosos: solicitar, listar pendientes, aceptar y rechazar;
  preservar expiraciones, notificaciones y creación del partido.
- [ ] Migrar ligas: crear, unirse, abandonar, cancelar, iniciar, lobby y
  alineaciones; preservar concurrencia y emisión de eventos.
- [ ] Migrar fixtures y tablas a funciones testeables independientes cuando
  corresponda; preservar reglas de desempate, puntos y orden.
- [ ] Extraer de `app/routers/partidos.py` los casos de uso de sustituciones y
  cambios de comportamiento.
- [ ] Hacer que los servicios lancen errores de dominio, no HTTP; traducirlos en
  la capa API.
- [ ] Mantener tareas externas como puertos/integraciones explícitas; no enviar
  emails ni publicar WebSockets desde los repositorios.
- [ ] Conservar temporalmente los routers y CRUD como adaptadores; no reescribir
  todos los endpoints en una sola etapa.

**Cierre por dominio:** pruebas unitarias del servicio y pruebas de integración
del endpoint pasan, incluyendo errores, límites y efectos laterales.

## Etapa 6 — Runtime de partidos y ligas

- [ ] Crear `app/runtime/` sin cambiar todavía el protocolo WebSocket.
- [ ] Mover el estado en memoria y `Sustitucion` a `runtime/models.py`.
- [ ] Centralizar registro, ciclo de vida, tareas y locks en `registry.py`.
- [ ] Mover formaciones y fábrica/adaptadores a `formations.py` y `factory.py`.
- [ ] Separar persistencia de resultados y definición por penales.
- [ ] Mover el loop tick a tick, pausas, aplicación de sustituciones y
  finalización a `match_runner.py`.
- [ ] Migrar `app/ejecutor_liga.py` a `league_scheduler.py`; conservar orden de
  jornadas, descansos, cancelación y prevención de tareas duplicadas.
- [ ] Mover debounce/actualización de fixture a `league_updater.py`.
- [ ] El runtime no debe importar FastAPI, routers ni módulos de WebSocket.
- [ ] Introducir una interfaz/evento inyectable hacia realtime antes de retirar
  imports actuales; mantener temporalmente el adaptador viejo.
- [ ] Ejecutar tests de ciclo, fábrica, pausas, penales, persistencia y scheduler.

**Cierre de etapa:** los partidos siguen ejecutándose igual con los publishers
actuales conectados mediante un adaptador explícito.

## Etapa 7 — Notificaciones

- [ ] Crear `app/notifications/`.
- [ ] Mover envío SMTP a `mailer.py`, usando configuración centralizada.
- [ ] Mover asuntos y cuerpos a `templates.py`.
- [ ] Mantener envío asíncrono/background y el comportamiento neutral de las
  respuestas de recuperación.
- [ ] Probar que los emails conservan enlaces, expiración y destinatarios; probar
  fallas SMTP sin ocultar errores en logs.
- [ ] Migrar servicios a la nueva interfaz y conservar adaptadores solo mientras
  haya imports antiguos.

## Etapa 8 — Realtime/WebSockets

- [ ] Crear `app/realtime/` para transporte/publicación, sin ejecutar reglas de
  juego ni queries de negocio dentro del manager.
- [ ] Migrar `ws_manager.py` a `manager.py`.
- [ ] Mover la serialización de partido/liga a `serializers.py`.
- [ ] Definir `event_bus.py` o una interfaz liviana para que runtime publique
  eventos sin importar WebSockets.
- [ ] Migrar publishers de partidos y ligas; mantener nombres, orden y forma de
  todos los mensajes existentes.
- [ ] Migrar rutas de `app/websoket/` a `realtime/routes/`.
- [ ] Mantener aliases o adaptadores de `app.websoket` mientras pruebas y módulos
  externos todavía los importen.
- [ ] Probar conexión, autenticación, reconexión, snapshot inicial, ticks,
  pausas, partido no disponible, desconexión y limpieza de suscripciones.
- [ ] Comparar payloads de antes/después mediante pruebas de contrato.

**Cierre de etapa:** los mismos eventos llegan a los mismos consumidores y el
runtime no depende del transporte.

## Etapa 9 — API y fábrica de aplicación

- [ ] Convertir `app/main.py` en `create_app()` sin efectos destructivos al
  importar módulos.
- [ ] Registrar CORS, static, lifespan y handlers en la factory.
- [ ] Crear `app/api/router.py` como punto único de registro REST y WebSocket.
- [ ] Centralizar dependencias en `app/api/deps.py`: `get_db`,
  `get_user_jwt` y `get_current_club`.
- [ ] Migrar routers por dominio a `app/api/routers/`; mantener rutas, métodos,
  auth, status codes y contratos.
- [ ] Fusionar los routers de amistosos solo después de tener pruebas que
  cubran ambas rutas actuales.
- [ ] Inyectar dependencias de servicio/repositorio en routers; los routers solo
  parsean, autentican, llaman al caso de uso y transforman la respuesta.
- [ ] Probar `create_app()` con DB de test, overrides, archivos estáticos, CORS y
  todos los routers registrados.

## Etapa 10 — Tests y cierre

- [ ] Reorganizar `tests/` en `unit/`, `integration/` y `e2e/` después de
  estabilizar imports y comportamiento.
- [ ] Mover tests de motor a `tests/unit/motor/`.
- [ ] Añadir pruebas unitarias de servicios y repositorios en sus carpetas.
- [ ] Mover pruebas REST a `tests/integration/api/` y WebSocket/runtime a
  `tests/integration/ws/`.
- [ ] Renombrar `tests/user_test.py` a `test_user.py` y confirmar que pytest la
  descubre.
- [ ] Conservar fixtures compartidas en `tests/conftest.py`; usar factories y
  DB aislada en memoria donde corresponda.
- [ ] Añadir E2E solo para flujos de mayor riesgo (por ejemplo, liga completa y
  penales), no como sustituto de pruebas unitarias.
- [ ] Ejecutar suite completa, cobertura, chequeo de tipos/lint configurados y
  comparar con la línea base.
- [ ] Revisar `git diff --find-renames` para confirmar que los movimientos no
  eliminaron lógica.
- [ ] Buscar imports antiguos (`app.crud`, `app.websoket`, `app.auth.jwt`,
  `app.database`, `app.schemas`, `app.models`) y comprobar que no quedan
  consumidores fuera de adaptadores deliberados.
- [ ] Retirar adaptadores antiguos solo en un cambio separado, cuando no haya
  consumidores y las pruebas completas sigan pasando.
- [ ] Actualizar README, contratos API, comandos de ejecución y estructura de
  carpetas final.

## Mapa de migración de módulos existentes

| Origen actual | Destino principal | Nota para no perder comportamiento |
| --- | --- | --- |
| `app/main.py` | `app/main.py` + `app/api/router.py` | Introducir `create_app()` y conservar CORS, static y todos los routers. |
| `app/database.py` | `app/core/database.py` | Re-export temporal; conservar URL/semántica de SQLite. |
| `app/auth/jwt.py` | `app/core/security.py` + `app/api/deps.py` | Separar tokens/hash de `Depends`; mantener formatos y expiraciones. |
| `app/media.py` y escritura en `app/routers/club.py` | `app/core/storage.py` | Conservar nombres/rutas públicas y servir imágenes existentes. |
| `app/models.py` | `app/models/*.py` | Mantener tabla, columnas, relaciones y exports. |
| `app/schemas.py` | `app/schemas/*.py` | Mantener JSON/OpenAPI; corregir duplicados con pruebas. |
| `app/crud/*.py` | `app/repositories/*_repo.py` + `app/services/*` | Separar consultas de reglas y transacciones. |
| `app/routers/user.py`, `perfil.py` | `app/api/routers/auth.py`, `users.py` | Preservar rutas, redirects, tokens y políticas de privacidad. |
| Routers restantes | `app/api/routers/*.py` | Migrar dominio por dominio y no cambiar paths. |
| `app/websoket/*.py` | `app/realtime/**` + `app/runtime/**` | Separar transporte del motor; preservar protocolo de eventos. |
| `app/ejecutor_liga.py` | `app/runtime/league_scheduler.py` | Preservar descansos, cancelación y deduplicación de tareas. |
| `motor/*.py` | `motor/*.py` | Mantener motor aislado de FastAPI/SQLAlchemy; mover helpers privados con tests. |
| `tests/test_*.py` | `tests/unit/` e `integration/` | Reorganizar al final y verificar descubrimiento de pytest. |

## Registro de avance

- Etapa actual: **0 — Inventario y línea base**
- Última etapa cerrada:
- Commit de referencia:
- Suite completa ejecutada:
- Observaciones / desviaciones aprobadas:
