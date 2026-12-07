import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import ESTADOS_LEYENDA, ESTADOS_RESERVA, NIVELES, ORIGENES, ROLES, TIPOS_DISPOSITIVO
from .util import hoy


def _patron(valores: tuple[str, ...]) -> str:
    return "^(" + "|".join(valores) + ")$"


def Texto(maximo: int, minimo: int = 0):
    return Annotated[str, Field(min_length=minimo, max_length=maximo)]


Corto = Texto(40)
Medio = Texto(120)
Largo = Texto(2000)
Plata = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class _Base(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True, extra="forbid")


class _Entrada(_Base):
    @model_validator(mode="before")
    @classmethod
    def _vacios_a_none(cls, data):
        # "" o "   " en un campo opcional es lo mismo que no cargarlo
        if isinstance(data, dict):
            return {k: (None if isinstance(v, str) and not v.strip() else v) for k, v in data.items()}
        return data


def _rango(valor: date | None, desde: date, hasta: date, que: str) -> date | None:
    if valor is not None and not (desde <= valor <= hasta):
        raise ValueError(f"{que} fuera de rango ({desde.isoformat()} a {hasta.isoformat()})")
    return valor


def _validar_telefono(v: str | None) -> str | None:
    if v is None:
        return None
    if not re.fullmatch(r"[\d\s+()\-.]{6,40}", v) or sum(c.isdigit() for c in v) < 6:
        raise ValueError("Teléfono inválido: usá solo números, espacios, +, - o paréntesis")
    return v


# --- Clientes -------------------------------------------------------------------


class ClienteIn(_Entrada):
    nombre: Texto(120, 1)
    telefono: Corto | None = None
    email: EmailStr | None = Field(default=None, max_length=254)
    cumpleanos: date | None = None
    aniversario: date | None = None
    familiares: Largo | None = None
    empresa: Medio | None = None
    cargo: Medio | None = None
    idioma: Corto | None = None
    como_nos_conocio: Medio | None = None
    platos_favoritos: Largo | None = None
    vinos_favoritos: Largo | None = None
    punto_carne: Corto | None = None
    mesa_preferida: Corto | None = None
    preferencias_servicio: Largo | None = None
    no_le_gusta: Largo | None = None
    alergias: Largo | None = None
    nivel: str = Field(default="normal", pattern=_patron(NIVELES))
    consentimiento_whatsapp: bool = False
    consentimiento_datos: bool = False
    notas_equipo: Largo | None = None

    _tel = field_validator("telefono")(_validar_telefono)

    @field_validator("cumpleanos", "aniversario")
    @classmethod
    def _fecha_pasada(cls, v: date | None) -> date | None:
        return _rango(v, date(1900, 1, 1), hoy(), "La fecha")


class ClienteResumen(_Base):
    """Para búsquedas y listados: sin alergias, solo si tiene o no."""

    id: int
    nombre: str
    telefono: str | None
    empresa: str | None
    nivel: str
    tiene_alergias: bool
    cumpleanos: date | None
    consentimiento_datos: bool


class PaginaClientes(_Base):
    items: list[ClienteResumen]
    offset: int
    limite: int
    hay_mas: bool


class NotaIn(_Entrada):
    texto: Texto(2000, 1)


class NotaOut(_Base):
    id: int
    cliente_id: int
    texto: str
    autor_id: int | None
    autor_nombre: str | None
    creado: datetime


class VisitaIn(_Entrada):
    fecha: date | None = None
    mesa: Corto | None = None
    personas: int | None = Field(default=None, ge=1, le=100)
    ocasion: Medio | None = None
    total: Plata | None = None
    satisfaccion: int | None = Field(default=None, ge=1, le=5)
    notas: Largo | None = None

    @field_validator("fecha")
    @classmethod
    def _fecha(cls, v: date | None) -> date | None:
        h = hoy()
        return _rango(v, h - timedelta(days=5 * 366), h, "La fecha de la visita")


class VisitaOut(_Base):
    id: int
    cliente_id: int
    reserva_id: int | None
    fecha: date
    mesa: str | None
    personas: int | None
    ocasion: str | None
    total: Decimal | None
    satisfaccion: int | None
    notas: str | None
    autor_nombre: str | None
    creado: datetime


