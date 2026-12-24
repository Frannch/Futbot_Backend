"""Canales de descubrimiento y observación de partidos con el motor activo."""
import asyncio
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import joinedload

from app import models
from app.auth.jwt import decodificar_token_ws
from app.database import SessionLocal
from app.media import url_imagen_publica
from app.websoket.partido import crear_mensaje_partido
from motor.constantes import CANCHA_ALTO, CANCHA_ANCHO

router = APIRouter()
CODIGO_PARTIDO_NO_DISPONIBLE = 4404
_COLA_MAXIMA = 32
_partidos_activos: dict[int, Any] = {}
_espectadores: dict[int, set[asyncio.Queue[dict[str, Any]]]] = {}
_conexiones_listado: set[WebSocket] = set()
_lock_listado = asyncio.Lock()


def registrar_partido_activo(id_partido: int, runtime: Any) -> None:
    """Registra solo cuando la tarea del motor ya está empezando a ejecutarse."""
    _partidos_activos[id_partido] = runtime
    asyncio.create_task(
        _notificar_listado(
            {"tipo": "PARTIDO_DISPONIBLE", "id_partido": id_partido}
        )
    )


def quitar_partido_activo(id_partido: int) -> None:
    """Retira el partido del catálogo y avisa a los clientes conectados."""
    if _partidos_activos.pop(id_partido, None) is not None:
        asyncio.create_task(
            _notificar_listado(
                {"tipo": "PARTIDO_NO_DISPONIBLE", "id_partido": id_partido}
            )
        )


def publicar_estado(id_partido: int, mensaje: dict[str, Any]) -> None:
    """Distribuye un tick sin esperar por la conexión de ningún espectador."""
    for cola in tuple(_espectadores.get(id_partido, ())):
        if cola.full():
            try:
                cola.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            cola.put_nowait(mensaje)
        except asyncio.QueueFull:
            continue


def _nueva_cola(id_partido: int) -> asyncio.Queue[dict[str, Any]]:
    cola: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=_COLA_MAXIMA)
    _espectadores.setdefault(id_partido, set()).add(cola)
    return cola


def _quitar_cola(id_partido: int, cola: asyncio.Queue[dict[str, Any]]) -> None:
    suscriptores = _espectadores.get(id_partido)
    if suscriptores is None:
        return
    suscriptores.discard(cola)
    if not suscriptores:
        _espectadores.pop(id_partido, None)


def _mensaje_inicial(
    partido_db: models.Partido,
    runtime: Any,
    usuario_id: int,
) -> dict[str, Any]:
    titulares = {
        equipo: [
            jugador.id
            for jugador in runtime.estado.jugadores.values()
            if jugador.equipo == equipo
        ]
        for equipo in (0, 1)
    }
    return {
        "tipo": "PARTIDO_INICIAL",
        "id_partido": partido_db.id,
        "puede_dirigir": usuario_id
        in (partido_db.club1.owner_id, partido_db.club2.owner_id),
        "tick": runtime.estado.tick,
        "ticks_totales": runtime.estado.ticks_totales,
        "cancha": {
            "ancho": CANCHA_ANCHO,
            "alto": CANCHA_ALTO,
            "limites": {
                "x_min": 0,
                "x_max": CANCHA_ANCHO,
                "y_min": 0,
                "y_max": CANCHA_ALTO,
            },
        },
        "clubes": {
            "local": {
                "id": partido_db.club1.id,
                "nombre": partido_db.club1.name,
                "escudo": url_imagen_publica(partido_db.club1.photo),
            },
            "visitante": {
                "id": partido_db.club2.id,
                "nombre": partido_db.club2.name,
                "escudo": url_imagen_publica(partido_db.club2.photo),
            },
        },
        "formaciones": {
            "local": runtime.formaciones.get(0),
            "visitante": runtime.formaciones.get(1),
        },
        "alineaciones": {
            "local": {
                "titulares": titulares[0],
                "suplentes": list(runtime.suplentes.get(0, [])),
            },
            "visitante": {
                "titulares": titulares[1],
                "suplentes": list(runtime.suplentes.get(1, [])),
            },
        },
    }


