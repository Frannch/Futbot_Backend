"""Ejecución automática del fixture de liga en tareas de memoria."""
import asyncio
import logging
from collections import defaultdict

from sqlalchemy.orm import joinedload

from app import models
from app.database import SessionLocal
from app.websoket.partido import crear_partido_liga, lanzar_partido_amistoso

logger = logging.getLogger(__name__)

ESPERA_INICIO_LIGA_SEGUNDOS = 60
DESCANSO_NORMAL_SEGUNDOS = 1 * 60
DESCANSO_PENALES_SEGUNDOS = 4 * 60
DESCANSO_PENALES_EXTENDIDO_SEGUNDOS = 6 * 60
REVISION_PENALES_SEGUNDOS = int(3.2 * 60)
tareas_ligas_activas: dict[int, asyncio.Task] = {}


async def _esperar(segundos: int) -> None:
    await asyncio.sleep(segundos)


def _obtener_jornadas(id_liga: int) -> list[list[int]]:
    """Agrupa por fecha_inicio; todos los partidos de una jornada comparten fecha."""
    db = SessionLocal()
    try:
        partidos = (
            db.query(models.Partido)
            .filter(
                models.Partido.id_liga == id_liga,
                models.Partido.tipo == models.TipoPartidoEnum.LIGA,
            )
            .order_by(models.Partido.fecha_inicio, models.Partido.id)
            .all()
        )
        jornadas: dict[object, list[int]] = defaultdict(list)
        for partido in partidos:
            jornadas[partido.fecha_inicio].append(partido.id)
        return list(jornadas.values())
    finally:
        db.close()


def _duracion_partido_segundos(id_liga: int) -> int:
    db = SessionLocal()
    try:
        duracion_minutos = (
            db.query(models.Ligas.duracion_partido)
            .filter(models.Ligas.id == id_liga)
            .scalar()
        )
        if duracion_minutos is None:
            raise ValueError(f"No se encontró la liga {id_liga} para obtener duración.")
        return int(duracion_minutos) * 60
    finally:
        db.close()


def _liga_con_penales(id_liga: int) -> bool:
    db = SessionLocal()
    try:
        con_penales = (
            db.query(models.Ligas.con_penales)
            .filter(models.Ligas.id == id_liga)
            .scalar()
        )
        if con_penales is None:
            raise ValueError(f"No se encontró la liga {id_liga} para obtener la regla de penales.")
        return bool(con_penales)
    finally:
        db.close()


def _jornada_finalizada(ids_partidos: list[int]) -> bool:
    if not ids_partidos:
        return False
    db = SessionLocal()
    try:
        finalizados = (
            db.query(models.Partido.id)
            .filter(
                models.Partido.id.in_(ids_partidos),
                models.Partido.estado == models.EstadoPartidoEnum.FINALIZADO,
            )
            .count()
        )
        return finalizados == len(ids_partidos)
    finally:
        db.close()


async def _eliminar_liga_finalizada(id_liga: int) -> None:
    """Elimina una liga completada y conserva sus partidos históricos."""
    db = SessionLocal()
    try:
        liga = db.query(models.Ligas).filter(models.Ligas.id == id_liga).first()
        if liga is None:
            return

        ids_convocatorias = db.query(models.Convocatoria.id).filter(
            models.Convocatoria.id_liga == id_liga
        )
        db.query(models.Detalle_Convocatoria).filter(
            models.Detalle_Convocatoria.id_convocatoria.in_(ids_convocatorias)
        ).delete(synchronize_session=False)
        db.query(models.Convocatoria).filter(
            models.Convocatoria.id_liga == id_liga
        ).delete(synchronize_session=False)
        db.query(models.Partido).filter(
            models.Partido.id_liga == id_liga
        ).update({models.Partido.id_liga: None}, synchronize_session=False)
        db.delete(liga)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("No se pudo eliminar la liga finalizada %s", id_liga)
        return
    finally:
        db.close()

    from app.websoket.ws_ligas import emitir_liga_no_disponible

    await emitir_liga_no_disponible(id_liga, "eliminada")


def _preparar_partido(id_partido: int):
    """Construye un partido pendiente y lo marca iniciado antes de correrlo."""
    db = SessionLocal()
    try:
        partido_db = (
            db.query(models.Partido)
            .options(
                joinedload(models.Partido.club1),
                joinedload(models.Partido.club2),
            )
            .filter(models.Partido.id == id_partido)
            .first()
        )
        if (
            partido_db is None
            or partido_db.tipo != models.TipoPartidoEnum.LIGA
            or partido_db.estado != models.EstadoPartidoEnum.PENDIENTE
        ):
            return None

        partido_motor = crear_partido_liga(db, id_partido)
        usuarios = (partido_db.club1.owner_id, partido_db.club2.owner_id)
        partido_db.estado = models.EstadoPartidoEnum.INICIADO
        db.commit()
        return partido_motor, usuarios
    except Exception:
        db.rollback()
        logger.exception("No se pudo preparar el partido de liga %s", id_partido)
        return None
    finally:
        db.close()


