from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from app.auth.jwt import decodificar_token_ws
from app.crud.liga import (
    count_spots,
    get_league_by_id,
    get_pending_leagues,
    liga_a_dict,
    obtener_clubes_serializados_por_liga,
)
from app.database import SessionLocal
from app.websoket.ws_manager import manager


router = APIRouter()

# None = pantalla de explorar ligas (las salas con id son los lobbys)
SALA_LISTADO = None
TAMANIO_PAGINA = 20

@router.websocket("/ws/ligas")
async def websocket_ligas(websocket: WebSocket, token: str | None = Query(None)):
    if not token or not decodificar_token_ws(token):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await manager.connect_leagues(websocket, SALA_LISTADO)
    try:
        db = SessionLocal()
        try:
            filas = get_pending_leagues(db, skip=0, limit= TAMANIO_PAGINA)
            ligas = [liga_a_dict(liga, cupos) for liga, cupos in filas]
        finally:
            db.close()
        await websocket.send_json({"tipo": "listado", "ligas": ligas})

        # el cliente no manda nada, esto es solo para saber cuando se va
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect_leagues(websocket, SALA_LISTADO)


@router.websocket("/ws/ligas/{id_liga}")
async def websocket_lobby_liga(
    websocket: WebSocket,
    id_liga: int,
    token: str | None = Query(None),
):
    if not token or not decodificar_token_ws(token):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    db = SessionLocal()
    conectado = False
    try:
        # Validar antes de aceptar/registrar la conexión para no dejar salas vacías.
        if get_league_by_id(db, id_liga) is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        await manager.connect_leagues(websocket, liga_id=id_liga)
        conectado = True

        liga = get_league_by_id(db, id_liga)
        if liga is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        cupos = count_spots(db, id_liga)
        snapshot = {
            "tipo": "snapshot_liga",
            "id_liga": id_liga,
            "cupos_ocupados": cupos,
            "liga": liga_a_dict(liga, cupos),
            "lista_liga": obtener_clubes_serializados_por_liga(db, id_liga),
        }
        await websocket.send_json(snapshot)

        while True:
            # El canal es solo de lectura: recibir texto mantiene viva la conexión,
            # pero no se interpretan ni ejecutan instrucciones del cliente.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        db.close()
        if conectado:
            manager.disconnect_leagues(websocket, liga_id=id_liga)


# llamarlos despues del commit

async def emitir_liga_creada(db, liga):
    cupos = count_spots(db, liga.id)
    await manager.broadcast_leagues(
        {"tipo": "evento_liga_creada", "liga": liga_a_dict(liga, cupos)},
        SALA_LISTADO,
    )


async def emitir_clubes_liga(db, id_liga: int) -> None:
    """Publica el snapshot actualizado a los clientes del lobby de una liga."""
    liga = get_league_by_id(db, id_liga)
    if liga is None:
        return

    cupos = count_spots(db, id_liga)
    await manager.broadcast_leagues(
        {
            "tipo": "snapshot_liga",
            "id_liga": id_liga,
            "cupos_ocupados": cupos,
            "liga": liga_a_dict(liga, cupos),
            "lista_liga": obtener_clubes_serializados_por_liga(db, id_liga),
        },
        liga_id=id_liga,
    )


async def emitir_liga_no_disponible(id_liga: int, motivo: str):
    # motivo: completa, iniciada o eliminada
    await manager.broadcast_leagues(
        {"tipo": "evento_liga_no_disponible", "id_liga": id_liga, "motivo": motivo},
        SALA_LISTADO,
    )


async def emitir_cambio_ocupacion(db, id_liga: int, por_abandono: bool = False):
    liga = get_league_by_id(db, id_liga)
    if liga is None:
        await emitir_liga_no_disponible(id_liga, "eliminada")
        return
    if liga.estado != "espera":
        return

    cupos = count_spots(db, id_liga)

    if por_abandono and cupos == liga.cantidad_equipos - 1:
        # Si vuelve a tener cupo, refrescar la fila con el snapshot completo.
        await manager.broadcast_leagues(
            {"tipo": "evento_liga_creada", "liga": liga_a_dict(liga, cupos)},
            SALA_LISTADO,
        )
    else:
        await manager.broadcast_leagues(
            {"tipo": "evento_liga_actualizada", "id_liga": id_liga, "cupos_ocupados": cupos},
            SALA_LISTADO,
        )
