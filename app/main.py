from pathlib import Path

from app import models
from app.database import Base, engine
from app.routers import comportamiento, jugadores, user, club, amistosos , liga, lista_amistosos, partidos, perfil
from app.websoket.amistosos import router as amistosos_ws_router
from app.websoket.ligas import router as ligas_ws_router
from app.websoket.ws_ligas import router as listado_ligas_ws_router
from app.websoket.espectadores import router as espectadores_ws_router
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

#comentar la linea de abajo para que la bd no se borre cada vez que se levanta el back
#Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)

app = FastAPI(title="API Principal")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

app.add_middleware(
    CORSMiddleware,
        allow_origins=["http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
)

app.include_router(user.router)
app.include_router(jugadores.router)
app.include_router(club.router)
app.include_router(comportamiento.router)
app.include_router(amistosos.router)
app.include_router(amistosos_ws_router)
app.include_router(ligas_ws_router)
app.include_router(lista_amistosos.router)
app.include_router(ligas_ws_router)
app.include_router(listado_ligas_ws_router)
app.include_router(espectadores_ws_router)

app.include_router(liga.router)
app.include_router(partidos.router)
app.include_router(perfil.router)



@app.get("/")
def root():
    return {"mensaje": "Backend operativo"}