# schemas.py
from pydantic import BaseModel, EmailStr, Field, model_validator
from enum import Enum
from typing import List, Literal
from typing import Annotated
from datetime import datetime


class UserRegisterRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=25, description="Nombre de usuario obligatorio")
    email: EmailStr = Field(..., description="Correo electrónico válido")
    password: str = Field(..., min_length=4, description="Contraseña obligatoria")


class UserRegisterResponse(BaseModel):
    id: int
    username: str
    email: EmailStr
    mensaje: str

    class Config:
        from_attributes = True


class ReenviarVerificacionRequest(BaseModel):
    email: EmailStr

class ForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(..., description="Correo electrónico válido para recuperar contraseña")

class ResetPasswordRequest(BaseModel):
    token: str = Field(..., description="Token JWT de recuperación")
    new_password: str = Field(..., min_length=4, description="Nueva contraseña")

class MensajeResponse(BaseModel):
    mensaje: str


class PlayerCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    speed: int = Field(..., ge=20, le=100)
    strength: int = Field(..., ge=20, le=100)
    power: int = Field(..., ge=20, le=100)
    agility: int = Field(..., ge=20, le=100)
    control: int = Field(..., ge=20, le=100)


class PlayerCreateResponse(BaseModel):
    id: int
    name: str
    created: bool


class PlayerResponse(BaseModel):
    id: int
    name: str
    speed: int
    strength: int
    power: int
    agility: int
    control: int
    club_id: int

    class Config:
        from_attributes = True 


class UserLoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    user_id: int
    mensaje: str
    tiene_club: int | None

class UserUpdateRequest(BaseModel):
    username: str | None = Field(default=None, min_length=1, max_length=25)
    email: EmailStr | None = Field(default=None, description="Correo electrónico válido")
    password: str | None = Field(default=None, min_length=8, description="Mínimo 8 caracteres")

class UserPrivateResponse(BaseModel):
    id: int
    username: str
    email: EmailStr
    club_photo: str | None = None

    class Config:
        from_attributes = True

class ErrorResponse(BaseModel):
    error: str
    

# ================================
# CLUBS
# ================================
#Duda sobre limite en el nombre
class ClubBase(BaseModel):
    name: str = Field(...,min_length=1,max_length=25,description="Nombre del club")
    photo: str


class ClubCreate(ClubBase):
    pass


class ClubResponse(ClubBase):
    id: int
    owner_id: int

    class Config:
        from_attributes = True

class ClubSolicitudBase(BaseModel):
     id: int
     nombre_club : str
     avatar_url : str


class comportamientoresponse(BaseModel):
    id: int
    nombre: str
    
    
    class Config:
            from_attributes = True


class listacomportamientoresponse(BaseModel):
    comportamientos: list[comportamientoresponse]


class comportamientoresponse(BaseModel):
    id:int
    name: str
    script: str


class PreviewPunto(BaseModel):
    x: float
    y: float


class PreviewEstado(BaseModel):
    tick: int
    jugador: PreviewPunto
    companero: PreviewPunto
    pelota: PreviewPunto


class ComportamientoPreviewResponse(BaseModel):
    ancho_cancha: float
    alto_cancha: float
    ticks: int
    frames: list[PreviewEstado]

class ComportamientoUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"\S")
    script: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def al_menos_uno(self):
        if self.name is None and self.script is None:
            raise ValueError("Manda al menos el nombre o el script.")
        return self

class ComportamientoCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, pattern=r"\S")
    script: str = Field(..., min_length=1)


# ================================
# CONVOCATORIA DE AMISTOSO
#================================
class RolConvocadoEnum(str, Enum):
    TITULAR = "titular"
    SUPLENTE = "suplente"


class ConvocadoItem(BaseModel):
    id_jugador: int = Field(..., description="ID del jugador")
    rol: str = Field(..., description="Debe indicarse 'titular' o 'suplente'")
    comportamiento: str | None = Field(default=None, description="Nombre del comportamiento")


class SolicitarAmistosoRequest(BaseModel):
    formacion_tactica: Literal[1, 2, 3] = Field(..., description="1 equilibrada, 2 defensiva, 3 ofensiva")
    jugadores_convocados: List[ConvocadoItem] = Field(..., description="Lista de convocados")


class SolicitarAmistosoResponse(BaseModel):
    id_solicitud_amistoso: int
    mensaje: str

    class Config:
        from_attributes = True


class AmistososPendientesResponse(BaseModel):
    id_solicitud: int
    id_club_retador: int
    nombre_club_retador: str
    avatar: str
    tiempo_restante : int = Field(..., description="Tiempo restante en segundos")

    class Config:
            from_attributes = True


class ListaAmistososPendientesResponse(BaseModel):
    lista_amistosos : List[AmistososPendientesResponse]
    
    class Config:
            from_attributes = True


# ================================
#  Detalle Convocatoria
# ================================

