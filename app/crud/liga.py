from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from fastapi import HTTPException, status
from datetime import datetime, timedelta, timezone

from app import models, schemas

# Lista las ligas que siguen activas, incluidas las completas y las iniciadas.
def get_pending_leagues(db: Session, skip: int, limit: int):
    return (
        db.query(
            models.Ligas,
            func.count(models.Convocatoria.id).label("equipos_inscriptos")
        )
        .outerjoin(
            models.Convocatoria, 
            models.Convocatoria.id_liga == models.Ligas.id
        )
        .filter(models.Ligas.estado != "finalizada")
        .group_by(models.Ligas.id)
        .offset(skip)
        .limit(limit)
        .all()
    )


def crear_detalles_convocatoria_liga(
    db: Session,
    id_convocatoria: int,
    id_club: int,
    jugadores_convocados: list[schemas.DetalleConvocatoriaBase],
) -> list[models.Detalle_Convocatoria]:
    """Valida una convocatoria de liga y construye sus seis detalles."""
    if len(jugadores_convocados) != 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La convocatoria debe incluir exactamente 6 jugadores.",
        )

    ids_jugadores = [item.id_jugador for item in jugadores_convocados]
    if len(set(ids_jugadores)) != 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La convocatoria no puede incluir jugadores duplicados.",
        )

    cantidad_titulares = 0
    cantidad_suplentes = 0
    nombres_comportamientos: set[str] = set()

    for item in jugadores_convocados:
        rol = item.rol.strip().lower()
        nombre_comportamiento = (item.comportamiento or "").strip()

        if rol == "titular":
            cantidad_titulares += 1
            if not nombre_comportamiento:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"El jugador titular con ID {item.id_jugador} debe tener un comportamiento asignado.",
                )
            nombres_comportamientos.add(nombre_comportamiento)
        elif rol == "suplente":
            cantidad_suplentes += 1
            if nombre_comportamiento:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"El jugador suplente con ID {item.id_jugador} no debe tener un comportamiento asignado.",
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cada jugador debe tener rol titular o suplente.",
            )

    if cantidad_titulares != 3 or cantidad_suplentes != 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La convocatoria debe incluir exactamente 3 jugadores titulares y 3 suplentes.",
        )

    jugadores_db = (
        db.query(models.Jugador)
        .filter(
            models.Jugador.id.in_(ids_jugadores),
            models.Jugador.club_id == id_club,
        )
        .all()
    )
    # Los IDs del pedido ya son unicos. Si la consulta devuelve seis filas,
    # los seis jugadores existen y pertenecen al club indicado.
    if len(jugadores_db) != 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Algún jugador no existe o no pertenece a tu club.",
        )

    comportamientos_db = []
    if nombres_comportamientos:#si tiene almenos algun elemto 
        comportamientos_db = (
            db.query(models.Comportamiento)
            .filter(
                models.Comportamiento.nombre.in_(nombres_comportamientos),
                models.Comportamiento.club_id == id_club,
            )
            .all()
        )
    comportamientos_por_nombre: dict[str, int] = {}
    for comportamiento in comportamientos_db:
        comportamientos_por_nombre[comportamiento.nombre] = comportamiento.id

    detalles: list[models.Detalle_Convocatoria] = []
    for item in jugadores_convocados:
        rol = item.rol.strip().lower()
        nombre_comportamiento = (item.comportamiento or "").strip() or None
        if nombre_comportamiento and nombre_comportamiento not in comportamientos_por_nombre:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"El comportamiento '{nombre_comportamiento}' no existe para este club.",
            )

        id_comportamiento = None
        if nombre_comportamiento:
            id_comportamiento = comportamientos_por_nombre[nombre_comportamiento]

        detalles.append(
            models.Detalle_Convocatoria(
                id_convocatoria=id_convocatoria,
                id_jugador=item.id_jugador,
                rol=rol,
                id_comportamiento=id_comportamiento,
            )
        )

    return detalles

def get_convocatoria_by_id(db:Session,id_club:int,id_liga:int)-> models.Convocatoria | None:
    return (
        db.query(
            models.Convocatoria,
        )
        .filter(
            models.Convocatoria.id_club == id_club,
            models.Convocatoria.id_liga == id_liga,
        )
        .first()
    )


def get_convocatoria_con_detalles(
    db: Session,
    id_club: int,
    id_liga: int,
) -> models.Convocatoria | None:
    return (
        db.query(models.Convocatoria)
        .options(
            joinedload(models.Convocatoria.detalles).joinedload(
                models.Detalle_Convocatoria.jugador
            ),
            joinedload(models.Convocatoria.detalles).joinedload(
                models.Detalle_Convocatoria.comportamiento
            ),
        )
        .filter(
            models.Convocatoria.id_club == id_club,
            models.Convocatoria.id_liga == id_liga,
        )
        .first()
    )


