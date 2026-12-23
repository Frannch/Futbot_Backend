import enum
from app.database import Base
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, ForeignKey, Integer, String, UniqueConstraint, Text, Enum, DateTime, true
from sqlalchemy.orm import relationship

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True,autoincrement = True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_verified = Column(Boolean, default=False, nullable = False)
    verification_email_sent_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False)
    password_reset_sent_at = Column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=True)


class Club(Base):
    __tablename__ = "clubs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    photo = Column(String(255), nullable=False)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, unique=True)


class Jugador(Base):
    __tablename__ = "jugadores"
    __table_args__ = (UniqueConstraint("name", "club_id", name="uq_jugador_name_club"),)

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    speed = Column(Integer, nullable=False)
    strength = Column(Integer, nullable=False)
    power = Column(Integer, nullable=False)
    agility = Column(Integer, nullable=False)
    control = Column(Integer, nullable=False)
    club_id = Column(Integer, ForeignKey("clubs.id"), nullable=False)


class Comportamiento(Base):
    __tablename__ = "comportamientos"
    __table_args__ = (
        UniqueConstraint("nombre", "club_id", name="uq_comportamiento_nombre_club"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    nombre = Column(String(100), nullable=False)
    codigo_python = Column(Text, nullable=False)
    club_id = Column(Integer, ForeignKey("clubs.id"), nullable=False, index=True)

class EstadoSolicitudEnum(str, enum.Enum):
    PENDIENTE = "PENDIENTE"
    ACEPTADO = "ACEPTADO"
    RECHAZADO = "RECHAZADO"
    EXPIRADO = "EXPIRADO"

class RolConvocadoEnum(str, enum.Enum):
    TITULAR = "titular"
    SUPLENTE = "suplente"

class SolicitudAmistoso(Base):
    __tablename__ = "solicitudes_amistoso"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_club_retador = Column(Integer, ForeignKey("clubs.id"), nullable=False, index=True)
    id_club_rival = Column(Integer, ForeignKey("clubs.id"), nullable=False, index=True)
    estado = Column(Enum(EstadoSolicitudEnum), default=EstadoSolicitudEnum.PENDIENTE, nullable=False, index=True)
    fecha_creacion = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    fecha_expiracion = Column(DateTime, nullable=False)
    # Relaciones
    club_retador = relationship("Club", foreign_keys=[id_club_retador])
    club_rival = relationship("Club", foreign_keys=[id_club_rival])
    
    # Una solicitud tiene 2 convocatorias (una por el club retador y otra cuando el rival acepta)
    convocatorias = relationship("ConvocatoriaDelAmistoso", back_populates="solicitud", cascade="all, delete-orphan")


class ConvocatoriaDelAmistoso(Base):
    __tablename__ = "convocatorias_amistoso"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    solicitud_id = Column(Integer, ForeignKey("solicitudes_amistoso.id", ondelete="CASCADE"), nullable=False, index=True)
    id_club = Column(Integer, ForeignKey("clubs.id"), nullable=False, index=True)
    formacion_tactica = Column(Integer, nullable=False)

    # Relaciones
    solicitud = relationship("SolicitudAmistoso", back_populates="convocatorias")
    club = relationship("Club")
    jugadores_convocados = relationship("ConvocadoAmistoso", back_populates="convocatoria", cascade="all, delete-orphan")


class ConvocadoAmistoso(Base):
    __tablename__ = "convocados_amistoso"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    convocatoria_id = Column(Integer, ForeignKey("convocatorias_amistoso.id", ondelete="CASCADE"), nullable=False, index=True)
    jugador_id = Column(Integer, ForeignKey("jugadores.id"), nullable=False)
    rol = Column(Enum(RolConvocadoEnum), nullable=False)
    comportamiento_id = Column(Integer, ForeignKey("comportamientos.id"), nullable=True)

    # Relaciones
    convocatoria = relationship("ConvocatoriaDelAmistoso", back_populates="jugadores_convocados")
    jugador = relationship("Jugador")
    comportamiento = relationship("Comportamiento")

    
class Ligas(Base):
    __tablename__ = "ligas"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String,nullable=False,unique=True)
    tipo = Column(Enum("publica","privada",name="tipo_liga_enum"),nullable=False)
    password_hash = Column(String, nullable=True)
    duracion_partido = Column(Integer,nullable=False)
    cantidad_equipos = Column(Integer,nullable=False)
    estado = Column(Enum("espera","iniciada","finalizada",name="estado_liga_enum"),nullable=False)
    id_club_creador = Column(Integer, ForeignKey("clubs.id"), nullable=False, index=True)
    con_penales = Column(Boolean, nullable=False, default=True, server_default=true())

class Convocatoria(Base) : 
    __tablename__ = "convocatorias"

    __table_args__ = (
        UniqueConstraint("id_club", "id_liga", name="uq_convocatoria_club_liga"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_club = Column(Integer, ForeignKey("clubs.id"), nullable=False, index=True)
    id_liga = Column(Integer, ForeignKey("ligas.id"), nullable=False, index=True)
    formacion_tactica = Column(Integer,nullable = False)

    detalles = relationship(
        "Detalle_Convocatoria",
        back_populates="convocatoria",
        cascade="all, delete-orphan",
        order_by="Detalle_Convocatoria.id",
    )

class Detalle_Convocatoria(Base): 
    __tablename__ = "detalle_convocatoria"

    __table_args__ = (
        UniqueConstraint("id_jugador", "id_convocatoria", name="uq_convocatoria_jugador"),
    )    

    id = Column(Integer, primary_key=True, index= True,autoincrement=True )
    id_convocatoria = Column(Integer, ForeignKey("convocatorias.id",ondelete="CASCADE"), nullable=False, index=True)
    id_jugador = Column(Integer, ForeignKey("jugadores.id"), nullable=False, index=True)
    id_comportamiento = Column(Integer, ForeignKey("comportamientos.id"), nullable=True, index=True)
    rol = Column(Enum("suplente","titular",name = "rol_jugador_convocatoria"),nullable=False)

    convocatoria = relationship("Convocatoria", back_populates="detalles")
    jugador = relationship("Jugador")
    comportamiento = relationship("Comportamiento")

class TipoPartidoEnum(str, enum.Enum):
    AMISTOSO = "amistoso"
    LIGA = "liga"

class EstadoPartidoEnum(str, enum.Enum):
    INICIADO = "iniciado"
    PENDIENTE = "pendiente"
    FINALIZADO = "finalizado"

class Partido(Base):
    __tablename__ = "partidos"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_solicitud = Column(Integer, ForeignKey("solicitudes_amistoso.id"), nullable=True) 
    id_club1 = Column(Integer, ForeignKey("clubs.id"), nullable=False, index=True) # Retador
    id_club2 = Column(Integer, ForeignKey("clubs.id"), nullable=False, index=True) # Rival
    id_liga = Column(Integer, ForeignKey("ligas.id", ondelete="SET NULL"), nullable=True, index=True)
    tipo = Column(Enum(TipoPartidoEnum), default=TipoPartidoEnum.AMISTOSO, nullable=False)
    estado = Column(Enum(EstadoPartidoEnum), default=EstadoPartidoEnum.PENDIENTE, nullable=False)
    goles_club1 = Column(Integer, default=0, nullable=False)
    goles_club2 = Column(Integer, default=0, nullable=False)
    rondas_penales_club1 = Column(Integer, default=0, nullable=False)
    rondas_penales_club2 = Column(Integer, default=0, nullable=False)
    id_club_ganador = Column(Integer, ForeignKey("clubs.id"), nullable=True)
    puntos_club1 = Column(Integer, default=0, nullable=False)
    puntos_club2 = Column(Integer, default=0, nullable=False)
    fecha_inicio = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    # Relaciones
    club1 = relationship("Club", foreign_keys=[id_club1])
    club2 = relationship("Club", foreign_keys=[id_club2])
    liga = relationship("Ligas")
    solicitud_amistoso = relationship("SolicitudAmistoso")
