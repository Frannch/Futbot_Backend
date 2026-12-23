from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import ejecutor_liga, models
from app.database import Base
from app.websoket import partido as partido_ws
from app.websoket.ws_manager import ConnectionManager
from app.websoket.partidos_activos import listar_partidos_activos


@pytest.fixture
def db_factory(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    monkeypatch.setattr(ejecutor_liga, "SessionLocal", factory)
    monkeypatch.setattr(partido_ws, "SessionLocal", factory)
    yield factory
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def crear_partido_liga_db(db, estado=models.EstadoPartidoEnum.PENDIENTE):
    usuarios = [
        models.User(username=f"user{i}", email=f"user{i}@example.com", hashed_password="x")
        for i in range(2)
    ]
    db.add_all(usuarios)
    db.flush()
    clubes = [
        models.Club(name=f"Club{i}", photo=f"club{i}.png", owner_id=usuario.id)
        for i, usuario in enumerate(usuarios)
    ]
    db.add_all(clubes)
    db.flush()
    liga = models.Ligas(
        name="LigaTest",
        tipo="publica",
        duracion_partido=2,
        cantidad_equipos=4,
        estado="iniciada",
        id_club_creador=clubes[0].id,
    )
    db.add(liga)
    db.flush()
    partido = models.Partido(
        id_club1=clubes[0].id,
        id_club2=clubes[1].id,
        id_liga=liga.id,
        tipo=models.TipoPartidoEnum.LIGA,
        estado=estado,
    )
    db.add(partido)
    db.commit()
    return partido, liga, clubes


def test_crear_partido_liga_carga_doce_jugadores_scripts_y_duracion(db_factory):
    db = db_factory()
    try:
        partido, liga, clubes = crear_partido_liga_db(db)
        for equipo, club in enumerate(clubes):
            convocatoria = models.Convocatoria(
                id_club=club.id,
                id_liga=liga.id,
                formacion_tactica=equipo + 1,
            )
            db.add(convocatoria)
            db.flush()
            for index in range(6):
                jugador = models.Jugador(
                    name=f"jugador-{equipo}-{index}",
                    speed=60,
                    strength=55,
                    power=70,
                    agility=65,
                    control=75,
                    club_id=club.id,
                )
                db.add(jugador)
                db.flush()
                titular = index < 3
                comportamiento = None
                if titular:
                    comportamiento = models.Comportamiento(
                        nombre=f"script-{equipo}-{index}",
                        codigo_python=f"accion({jugador.id})",
                        club_id=club.id,
                    )
                    db.add(comportamiento)
                    db.flush()
                db.add(
                    models.Detalle_Convocatoria(
                        id_convocatoria=convocatoria.id,
                        id_jugador=jugador.id,
                        rol="titular" if titular else "suplente",
                        id_comportamiento=(comportamiento.id if comportamiento else None),
                    )
                )
        db.commit()

        adaptado = partido_ws.crear_partido_liga(db, partido.id)

        assert len(adaptado.jugadores) == 12
        assert len(adaptado.estado.jugadores) == 6
        assert len(adaptado.scripts) == 6
        assert adaptado.formaciones == {0: 1, 1: 2}
        assert adaptado.suplentes == {0: [4, 5, 6], 1: [10, 11, 12]}
        assert adaptado.estado.ticks_totales == 2 * 60 * partido_ws.TICK_HZ

        mensaje = partido_ws.crear_mensaje_partido(adaptado, "PARTIDO_INICIADO")
        assert mensaje["id_partido"] == partido.id
        assert mensaje["clubes"] == {
            "local": {"id": clubes[0].id, "nombre": clubes[0].name},
            "visitante": {"id": clubes[1].id, "nombre": clubes[1].name},
        }
        assert len(mensaje["convocatorias"][0]) == 6
        assert len(mensaje["convocatorias"][1]) == 6
        assert [item["rol"] for item in mensaje["convocatorias"][0]] == [
            "titular", "titular", "titular", "suplente", "suplente", "suplente"
        ]
        assert mensaje["convocatorias"][0][0]["nombre"] == "jugador-0-0"
        assert mensaje["convocatorias"][0][0]["comportamiento"] == "script-0-0"
    finally:
        db.close()


def test_listado_de_partidos_activos_incluye_partidos_de_liga(db_factory):
    db = db_factory()
    try:
        partido, _, clubes = crear_partido_liga_db(
            db, estado=models.EstadoPartidoEnum.INICIADO
        )

        activos = listar_partidos_activos(db, clubes[0].id)

        assert [item["id_partido"] for item in activos] == [partido.id]
        assert activos[0]["estado"] == "iniciado"
    finally:
        db.close()


def test_persistir_partido_de_liga_actualiza_resultado_y_estado(db_factory, monkeypatch):
    db = db_factory()
    try:
        partido, _, _ = crear_partido_liga_db(db)
        partido_id = partido.id
    finally:
        db.close()

    mock_programar = MagicMock()
    monkeypatch.setattr(partido_ws, "_programar_actualizacion_liga", mock_programar)
    estado = SimpleNamespace(marcador=[3, 2])
    simulacion = SimpleNamespace(
        id_partido=partido_id,
        estado=estado,
        resultado_penales=[0, 0],
        equipo_ganador=0,
    )
    assert partido_ws._persistir_partido(simulacion, finalizado=True)
    mock_programar.assert_called_once()

    db = db_factory()
    try:
        partido = db.query(models.Partido).filter_by(id=partido_id).one()
        assert partido.goles_club1 == 3
        assert partido.goles_club2 == 2
        assert partido.estado == models.EstadoPartidoEnum.FINALIZADO
    finally:
        db.close()


@pytest.mark.asyncio
async def test_ticks_se_envian_por_el_canal_personal_de_ambos_duenos(monkeypatch):
    manager = ConnectionManager()
    monkeypatch.setattr(partido_ws, "manager", manager)
    sockets = [MagicMock(), MagicMock()]
    for socket in sockets:
        socket.send_json = AsyncMock()
    usuarios = (101, 202)
    manager.active_connections.update(zip(usuarios, sockets))

    await partido_ws._enviar_a_usuarios(usuarios, {"tipo": "PARTIDO_TICK"})

    for socket in sockets:
        socket.send_json.assert_awaited_once_with({"tipo": "PARTIDO_TICK"})


def test_preparar_partido_omite_finalizado_y_conserva_marcador(db_factory):
    db = db_factory()
    try:
        partido, _, _ = crear_partido_liga_db(
            db, estado=models.EstadoPartidoEnum.FINALIZADO
        )
        partido.goles_club1 = 2
        partido.goles_club2 = 1
        db.commit()
        partido_id = partido.id
    finally:
        db.close()

    assert ejecutor_liga._preparar_partido(partido_id) is None

    db = db_factory()
    try:
        partido = db.query(models.Partido).filter_by(id=partido_id).one()
        assert (partido.goles_club1, partido.goles_club2) == (2, 1)
    finally:
        db.close()