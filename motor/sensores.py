from math import hypot

def mi_posicion(vista):
    return (vista["jugador"]["x"], vista["jugador"]["y"])

def posicion_pelota(vista):
    return (vista["pelota"]["x"], vista["pelota"]["y"])

def puedo_patear(vista):
    return vista["puede_patear"]

def id_propio(vista):
    return vista["jugador"]["id"]

def posicion_arco_propio(vista):
    return (vista["arco_propio"]["x"], vista["arco_propio"]["y"])

def posicion_arco_rival(vista):
    return (vista["arco_rival"]["x"], vista["arco_rival"]["y"])

def tiempo_restante(vista):
    return vista["tiempo_restante"]

def marcador(vista):
    return (vista["marcador"][0], vista["marcador"][1])

def jugadores_propios(vista):
    return list(vista["equipo_propio"].values())

def jugadores_rivales(vista):
    return list(vista["equipo_rival"].values())

def distancia_a(vista, x, y):
    return hypot(x - vista["jugador"]["x"], y - vista["jugador"]["y"])

