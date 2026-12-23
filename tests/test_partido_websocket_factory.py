from types import SimpleNamespace

import pytest

from app.models import RolConvocadoEnum
from app.websoket.partido import crear_partido_amistoso


def convocatoria(jugador_id: int, rol: RolConvocadoEnum):
    jugador = SimpleNamespace(
        id=jugador_id,
        speed=60,
        strength=55,
        power=70,
        agility=65,
        control=75,
    )
    comportamiento = SimpleNamespace(codigo_python=f"correr({jugador_id}, 30, Z_ALTO)")
    return SimpleNamespace(
        jugador_id=jugador_id,
        jugador=jugador,
        comportamiento=comportamiento,
        rol=rol,
    )


def crear_convocatoria(base_id: int):
    lista = []
    for i in range(3):
        lista.append(convocatoria(base_id + i, RolConvocadoEnum.TITULAR))
    for i in range(3, 6):
        lista.append(convocatoria(base_id + i, RolConvocadoEnum.SUPLENTE))
    return lista


def test_crear_partido_adapter_pone_titulares_scripts_banco_y_formaciones():
    partido = crear_partido_amistoso(70, crear_convocatoria(1), crear_convocatoria(11), 2, 3)

    assert partido.id_solicitud == 70
    assert set(partido.estado.jugadores) == {1, 2, 3, 11, 12, 13}
    assert set(partido.scripts) == set(partido.jugadores)
    assert partido.scripts[2] == "correr(2, 30, Z_ALTO)"
    assert partido.suplentes[0] == [4, 5, 6]
    assert partido.suplentes[1] == [14, 15, 16]
    assert set(partido.jugadores) == set(range(1, 7)) | set(range(11, 17))
    assert set(partido.estado.jugadores) == {1, 2, 3, 11, 12, 13}
    assert all(hasattr(jugador, "cooldown_pateo") for jugador in partido.jugadores.values())
    assert partido.formaciones == {0: 2, 1: 3}
    assert (partido.estado.jugadores[1].x, partido.estado.jugadores[1].y) == (20.0, 22.0)
    assert (partido.estado.jugadores[2].x, partido.estado.jugadores[2].y) == (20.0, 38.0)
    assert (partido.estado.jugadores[3].x, partido.estado.jugadores[3].y) == (38.0, 30.0)
    assert (partido.estado.jugadores[11].x, partido.estado.jugadores[11].y) == (78.0, 30.0)
    assert (partido.estado.jugadores[12].x, partido.estado.jugadores[12].y) == (60.0, 22.0)
    assert partido.estado.tick == 0
    assert partido.estado.jugadores[11].equipo == 1


def test_formacion_equilibrada_ubica_titulares_en_fila_y_espeja_el_rival():
    partido = crear_partido_amistoso(70, crear_convocatoria(1), crear_convocatoria(11), 1, 1)

    assert [
        (partido.estado.jugadores[jugador_id].x, partido.estado.jugadores[jugador_id].y)
        for jugador_id in (1, 2, 3)
    ] == [(18.0, 30.0), (30.0, 30.0), (42.0, 30.0)]
    assert [
        (partido.estado.jugadores[jugador_id].x, partido.estado.jugadores[jugador_id].y)
        for jugador_id in (11, 12, 13)
    ] == [(82.0, 30.0), (70.0, 30.0), (58.0, 30.0)]


@pytest.mark.parametrize("formacion", [0, 4, 433])
def test_crear_partido_adapter_rechaza_formacion_no_admitida(formacion):
    with pytest.raises(ValueError, match="formación"):
        crear_partido_amistoso(
            70,
            crear_convocatoria(1),
            crear_convocatoria(11),
            formacion,
            1,
        )


def test_crear_partido_adapter_exige_tres_titulares_y_suplentes():
    convocatoria_malformada = crear_convocatoria(1)[:5]

    with pytest.raises(ValueError, match="3 titulares y 3 suplentes"):
        crear_partido_amistoso(70, convocatoria_malformada, crear_convocatoria(11), 1, 1)


def test_crear_partido_adapter_rechaza_id_repetido_entre_clubes():
    with pytest.raises(ValueError, match="IDs repetidos"):
        crear_partido_amistoso(70, crear_convocatoria(1), crear_convocatoria(3), 1, 1)


def test_crear_partido_adapter_no_requiere_scripts_para_suplentes():
    equipo_0 = crear_convocatoria(1)
    equipo_1 = crear_convocatoria(11)
    for item in equipo_0[3:] + equipo_1[3:]:
        item.comportamiento = None

    partido = crear_partido_amistoso(70, equipo_0, equipo_1, 2, 3)

    assert set(partido.scripts) == {1, 2, 3, 11, 12, 13}
    assert partido.suplentes == {0: [4, 5, 6], 1: [14, 15, 16]}
