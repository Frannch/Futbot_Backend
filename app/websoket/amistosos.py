from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status, Query
from app.database import SessionLocal
from app.websoket.ws_manager import manager
from app.auth.jwt import decodificar_token_ws
from app.websoket.partidos_activos import listar_partidos_activos_usuario

router = APIRouter()

@router.websocket("/ws/{user_id:int}")
async def websocket_endpoint(
    websocket: WebSocket, 
    user_id: int, 
    token: str = Query(...)
):
    payload = decodificar_token_ws(token)

    if not payload or payload.get("user_id") != user_id:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await manager.connect(user_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(user_id)


@router.websocket("/ws/mis-partidos-activos")
async def websocket_partidos_activos(
    websocket: WebSocket,
    token: str = Query(...),
):
    payload = decodificar_token_ws(token)
    if not payload:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user_id = payload["user_id"]
    await manager.connect_active_matches(user_id, websocket)
    db = SessionLocal()
    try:
        await websocket.send_json(listar_partidos_activos_usuario(db, user_id))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect_active_matches(user_id, websocket)
        db.close()