from motor.constantes import Z_ALTO
from motor.namespace import crear_namespace
from motor.primitivas import AccionTick


def test_namespace_prepara_sensor_sin_argumentos_y_compuesta():
    vista = {
        "jugador": {"id": 1, "x": 10.0, "y": 12.0},
        "pelota": {"x": 50.0, "y": 30.0},
        "puede_patear": False,
        "arco_propio": {"x": 0.0, "y": 30.0},
        "arco_rival": {"x": 100.0, "y": 30.0},
        "tiempo_restante": 500,
        "marcador": [0, 0],
        "equipo_propio": {},
        "equipo_rival": {},
    }
    accion = AccionTick()
    namespace = crear_namespace(vista, accion)

    assert namespace["posicion_pelota"]() == (50.0, 30.0)
    namespace["perseguir_pelota"]()

    assert accion.accion == ("correr", 50.0, 30.0, Z_ALTO)


def test_namespace_deja_argumentos_requeridos_por_el_script():
    vista = {
        "jugador": {"id": 1, "x": 10.0, "y": 12.0},
        "pelota": {"x": 50.0, "y": 30.0},
        "puede_patear": False,
        "arco_propio": {"x": 0.0, "y": 30.0},
        "arco_rival": {"x": 100.0, "y": 30.0},
        "tiempo_restante": 500,
        "marcador": [0, 0],
        "equipo_propio": {},
        "equipo_rival": {},
    }
    accion = AccionTick()
    namespace = crear_namespace(vista, accion)

    namespace["cubrir_posicion"](20.0, 25.0)

    assert accion.accion == ("correr", 20.0, 25.0, 50)