"""
Tests con mocks (sin DB): un test por cada HTTPException del código + el camino feliz.

    pytest -v
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import models
from app.auth.jwt import get_user_jwt
from app.database import get_db
from app.routers import lista_amistosos as router_mod

BASE = "/api/amistosos/solicitudes"
ID = 5


class Obj:
    """Objeto simple: guarda los kwargs como atributos."""
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

@pytest.fixture()
def env(monkeypatch):
    db = MagicMock(name="db")
    db.added = []
    db.add.side_effect = db.added.append

    def _flush():
        # asigna ids autoincrementales (1, 2, 3...) a lo agregado que aún no tiene
        for pos, o in enumerate(db.added, start=1):
            if getattr(o, "id", None) is None:
                o.id = pos
    db.flush.side_effect = _flush

    club_rival = Obj(id=2, name="Rival FC", owner_id=20)      # usuario autenticado
    club_retador = Obj(id=1, name="Retador FC", owner_id=10)

    ids_rival = [200 + i for i in range(6)]
    jugadores = [models.Jugador(id=i, name=f"j{i}", speed=50, strength=50, power=50,
                                agility=50, control=50, club_id=2) for i in ids_rival]
    comps = [models.Comportamiento(id=n + 1, nombre=nom, codigo_python="pass", club_id=2)
             for n, nom in enumerate(["agresivo", "defensivo", "equilibrado"])]

    conv_retador = Obj(
        formacion_tactica=1,
        jugadores_convocados=[
            Obj(jugador_id=100 + i,
                rol=models.RolConvocadoEnum.TITULAR if i < 3 else models.RolConvocadoEnum.SUPLENTE,
                comportamiento=Obj(nombre="x") if i < 3 else None)
            for i in range(6)
        ],
    )
    peticion = Obj(
        id=ID, id_club_retador=1, id_club_rival=2,
        estado=models.EstadoSolicitudEnum.PENDIENTE,
        convocatorias=[conv_retador], club_retador=club_retador, club_rival=club_rival,
    )

    env = Obj(
        db=db, peticion=peticion, ids=ids_rival,
        get_club=MagicMock(return_value=club_rival),
        comprobar=MagicMock(return_value=peticion),
        expirada=MagicMock(return_value=False),
        obt_jug=MagicMock(side_effect=lambda _d, _c, ids_: [j for j in jugadores if j.id in ids_]),
        obt_comp=MagicMock(side_effect=lambda _d, _c, nombres: [c for c in comps if c.nombre in nombres]),
        manager=Obj(send_personal_message=AsyncMock()),
        crear=MagicMock(return_value=object()),
        lanzar=MagicMock(),
    )
    monkeypatch.setattr(router_mod, "get_club_by_owner", env.get_club)
    monkeypatch.setattr(router_mod, "comprobar_rival", env.comprobar)
    monkeypatch.setattr(router_mod, "esta_expirada", env.expirada)
    monkeypatch.setattr(router_mod, "obtener_jugadores", env.obt_jug)
    monkeypatch.setattr(router_mod, "obtener_comportamiento", env.obt_comp)
    monkeypatch.setattr(router_mod, "manager", env.manager)
    monkeypatch.setattr(router_mod, "crear_partido_amistoso", env.crear)
    monkeypatch.setattr(router_mod, "lanzar_partido_amistoso", env.lanzar)

    app = FastAPI()
    app.include_router(router_mod.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_user_jwt] = lambda: Obj(id=20)

    env.client = TestClient(app, raise_server_exceptions=False)
    return env


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def tit(jid, comp="agresivo"):
    return {"id_jugador": jid, "rol": "titular", "comportamiento": comp}


def sup(jid):
    return {"id_jugador": jid, "rol": "suplente"}


def convocados_ok(env):
    j = env.ids
    return [tit(j[0], "agresivo"), tit(j[1], "defensivo"), tit(j[2], "equilibrado"),
            sup(j[3]), sup(j[4]), sup(j[5])]


def aceptar(env, convocados=None, formacion=2):
    body = {"formacion_tactica": formacion,
            "jugadores_convocados": convocados if convocados is not None else convocados_ok(env)}
    return env.client.post(f"{BASE}/{ID}/aceptar", json=body)


def rechazar(env):
    return env.client.post(f"{BASE}/{ID}/rechazar")


def assert_fallo_limpio(env):
    """Tras un error: rollback, sin commit, sin partido creado ni lanzado."""
    env.db.rollback.assert_called()
    env.db.commit.assert_not_called()
    assert not [o for o in env.db.added if isinstance(o, models.Partido)]
    env.crear.assert_not_called()
    env.lanzar.assert_not_called()


# ======================================================================
# RECHAZAR
# ======================================================================


def test_rechazar_ok(env):
    # Acepta argumentos nombrados como user_id, aunque aquí solo comprobamos el commit.
    async def assert_notificado_despues_del_commit(_message, *, user_id):
        env.db.commit.assert_called_once()
        assert user_id == 10

    env.manager.send_personal_message.side_effect = assert_notificado_despues_del_commit
    r = rechazar(env)
    assert r.status_code == 200
    assert r.json()["mensaje"] == "Se rechazo con exito"
    assert env.peticion.estado == models.EstadoSolicitudEnum.RECHAZADO
    env.db.commit.assert_called_once()
    env.manager.send_personal_message.assert_awaited_once_with(
        {
            "action": "SOLICITUD_RECHAZADA",
            "data": {
                "id_solicitud": ID,
                "id_club_rival": 2,
                "nombre_club_rival": "Rival FC",
            },
            "evento": "desafio_rechazado",
            "mensaje": "El club rival rechazó tu desafío.",
        },
        user_id=10,
    )


def test_rechazar_404_usuario_sin_club(env):
    env.get_club.return_value = None
    assert rechazar(env).status_code == 404
    env.db.commit.assert_not_called()


def test_rechazar_400_no_es_el_rival_o_no_esta_pendiente(env):
    env.comprobar.return_value = None
    assert rechazar(env).status_code == 400
    env.db.commit.assert_not_called()
    env.manager.send_personal_message.assert_not_called()


def test_rechazar_400_solicitud_expirada(env):
    env.expirada.return_value = True
    assert rechazar(env).status_code == 400
    assert env.peticion.estado == models.EstadoSolicitudEnum.PENDIENTE
    env.db.commit.assert_not_called()


def test_rechazar_500_error_inesperado(env):
    env.get_club.side_effect = RuntimeError("secreto interno")
    r = rechazar(env)
    assert r.status_code == 500
    assert "secreto" not in r.text
    env.db.rollback.assert_called()


# ======================================================================
# ACEPTAR
# ======================================================================


def test_aceptar_ok(env):
    async def assert_notificado_despues_del_commit(_message, *, user_id):
        env.db.commit.assert_called_once()
        assert user_id == 10

    env.manager.send_personal_message.side_effect = assert_notificado_despues_del_commit
    r = aceptar(env)
    assert r.status_code == 200, r.text
    assert env.peticion.estado == models.EstadoSolicitudEnum.ACEPTADO
    env.db.commit.assert_called_once()
    env.db.rollback.assert_not_called()

    assert len([o for o in env.db.added if isinstance(o, models.ConvocatoriaDelAmistoso)]) == 1
    assert len([o for o in env.db.added if isinstance(o, models.ConvocadoAmistoso)]) == 6
    partido = [o for o in env.db.added if isinstance(o, models.Partido)][0]
    assert (partido.id_club1, partido.id_club2) == (1, 2)
    assert partido.estado == models.EstadoPartidoEnum.INICIADO
    assert r.json()["id_partido"] == partido.id

    env.crear.assert_called_once()
    env.lanzar.assert_called_once()
    assert env.lanzar.call_args.args[1] == (10, 20)
    env.manager.send_personal_message.assert_awaited_once_with(
        {
            "evento": "desafio_aceptado",
            "id_partido": partido.id,
            "equipo_retador" : "Retador FC", 
            "equipo retado" : "Rival FC",
            "mensaje": "¡Tu desafío fue aceptado! Haz clic para entrar al partido.",
        },
        user_id=10,
    )


def test_aceptar_404_usuario_sin_club(env):
    env.get_club.return_value = None
    assert aceptar(env).status_code == 404
    assert_fallo_limpio(env)


def test_aceptar_400_no_es_el_rival_o_no_esta_pendiente(env):
    env.comprobar.return_value = None
    assert aceptar(env).status_code == 400
    assert_fallo_limpio(env)


def test_aceptar_400_solicitud_sin_convocatoria_del_retador(env):
    env.peticion.convocatorias = []
    assert aceptar(env).status_code == 400
    assert_fallo_limpio(env)


def test_aceptar_400_solicitud_expirada(env):
    env.expirada.return_value = True
    assert aceptar(env).status_code == 404
    assert env.peticion.estado == models.EstadoSolicitudEnum.PENDIENTE
    assert_fallo_limpio(env)


def test_aceptar_400_cantidad_de_convocados_distinta_de_6(env):
    assert aceptar(env, convocados_ok(env)[:5]).status_code == 400
    assert_fallo_limpio(env)


def test_aceptar_400_titular_sin_comportamiento(env):
    c = convocados_ok(env)
    c[0]["comportamiento"] = None
    assert aceptar(env, c).status_code == 400
    assert_fallo_limpio(env)


def test_aceptar_400_suplente_con_comportamiento(env):
    c = convocados_ok(env)
    c[5]["comportamiento"] = "agresivo"
    assert aceptar(env, c).status_code == 400
    assert_fallo_limpio(env)


def test_aceptar_400_no_son_3_titulares_y_3_suplentes(env):
    c = convocados_ok(env)
    c[3] = tit(env.ids[3], "agresivo")          
    assert aceptar(env, c).status_code == 400
    assert_fallo_limpio(env)


def test_aceptar_400_jugadores_duplicados(env):
    c = convocados_ok(env)
    c[5]["id_jugador"] = c[4]["id_jugador"]
    r = aceptar(env, c)
    assert r.status_code == 400
    assert "duplicados" in r.json()["detail"]["error"]
    assert_fallo_limpio(env)


def test_aceptar_400_jugador_no_pertenece_al_club_o_no_existe(env):
    c = convocados_ok(env)
    c[5]["id_jugador"] = 999999                  # obtener_jugadores devuelve solo 5
    assert aceptar(env, c).status_code == 400
    env.obt_jug.assert_called_once()
    assert_fallo_limpio(env)


def test_aceptar_400_comportamiento_inexistente_o_de_otro_club(env):
    c = convocados_ok(env)
    c[0]["comportamiento"] = "fantasma"
    r = aceptar(env, c)
    assert r.status_code == 400
    assert "fantasma" in r.json()["detail"]["error"]
    assert_fallo_limpio(env)


def test_aceptar_500_error_inesperado(env):
    env.crear.side_effect = RuntimeError("secreto interno")
    r = aceptar(env)
    assert r.status_code == 500
    assert "secreto" not in r.text
    env.db.rollback.assert_called()
    env.db.commit.assert_not_called()
    env.lanzar.assert_not_called()