def _resumen_partidos_activos() -> list[dict[str, Any]]:
    ids_activos = tuple(_partidos_activos)
    if not ids_activos:
        return []
    db = SessionLocal()
    try:
        partidos = (
            db.query(models.Partido)
            .options(
                joinedload(models.Partido.club1),
                joinedload(models.Partido.club2),
            )
            .filter(models.Partido.id.in_(ids_activos))
            .all()
        )
        return [
            {
                "id_partido": partido.id,
                "tipo": partido.tipo.value,
                "club_local": {"id": partido.club1.id, "nombre": partido.club1.name},
                "club_visitante": {
                    "id": partido.club2.id,
                    "nombre": partido.club2.name,
                },
                "marcador": [partido.goles_club1, partido.goles_club2],
            }
            for partido in partidos
        ]
    finally:
        db.close()


async def _notificar_listado(mensaje: dict[str, Any]) -> None:
    async with _lock_listado:
        for websocket in tuple(_conexiones_listado):
            try:
                await websocket.send_json(mensaje)
            except Exception:
                _conexiones_listado.discard(websocket)


async def _esperar_desconexion(websocket: WebSocket) -> None:
    while True:
        await websocket.receive_text()


async def _enviar_ticks(
    websocket: WebSocket,
    cola: asyncio.Queue[dict[str, Any]],
) -> None:
    while True:
        mensaje = await cola.get()
        await websocket.send_json(mensaje)
        if mensaje.get("tipo") == "PARTIDO_FINALIZADO":
            await websocket.close(code=status.WS_1000_NORMAL_CLOSURE)
            return


async def _cerrar_no_disponible(websocket: WebSocket, id_partido: int) -> None:
    await websocket.accept()
    await websocket.send_json(
        {
            "tipo": "ERROR_PARTIDO",
            "codigo": 404,
            "id_partido": id_partido,
            "mensaje": "Partido finalizado o no disponible.",
        }
    )
    await websocket.close(
        code=CODIGO_PARTIDO_NO_DISPONIBLE,
        reason="Partido finalizado o no disponible",
    )


@router.websocket("/websocket/partidos-en-vivo")
async def websocket_partidos_en_vivo(
    websocket: WebSocket,
    token: str | None = Query(None),
):
    if not token or not decodificar_token_ws(token):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    async with _lock_listado:
        _conexiones_listado.add(websocket)
    try:
        await websocket.send_json(
            {
                "tipo": "PARTIDOS_EN_VIVO",
                "partidos": _resumen_partidos_activos(),
            }
        )
        await _esperar_desconexion(websocket)
    except WebSocketDisconnect:
        pass
    except asyncio.CancelledError:
        pass
    finally:
        async with _lock_listado:
            _conexiones_listado.discard(websocket)


@router.websocket("/websocket/partidos/{id_partido}")
async def websocket_espectador_partido(
    websocket: WebSocket,
    id_partido: int,
    token: str | None = Query(None),
):
    payload = decodificar_token_ws(token) if token else None
    if not payload:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    runtime = _partidos_activos.get(id_partido)
    if runtime is None:
        await _cerrar_no_disponible(websocket, id_partido)
        return

    db = SessionLocal()
    cola = None
    tareas: set[asyncio.Task] = set()
    try:
        partido_db = (
            db.query(models.Partido)
            .options(
                joinedload(models.Partido.club1),
                joinedload(models.Partido.club2),
            )
            .filter(models.Partido.id == id_partido)
            .first()
        )
        if partido_db is None or _partidos_activos.get(id_partido) is not runtime:
            await _cerrar_no_disponible(websocket, id_partido)
            return

        await websocket.accept()
        cola = _nueva_cola(id_partido)
        mensaje_inicial = _mensaje_inicial(
            partido_db,
            runtime,
            usuario_id=payload["user_id"],
        )
        estado_actual = crear_mensaje_partido(runtime, "PARTIDO_ESTADO")
        await websocket.send_json(mensaje_inicial)
        await websocket.send_json(estado_actual)
        tareas = {
            asyncio.create_task(_enviar_ticks(websocket, cola)),
            asyncio.create_task(_esperar_desconexion(websocket)),
        }
        _, pendientes = await asyncio.wait(
            tareas,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for tarea in pendientes:
            tarea.cancel()
        if pendientes:
            await asyncio.gather(*pendientes, return_exceptions=True)
    except WebSocketDisconnect:
        pass
    finally:
        db.close()
        if cola is not None:
            _quitar_cola(id_partido, cola)
        for tarea in tareas:
            if not tarea.done():
                tarea.cancel()
        if tareas:
            await asyncio.gather(*tareas, return_exceptions=True)
