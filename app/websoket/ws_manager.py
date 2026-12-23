import asyncio
from typing import Dict
from fastapi import WebSocket


class ConnectionManager:

    def __init__(self):
        self.active_connections: Dict[int, WebSocket] = {}
        self.active_match_connections: Dict[int, WebSocket] = {}
        self.active_league_connections: dict[int | None, set[WebSocket]] = {}
        self.league_connections_lock = asyncio.Lock()

    async def connect(self, user_id: int, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[user_id] = websocket

    def disconnect(self, user_id: int):
        if user_id in self.active_connections:
            del self.active_connections[user_id]

    async def connect_active_matches(self, user_id: int, websocket: WebSocket):
        await websocket.accept()
        self.active_match_connections[user_id] = websocket

    def disconnect_active_matches(self, user_id: int, websocket: WebSocket | None = None):
        if websocket is None or self.active_match_connections.get(user_id) is websocket:
            self.active_match_connections.pop(user_id, None)

    async def send_active_matches(self, user_id: int, message: list[dict]) -> bool:
        websocket = self.active_match_connections.get(user_id)
        if websocket is None:
            return False
        try:
            await websocket.send_json(message)
            return True
        except Exception:
            self.disconnect_active_matches(user_id, websocket)
            return False

    async def send_personal_message(self, message: dict, user_id: int) -> bool:
        """Envía un mensaje JSON a un usuario específico si está conectado."""
        if user_id in self.active_connections:
            websocket = self.active_connections[user_id]
            await websocket.send_json(message)
            return True
        return False

    async def connect_leagues(self, websocket: WebSocket, liga_id: int | None = None):
        await websocket.accept()
        async with self.league_connections_lock:
            if liga_id not in self.active_league_connections:
                self.active_league_connections[liga_id] = set()
            self.active_league_connections[liga_id].add(websocket)

    def disconnect_leagues(self, websocket: WebSocket, liga_id: int | None = None):
        if liga_id in self.active_league_connections:
            self.active_league_connections[liga_id].discard(websocket)
            if not self.active_league_connections[liga_id]:
                del self.active_league_connections[liga_id]

    async def broadcast_leagues(self, message: dict, liga_id: int | None = None):
        async with self.league_connections_lock:
            sockets = self.active_league_connections.get(liga_id, set())
            for websocket in tuple(sockets):
                try:
                    await websocket.send_json(message)
                except Exception:
                    self.disconnect_leagues(websocket, liga_id)


class CanalLigas:
    def __init__(self):
        self.conexiones: set[WebSocket] = set()

    async def conectar(self, websocket: WebSocket):
        await websocket.connect()
        self.conexiones.add(websocket)
        
    def desconectar(self):
        self.conexiones.discard()

    async def difundir(self, mensaje: dict):
        # lo convertimos en lista para poder sacar elementos del set mientras lo recorremos (limitaciones del lenguaje)
        for ws in list(self.conexiones):
            try:
                await ws.send_json(mensaje)
            except Exception:
                self.desconectar(ws)

canal_ligas = CanalLigas()

manager = ConnectionManager()