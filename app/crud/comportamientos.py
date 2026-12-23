from sqlalchemy.orm import Session

from app import models

DEFAULT_COMPORTAMIENTOS = (
	(
		"Mediocampista 5",
		"if puedo_patear():\n"
		"    yo_x, _ = mi_posicion()\n"
		"    arco_x, _ = posicion_arco_rival()\n"
		"    direccion = 1\n"
		"    if arco_x < yo_x:\n"
		"        direccion = -1\n"
		"    delantero = None\n"
		"    mayor_avance = None\n"
		"    for companero in jugadores_propios():\n"
		"        if companero['id'] != id_propio():\n"
		"            avance = companero['x'] * direccion\n"
		"            if mayor_avance is None or avance > mayor_avance:\n"
		"                delantero = companero\n"
		"                mayor_avance = avance\n"
		"    if delantero is not None:\n"
		"        destino_x = max(0, min(100, delantero['x'] + 10 * direccion))\n"
		"        destino_y = 5\n"
		"        if delantero['y'] >= 30:\n"
		"            destino_y = 55\n"
		"        patearConFuerza(destino_x, destino_y, Z_ALTO)\n"
		"    else:\n"
		"        rematar_al_arco()\n"
		"else:\n"
		"    perseguir_pelota()",
	),
	(
		"Delantero 9",
		"if puedo_patear():\n"
		"    rematar_al_arco()\n"
		"else:\n"
		"    pelota_x, pelota_y = posicion_pelota()\n"
		"    if distancia_a(pelota_x, pelota_y) <= 18:\n"
		"        perseguir_pelota()\n"
		"    else:\n"
		"        fase = tiempo_restante() % 100\n"
		"        if fase < 50:\n"
		"            destino_y = 10 + fase * 0.8\n"
		"        else:\n"
		"            destino_y = 50 - (fase - 50) * 0.8\n"
		"        arco_x, _ = posicion_arco_rival()\n"
		"        yo_x, _ = mi_posicion()\n"
		"        if arco_x > yo_x:\n"
		"            destino_x = arco_x - 16\n"
		"        else:\n"
		"            destino_x = arco_x + 16\n"
		"        correr(destino_x, destino_y, Z_ALTO)",
	),
	(
		"Defensor",
		"if puedo_patear():\n"
		"    rematar_al_arco()\n"
		"else:\n"
		"    pelota_x, pelota_y = posicion_pelota()\n"
		"    destino_x = min(pelota_x, 32)\n"
		"    destino_y = max(8, min(52, pelota_y))\n"
		"    correr(destino_x, destino_y, Z_ALTO)",
	),
)


def crear_comportamientos_default(db: Session, club_id: int) -> None:
	existentes = {
		comportamiento.nombre
		for comportamiento in db.query(models.Comportamiento)
		.filter(models.Comportamiento.club_id == club_id)
		.all()
	}

	for nombre, codigo_python in DEFAULT_COMPORTAMIENTOS:
		if nombre not in existentes:
			db.add(
				models.Comportamiento(
					nombre=nombre,
					codigo_python=codigo_python,
					club_id=club_id,
				)
			)


def get_all_comportamientos(db: Session, club_id: int) -> list[models.Comportamiento]:
	return (
		db.query(models.Comportamiento)
		.filter(models.Comportamiento.club_id == club_id)
		.all()
	)


def get_comportamiento_by_id(
	db: Session,
	club_id: int,
	comportamiento_id: int,
) -> models.Comportamiento | None:
	return (
		db.query(models.Comportamiento)
		.filter(
			models.Comportamiento.club_id == club_id,
			models.Comportamiento.id == comportamiento_id,
		)
		.first()
	)


def get_comportamiento_by_nombre(
	db: Session,
	club_id: int,
	name: str,
) -> models.Comportamiento | None:
	return (
		db.query(models.Comportamiento)
		.filter(
			models.Comportamiento.club_id == club_id,
			models.Comportamiento.nombre == name,
		)
		.first()
	)


def comportamiento_en_liga_activa(db: Session, comportamiento_id: int) -> bool:
    # cualquier liga que se juegue en el momento bloquea
    uso = (
        db.query(models.Detalle_Convocatoria.id)
        .join(models.Convocatoria, models.Convocatoria.id == models.Detalle_Convocatoria.id_convocatoria)
        .join(models.Ligas, models.Ligas.id == models.Convocatoria.id_liga)
        .filter(
            models.Detalle_Convocatoria.id_comportamiento == comportamiento_id,
            models.Ligas.estado != "finalizada",
        )
        .first()
    )
    return uso is not None


def comportamiento_en_uso(db: Session, comportamiento_id: int) -> bool:
    en_liga = (
        db.query(models.Detalle_Convocatoria)
        .filter(models.Detalle_Convocatoria.id_comportamiento == comportamiento_id)
        .first()
    )
    if en_liga is not None:
        return True
    en_amistoso = (
        db.query(models.ConvocadoAmistoso)
        .filter(models.ConvocadoAmistoso.comportamiento_id == comportamiento_id)
        .first()
    )
    if en_amistoso is not None:
        return True
    return False


def eliminar_comportamiento(db: Session, comportamiento: models.Comportamiento) -> None:
    db.delete(comportamiento)
    db.commit()

	
def crear_comportamiento(db: Session, club_id: int, nombre: str, script: str) -> models.Comportamiento:
    comportamiento = models.Comportamiento(nombre=nombre, codigo_python=script, club_id=club_id)
    db.add(comportamiento)
    db.commit()
    db.refresh(comportamiento)
    return comportamiento
