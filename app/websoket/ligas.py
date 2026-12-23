from app.websoket.ws_manager import manager
from fastapi import APIRouter

router = APIRouter()

async def emitir_inscripcion_liga(
    id_liga: int,
    cupos_ocupados: int,
    liga_completa: bool,
    lista_liga : list = None,
) -> None:
    """Notifica cambios de ocupación después de que la inscripción fue confirmada."""
    await manager.broadcast_leagues(
        {
            "tipo": "evento_liga_actualizada",
            "id_liga": id_liga,
            "cupos_ocupados": cupos_ocupados,
            "lista_liga" : lista_liga,    
        },
        liga_id=id_liga,
    )
    if liga_completa:
        await manager.broadcast_leagues(
            {
                "tipo": "evento_liga_no_disponible",
                "id_liga": id_liga,
                "motivo": "completa",
            },
            liga_id=id_liga,
        )
        
async def emitir_desinscripcion_liga(
    id_liga: int,
    cupos_ocupados: int,
    lista_liga : list = None,
    estaba_completa: bool = False,
) -> None:
    """Notifica cambios de ocupación después de que un usuario abandona la liga."""
    await manager.broadcast_leagues(
        {
            "tipo": "evento_liga_actualizada",
            "id_liga": id_liga,
            "cupos_ocupados": cupos_ocupados,
            "lista_liga" : lista_liga,
        },
        liga_id=id_liga,
    )
    if estaba_completa:
        await manager.broadcast_leagues(
            {
                "tipo": "evento_liga_disponible",
                "id_liga": id_liga,
                "motivo": "cupo_disponible",
            },
            liga_id=id_liga,
        )

async def emitir_inicio_liga(id_liga: int) -> None:
    """Actualiza el estado en el listado y el lobby sin ocultar la liga."""
    evento = {
        "tipo": "evento_liga_actualizada",
        "id_liga": id_liga,
        "estado_liga": "iniciada",
        "en_curso": True,
    }
    await manager.broadcast_leagues(evento)
    await manager.broadcast_leagues(evento, liga_id=id_liga)