def serializar_alineacion_liga(
    convocatoria: models.Convocatoria,
) -> schemas.AlineacionLigaResponse:
    return schemas.AlineacionLigaResponse(
        id_liga=convocatoria.id_liga,
        id_club=convocatoria.id_club,
        formacion_tactica=convocatoria.formacion_tactica,
        jugadores_convocados=[
            schemas.DetalleConvocatoriaBase(
                id_jugador=detalle.id_jugador,
                rol=detalle.rol,
                comportamiento=(
                    detalle.comportamiento.nombre
                    if detalle.comportamiento is not None
                    else None
                ),
            )
            for detalle in convocatoria.detalles
        ],
    )

def get_league_by_id(db:Session,id_liga:int)-> models.Ligas | None:
    return(
        db.query(
            models.Ligas
        )
        .filter(
            models.Ligas.id == id_liga,
        )
        .first()
    )

def count_spots(db: Session, id_liga: int) -> int:
    return db.query(models.Convocatoria).filter_by(id_liga=id_liga).count()

def liga_a_dict(liga: models.Ligas, cupos: int) -> dict:
    # unico lugar donde se arma la liga para mandar afuera, asi el hash nunca se cuela
    return {
        "id_liga": liga.id,
        "nombre": liga.name,
        "cantidad_equipos": liga.cantidad_equipos,
        "cupos_ocupados": cupos,
        "duracion_partido": liga.duracion_partido,
        "es_privada": liga.tipo == "privada",
        "estado_liga": liga.estado,
    }

def obtener_clubes_serializados_por_liga(db: Session, id_liga: int) -> list[dict]:
    clubes_actuales = (
        db.query(models.Club)
        .join(models.Convocatoria, models.Club.id == models.Convocatoria.id_club)
        .filter(models.Convocatoria.id_liga == id_liga)
        .all()
    )

    # .model_dump() transforma en un diccionario compatible con JSON/WebSockets
    return [
        {
            "id": club.id,
            "id_club": club.id,
            "nombre": club.name,
            "escudo": club.photo,
            **schemas.ClubBase(name=club.name, photo=club.photo).model_dump(),
        }
        for club in clubes_actuales
    ]


def calcular_tabla_posiciones(db: Session, id_liga: int) -> list[schemas.Posiciones]:
    clubes_convocatorias = db.query(models.Convocatoria).filter(models.Convocatoria.id_liga == id_liga).all()
    
    tabla = {}
    for conv in clubes_convocatorias:
        club = db.query(models.Club).filter(models.Club.id == conv.id_club).first()
        if club:
            tabla[club.id] = {
                "id_club": club.id,
                "nombre": club.name,
                "avatar": club.photo,
                "pj": 0, "pg": 0, "pe": 0, "pp": 0,
                "gf": 0, "gc": 0, "dif": 0, "pts": 0
            }

    partidos = db.query(models.Partido).filter(
        models.Partido.id_liga == id_liga,
        models.Partido.estado == models.EstadoPartidoEnum.FINALIZADO
    ).all()

    for p in partidos:
        c1 = p.id_club1
        c2 = p.id_club2
        g1 = p.goles_club1
        g2 = p.goles_club2

        if c1 in tabla and c2 in tabla:
            tabla[c1]["pj"] += 1
            tabla[c2]["pj"] += 1
            tabla[c1]["gf"] += g1
            tabla[c1]["gc"] += g2
            tabla[c2]["gf"] += g2
            tabla[c2]["gc"] += g1
            tabla[c1]["dif"] = tabla[c1]["gf"] - tabla[c1]["gc"]
            tabla[c2]["dif"] = tabla[c2]["gf"] - tabla[c2]["gc"]

            if g1 > g2:
                tabla[c1]["pg"] += 1
                tabla[c1]["pts"] += 3
                tabla[c2]["pp"] += 1
            elif g2 > g1:
                tabla[c2]["pg"] += 1
                tabla[c2]["pts"] += 3
                tabla[c1]["pp"] += 1
            elif p.id_club_ganador == c1:
                # El marcador reglamentario quedó igualado, pero hubo ganador
                # por penales. Usamos los puntos guardados al finalizar el partido.
                tabla[c1]["pg"] += 1
                tabla[c2]["pp"] += 1
                tabla[c1]["pts"] += p.puntos_club1
                tabla[c2]["pts"] += p.puntos_club2
            elif p.id_club_ganador == c2:
                tabla[c2]["pg"] += 1
                tabla[c1]["pp"] += 1
                tabla[c1]["pts"] += p.puntos_club1
                tabla[c2]["pts"] += p.puntos_club2
            else:
                tabla[c1]["pe"] += 1
                tabla[c1]["pts"] += 1
                tabla[c2]["pe"] += 1
                tabla[c2]["pts"] += 1

    lista_posiciones = list(tabla.values())
    lista_posiciones.sort(key=lambda x: (x["pts"], x["dif"], x["gf"]), reverse=True)

    return [schemas.Posiciones(**pos) for pos in lista_posiciones]