async def _esperar_fin_jornada(
    id_partidos: list[int],
    tareas_partidos: list[asyncio.Task],
    duracion_partido_segundos: int,
    descansar_despues: bool = True,
    con_penales: bool = True,
) -> bool:
    """Aplica descanso global 1/4/6 min y no avanza si un partido sigue activo."""
    if not tareas_partidos:
        return False

    if not descansar_despues:
        await asyncio.gather(*tareas_partidos, return_exceptions=True)
        return _jornada_finalizada(id_partidos)

    # A todos los partidos de la jornada se los lanzó antes de llegar acá.
    # El límite normal sale de la configuración de duración de la liga.
    await _esperar(duracion_partido_segundos)
    await asyncio.wait(tareas_partidos, timeout=1)
    resultados_partidos = None

    if _jornada_finalizada(id_partidos):
        await _esperar(DESCANSO_NORMAL_SEGUNDOS)
    elif not con_penales:
        # Sin definición, el partido termina empatado al concluir el tiempo
        # reglamentario. Esperamos su persistencia y mantenemos el descanso normal.
        resultados_partidos = await asyncio.gather(
            *tareas_partidos, return_exceptions=True
        )
        if descansar_despues and _jornada_finalizada(id_partidos):
            await _esperar(DESCANSO_NORMAL_SEGUNDOS)
    else:
        # Si queda algún partido no finalizado al silbato normal, se considera
        # que continúa en penales. Se revisa a los 3,2 minutos de descanso.
        await _esperar(REVISION_PENALES_SEGUNDOS)
        if _jornada_finalizada(id_partidos):
            await _esperar(
                DESCANSO_PENALES_SEGUNDOS - REVISION_PENALES_SEGUNDOS
            )
        else:
            # Sigue en penales: el descanso global se extiende a seis minutos.
            await _esperar(
                DESCANSO_PENALES_EXTENDIDO_SEGUNDOS
                - DESCANSO_PENALES_SEGUNDOS
            )

    # Una jornada nunca cede el lugar a la siguiente hasta que todos hayan
    # terminado realmente. También propagamos al log los fallos de simulación.
    if resultados_partidos is None:
        resultados_partidos = await asyncio.gather(
            *tareas_partidos, return_exceptions=True
        )
    for resultado in resultados_partidos:
        if isinstance(resultado, Exception):
            logger.error(
                "Falló un partido de la jornada",
                exc_info=(type(resultado), resultado, resultado.__traceback__),
            )
    return _jornada_finalizada(id_partidos)


async def ejecutar_fixture_liga(id_liga: int) -> None:
    """Espera un minuto y corre cada jornada en paralelo con descansos 1/4/6."""
    try:
        await _esperar(ESPERA_INICIO_LIGA_SEGUNDOS)
        jornadas = _obtener_jornadas(id_liga)
        duracion_partido_segundos = _duracion_partido_segundos(id_liga)
        con_penales = _liga_con_penales(id_liga)
        for indice, ids_partidos in enumerate(jornadas):
            tareas_partidos = []
            for id_partido in ids_partidos:
                preparado = _preparar_partido(id_partido)
                if preparado is None:
                    continue
                partido_motor, usuarios = preparado
                tareas_partidos.append(
                    lanzar_partido_amistoso(
                        partido_motor, usuarios, con_penales=con_penales
                    )
                )

            jornada_ok = await _esperar_fin_jornada(
                ids_partidos,
                tareas_partidos,
                duracion_partido_segundos,
                descansar_despues=indice < len(jornadas) - 1,
                con_penales=con_penales,
            )
            if not jornada_ok:
                logger.error(
                    "Se detiene la liga %s: la jornada %s tiene partidos sin finalizar",
                    id_liga,
                    indice + 1,
                )
                return
        await _eliminar_liga_finalizada(id_liga)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Falló el ejecutor automático de la liga %s", id_liga)
    finally:
        tarea = asyncio.current_task()
        if tareas_ligas_activas.get(id_liga) is tarea:
            tareas_ligas_activas.pop(id_liga, None)


def programar_ejecucion_liga(id_liga: int) -> asyncio.Task:
    """Programa una única ejecución automática para la liga en este proceso."""
    tarea_actual = tareas_ligas_activas.get(id_liga)
    if tarea_actual is not None and not tarea_actual.done():
        return tarea_actual

    tarea = asyncio.create_task(ejecutar_fixture_liga(id_liga))
    tareas_ligas_activas[id_liga] = tarea
    return tarea