class LeyendaIn(_Entrada):
    disparador: Texto(500, 1)
    gesto: Texto(500, 1)
    costo: Plata | None = None
    responsable: Texto(80) | None = None
    fecha_objetivo: date | None = None
    estado: str = Field(default="idea", pattern=_patron(ESTADOS_LEYENDA))
    reaccion: Texto(1000) | None = None

    @field_validator("fecha_objetivo")
    @classmethod
    def _fecha(cls, v: date | None) -> date | None:
        h = hoy()
        return _rango(v, h - timedelta(days=366), h + timedelta(days=2 * 366), "La fecha")


class LeyendaOut(_Base):
    id: int
    cliente_id: int
    disparador: str
    gesto: str
    costo: Decimal | None
    responsable: str | None
    fecha_objetivo: date | None
    estado: str
    reaccion: str | None
    autor_nombre: str | None
    creado: datetime


class ClienteOut(_Base):
    id: int
    nombre: str
    telefono: str | None
    email: str | None
    cumpleanos: date | None
    aniversario: date | None
    familiares: str | None
    empresa: str | None
    cargo: str | None
    idioma: str | None
    como_nos_conocio: str | None
    platos_favoritos: str | None
    vinos_favoritos: str | None
    punto_carne: str | None
    mesa_preferida: str | None
    preferencias_servicio: str | None
    no_le_gusta: str | None
    alergias: str | None
    nivel: str
    consentimiento_whatsapp: bool
    consentimiento_datos: bool
    consentimiento_datos_fecha: datetime | None
    consentimiento_datos_por_nombre: str | None
    notas_equipo: str | None
    creado: datetime
    actualizado: datetime
    notas: list[NotaOut] = []
    visitas: list[VisitaOut] = []
    leyendas: list[LeyendaOut] = []


class FusionIn(_Entrada):
    otro_id: int = Field(ge=1)


# --- Reservas -------------------------------------------------------------------


class ReservaIn(_Entrada):
    cliente_id: int | None = Field(default=None, ge=1)
    nombre: Texto(120, 1)
    telefono: Corto | None = None
    fecha: date
    hora: time | None = None
    personas: int = Field(default=2, ge=1, le=100)
    mesa: Corto | None = None
    ocasion: Medio | None = None
    notas: Texto(1000) | None = None
    origen: str | None = Field(default=None, pattern=_patron(ORIGENES))
    estado: str = Field(default="confirmada", pattern=_patron(ESTADOS_RESERVA))

    _tel = field_validator("telefono")(_validar_telefono)

    @field_validator("fecha")
    @classmethod
    def _fecha(cls, v: date) -> date:
        h = hoy()
        return _rango(v, h - timedelta(days=366), h + timedelta(days=366), "La fecha de la reserva")


class ReservaCrear(ReservaIn):
    # sin teléfono ni cliente_id, la ficha nueva se crea solo si la persona lo confirmó
    crear_ficha: bool = False


class LlegoIn(_Entrada):
    cliente_id: int | None = Field(default=None, ge=1)
    crear_ficha: bool = False
    sin_ficha: bool = False


class ReservaOut(_Base):
    id: int
    cliente_id: int | None
    nombre: str
    telefono: str | None
    fecha: date
    hora: time | None
    personas: int
    mesa: str | None
    ocasion: str | None
    notas: str | None
    origen: str | None
    estado: str
    cliente: ClienteResumen | None = None


# --- Acceso y administración ----------------------------------------------------


class LoginIn(_Entrada):
    usuario_id: int = Field(ge=1)
    pin: str = Field(min_length=1, max_length=12)


class UsuarioPublico(_Base):
    id: int
    nombre: str


class UsuarioOut(_Base):
    id: int
    nombre: str
    rol: str
    activo: bool
    creado: datetime


class UsuarioCrear(_Entrada):
    nombre: Texto(80, 1)
    rol: str = Field(pattern=_patron(ROLES))
    pin: str = Field(max_length=6)


class UsuarioEditar(_Entrada):
    nombre: Texto(80, 1)
    rol: str = Field(pattern=_patron(ROLES))
    activo: bool = True
    pin: str | None = Field(default=None, max_length=6)


class DispositivoOut(_Base):
    id: int
    nombre: str
    tipo: str
    creado: datetime
    ultimo_uso: datetime
    revocado: datetime | None


class DispositivoEditar(_Entrada):
    nombre: Texto(60, 1)
    tipo: str = Field(pattern=_patron(TIPOS_DISPOSITIVO))


class AuditoriaOut(_Base):
    id: int
    creado: datetime
    usuario_id: int | None
    usuario_nombre: str | None
    dispositivo_id: int | None
    accion: str
    entidad: str
    entidad_id: int | None
    detalle: str | None