def obtener_fixture_liga(db: Session, id_liga: int, cantidad_equipos: int) -> list[schemas.Fixture]:
    # Usamos joinedload para traer los datos de los clubes en la misma consulta y optimizar rendimiento
    partidos = db.query(models.Partido).options(
        joinedload(models.Partido.club1),
        joinedload(models.Partido.club2)
    ).filter(
        models.Partido.id_liga == id_liga
    ).order_by(models.Partido.id).all()
    
    fixture = []
    partidos_por_fecha = cantidad_equipos // 2
    
    for index, p in enumerate(partidos):
        fecha = (index // partidos_por_fecha) + 1
        
        if p.estado == models.EstadoPartidoEnum.INICIADO:
            estado_fixture = schemas.EstadoFixtureEnum.EN_VIVO
        elif p.estado == models.EstadoPartidoEnum.FINALIZADO:
            estado_fixture = schemas.EstadoFixtureEnum.FINALIZADO
        else:
            estado_fixture = schemas.EstadoFixtureEnum.EN_ESPERA
            
        fixture.append(
            schemas.Fixture(
                fecha=fecha,
                horario=p.fecha_inicio,
                id_partido=p.id,
                club_local_id=p.id_club1,
                club_local_nombre=p.club1.name,
                club_local_avatar=p.club1.photo,
                club_visitante_id=p.id_club2,
                club_visitante_nombre=p.club2.name,
                club_visitante_avatar=p.club2.photo,
                estado=estado_fixture,
                gol_club_local=p.goles_club1,
                gol_club_visitante=p.goles_club2
            )
        )
    return fixture


def generar_fixture_round_robin(clubes_ids: list[int]) -> list[dict]:
    # Copiar la lista para no mutar la original
    equipos = clubes_ids.copy()

    if len(equipos) % 2 != 0:
        equipos.append(None)

    total_equipos = len(equipos)
    total_fechas = total_equipos - 1
    partidos_por_fecha = total_equipos // 2

    fixture = []

    for fecha in range(1, total_fechas + 1):
        partidos_fecha = []

        for i in range(partidos_por_fecha):
            local = equipos[i]
            visitante = equipos[total_equipos - 1 - i]

            if local is None or visitante is None:
                continue

            if fecha % 2 == 0:
                local, visitante = visitante, local

            partidos_fecha.append({
                "id_club_local": local,
                "id_club_visitante": visitante,
                "numero_fecha": fecha
            })

        fixture.extend(partidos_fecha)

        # El elemento en la posición 0 se queda fijo, los demás rotan un lugar
        equipos = [equipos[0]] + [equipos[-1]] + equipos[1:-1]

    return fixture

def crear_fixture_liga(db: Session, id_liga: int, clubes_ids: list[int]):
    liga = get_league_by_id(db, id_liga)
    if not liga:
        raise HTTPException(status_code=404, detail="Liga no encontrada")

    partidos_generados = generar_fixture_round_robin(clubes_ids)
    
    # La primera jornada está prevista un minuto después de iniciar la liga.
    tiempo_inicio_base = datetime.now(timezone.utc) + timedelta(minutes=1)
    nuevos_partidos = []

    for p in partidos_generados:
        numero_fecha = p["numero_fecha"]
        
        # Los partidos de una fecha comparten fecha_inicio para poder agruparlos.
        # El ejecutor espera seis minutos antes de la primera fecha y entre fechas.
        minutos_offset = (numero_fecha - 1) * 6
        tiempo_inicio_partido = tiempo_inicio_base + timedelta(minutes=minutos_offset)

        nuevos_partidos.append(
            models.Partido(
                id_liga=id_liga,
                id_club1=p["id_club_local"],
                id_club2=p["id_club_visitante"],
                tipo=models.TipoPartidoEnum.LIGA, 
                estado=models.EstadoPartidoEnum.PENDIENTE,
                fecha_inicio=tiempo_inicio_partido 
            )
        )

    db.add_all(nuevos_partidos)


def obtener_convocatorias_por_id_liga (db: Session, id_liga: int):
    return(
        db.query(models.Convocatoria)
        .filter(models.Convocatoria.id_liga == id_liga)
        .all()
    )