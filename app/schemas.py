from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, Field


class _Base(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ClienteIn(_Base):
    nombre: str = Field(min_length=1, max_length=120)
    telefono: str | None = None
    email: str | None = None
    cumpleanos: date | None = None
    aniversario: date | None = None
    familiares: str | None = None
    empresa: str | None = None
    cargo: str | None = None
    idioma: str | None = None
    como_nos_conocio: str | None = None
    platos_favoritos: str | None = None
    vinos_favoritos: str | None = None
    punto_carne: str | None = None
    mesa_preferida: str | None = None
    preferencias_servicio: str | None = None
    no_le_gusta: str | None = None
    alergias: str | None = None
    nivel: str = Field(default="normal", pattern="^(vip|frecuente|normal)$")
    consentimiento_whatsapp: bool = False
    notas_equipo: str | None = None


class ClienteResumen(_Base):
    id: int
    nombre: str
    telefono: str | None
    empresa: str | None
    nivel: str
    alergias: str | None
    cumpleanos: date | None


class NotaIn(_Base):
    texto: str = Field(min_length=1)
    autor: str | None = None


class NotaOut(NotaIn):
    id: int
    cliente_id: int
    creado: datetime


class VisitaIn(_Base):
    fecha: date | None = None
    mesa: str | None = None
    mozo: str | None = None
    personas: int | None = None
    ocasion: str | None = None
    total: float | None = None
    satisfaccion: int | None = Field(default=None, ge=1, le=5)
    notas: str | None = None


class VisitaOut(VisitaIn):
    id: int
    cliente_id: int
    reserva_id: int | None
    fecha: date


class LeyendaIn(_Base):
    disparador: str = Field(min_length=1)
    gesto: str = Field(min_length=1)
    costo: float | None = None
    responsable: str | None = None
    fecha_objetivo: date | None = None
    estado: str = Field(default="idea", pattern="^(idea|preparada|hecha)$")
    reaccion: str | None = None


class LeyendaOut(LeyendaIn):
    id: int
    cliente_id: int
    creado: datetime


class ReservaIn(_Base):
    cliente_id: int | None = None
    nombre: str = Field(min_length=1, max_length=120)
    telefono: str | None = None
    fecha: date
    hora: time | None = None
    personas: int = Field(default=2, ge=1)
    mesa: str | None = None
    ocasion: str | None = None
    notas: str | None = None
    origen: str | None = None
    estado: str = Field(default="confirmada", pattern="^(confirmada|llego|no_vino|cancelada)$")


class ReservaOut(ReservaIn):
    id: int
    cliente: ClienteResumen | None = None


class ClienteOut(ClienteIn):
    id: int
    creado: datetime
    notas: list[NotaOut] = []
    visitas: list[VisitaOut] = []
    leyendas: list[LeyendaOut] = []
