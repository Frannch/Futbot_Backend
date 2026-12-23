from motor.constantes import Z_ALTO
from motor.ejecutor import ejecutar_script


def crear_vista():
    return {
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


def test_ejecutar_script_llama_compuesta_y_devuelve_accion():
    accion = ejecutar_script("perseguir_pelota()", crear_vista())

    assert accion == ("correr", 50.0, 30.0, Z_ALTO)


def test_ejecutar_script_permite_usar_sensor_y_constante():
    codigo = "x, y = posicion_pelota()\ncorrer(x, y, Z_ALTO)"

    accion = ejecutar_script(codigo, crear_vista())

    assert accion == ("correr", 50.0, 30.0, Z_ALTO)


def test_ejecutar_script_devuelve_none_si_no_se_registra_accion():
    assert ejecutar_script("pelota = posicion_pelota()", crear_vista()) is None


def test_ejecutar_script_devuelve_none_si_hay_error():
    assert ejecutar_script("perseguir_pelota(", crear_vista()) is None
    assert ejecutar_script("perseguir_pelota()\nfallar()", crear_vista()) is None


def test_primitiva_solo_registra_la_primera_accion_del_tick():
    codigo = "correr(10, 10, Z_ALTO)\npatearConFuerza(90, 30, Z_ALTO)"

    accion = ejecutar_script(codigo, crear_vista())

    assert accion == ("correr", 10, 10, Z_ALTO)


def test_timeout_interrumpe_script_infinito_y_descarta_accion():
    codigo = "correr(80, 50, Z_ALTO)\nwhile True:\n    pass"

    assert ejecutar_script(codigo, crear_vista()) is None