class DetalleConvocatoriaBase(BaseModel):
    id_jugador: int
    rol: str
    comportamiento: str | None = Field(
        default=None, description="Nombre del comportamiento asignado al titular"
    )


class DetalleConvocatoriaResponse(BaseModel):
    id_detalle: int
    id_jugador: int
    rol: str
    id_comportamiento: int | None = None  

    class Config:
            from_attributes = True

# ================================
#  Convocatoria
# ================================

class ConvocatoriaBase(BaseModel):
    formacion_tactica: Literal[1, 2, 3]


class ConvocatoriaCreate(ConvocatoriaBase):
    jugadores_convocados: list[DetalleConvocatoriaBase] = Field(
        ..., min_length=6, max_length=6
    )


class ConvocatoriaResponse(ConvocatoriaBase):
    id_convocatoria: int
    id_club: int
    id_liga: int
    jugadores: list[DetalleConvocatoriaResponse]

    class Config:
            from_attributes = True


class AlineacionLigaResponse(BaseModel):
    id_liga: int
    id_club: int
    formacion_tactica: Literal[1, 2, 3]
    jugadores_convocados: list[DetalleConvocatoriaBase]

# ================================
# Ligas
# ================================

class LigaBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=25, description="Nombre de la liga")
    con_penales: bool = True
    password: str | None = Field(
        default=None,
        min_length=6,
        max_length=50,
    )
    duracion_partido: int = Field(gt=0)
    cantidad_equipos: int = Field(gt=3, le=50)


class LigaCreate(LigaBase):
    jugadores_convocados: list[DetalleConvocatoriaBase] = Field(
        ...,
        min_length=6,
        max_length=6,
        description="Debe contener exactamente 6 jugadores convocados",
    )
    formacion_tactica: Literal[1, 2, 3]


class LigaJoinRequest(BaseModel):
    contrasenia: str | None = None
    jugadores_convocados: list[DetalleConvocatoriaBase]
    formacion_tactica: Literal[1, 2, 3]


class LigaJoinResponse(BaseModel):
    id_liga: int
    id_club: int
    nombre_club: str
    formacion_tactica: int
    jugadores_convocados: list[DetalleConvocatoriaResponse]


class LigaResponse(BaseModel):
    id_liga: int
    owner_id: int
    lista_clubes_participantes : list[ClubBase]

    class Config:
            from_attributes = True


class ListaLigaRequest(BaseModel):
    skip : int = Field(default=0, ge=0)
    limit : int = Field(default=20, ge=1, le=20)


class LigaItem(BaseModel):
    id : int
    name : str
    duracion_partido : int
    maxima_cantidad_clubes : int
    cantidad_de_equipos_insc : int
    tipo : str
    

class ListaLigaResponse(BaseModel):
    lista_liga: List[LigaItem]


class ErrorLigaResponse(BaseModel):
    detail: str
    error: str | None = None

class Posiciones(BaseModel):
     id_club : int 
     nombre : str 
     avatar : str
     pj : int = 0
     pg : int = 0
     pe : int = 0
     pp : int = 0
     gf : int = 0
     gc : int = 0
     dif : int = 0
     pts : int = 0

class EstadoFixtureEnum(str, Enum):
    FINALIZADO = "FINALIZADO"
    EN_VIVO = "EN_VIVO"
    EN_ESPERA = "EN_ESPERA"

class Fixture(BaseModel):
     fecha : int
     horario : datetime
     id_partido : int 
     club_local_id : int 
     club_local_nombre : str
     club_local_avatar : str
     club_visitante_id : int 
     club_visitante_nombre : str
     club_visitante_avatar : str
     estado : EstadoFixtureEnum
     gol_club_local : int
     gol_club_visitante : int 

class Lobby_Liga(BaseModel):
     Datos : LigaItem
     fixture : List[Fixture]
     tablas_posiciones : List[Posiciones]


# ================================
# Partidos
# ================================

class PartidoAmistosoResponse(BaseModel):
     id_solicitud:int
     id_partido : int
     formacion_equipo_0 : int
     formacion_equipo_1 : int
     convocados_equipo_0 : list[ConvocadoItem]
     convocados_equipo_1 : list[ConvocadoItem]

# Cambios en partido en curso


class CambiarComportamientoRequest(BaseModel):
    id_comportamiento: int | None = Field(
        default=None, description="ID de un comportamiento del club"
    )
    nombre: str | None = Field(
        default=None, description="Nombre de un comportamiento del club"
    )


class CambiarComportamientoResponse(BaseModel):
    id_partido: int
    id_jugador: int
    id_comportamiento: int
    nombre: str
    mensaje: str


class SustitucionRequest(BaseModel):
    id_jugador_sale: int = Field(..., description="Titular que sale de la cancha")
    id_jugador_entra: int = Field(..., description="Suplente que entra a la cancha")


class SustitucionResponse(BaseModel):
    id_partido: int
    id_jugador_sale: int
    id_jugador_entra: int
    tick_aplicacion: int
    mensaje: str

