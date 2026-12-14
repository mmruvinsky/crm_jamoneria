import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import (
    CALIFICACIONES,
    CALIFICACIONES_VINO,
    ESTADOS_LEYENDA,
    ESTADOS_RESERVA,
    NIVELES,
    ORIGENES,
    PREGUNTAS_ENCUESTA,
    RESPUESTAS,
    RESPUESTAS_CARNE,
    ROLES,
    SOLUCIONES,
    TIPOS_DISPOSITIVO,
    VOLVERIA,
)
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


# --- Encuesta de los 3 minutos ----------------------------------------------------


class EncuestaIn(_Entrada):
    """Una por mesa: la de una reserva que llegó o la de una visita cargada desde la ficha."""

    reserva_id: int | None = Field(default=None, ge=1)
    visita_id: int | None = Field(default=None, ge=1)
    temperatura: str = Field(pattern=_patron(RESPUESTAS))
    punto_carne: str = Field(pattern=_patron(RESPUESTAS_CARNE))
    sabor: str = Field(pattern=_patron(RESPUESTAS))
    presentacion: str = Field(pattern=_patron(RESPUESTAS))
    plato: Medio | None = None
    solucion: str | None = Field(default=None, pattern=_patron(SOLUCIONES))
    invitado: Texto(200) | None = None
    costo_invitado: Plata | None = None
    comentario: Texto(1000) | None = None

    @model_validator(mode="after")
    def _coherente(self):
        if (self.reserva_id is None) == (self.visita_id is None):
            raise ValueError("Indicá la mesa: una reserva o una visita")
        if not any(getattr(self, campo) == "mal" for campo in PREGUNTAS_ENCUESTA):
            # todo bien: no hay plato que arreglar ni nada que invitar
            self.plato = self.solucion = self.invitado = self.costo_invitado = None
            return self
        if not self.plato:
            raise ValueError("Indicá qué plato salió mal")
        if not self.solucion:
            raise ValueError("Indicá qué se hizo")
        if self.solucion != "se_invito":
            self.invitado = self.costo_invitado = None
        elif not self.invitado:
            raise ValueError("Indicá qué se invitó")
        return self


class EncuestaOut(_Base):
    id: int
    visita_id: int | None
    reserva_id: int | None
    fecha: date
    temperatura: str
    punto_carne: str
    sabor: str
    presentacion: str
    plato: str | None
    solucion: str | None
    invitado: str | None
    costo_invitado: Decimal | None
    comentario: str | None
    problemas: list[str]
    todo_bien: bool
    autor_id: int | None
    autor_nombre: str | None
    creado: datetime


class MesaEncuesta(_Base):
    """La mesa a la que se le hace la encuesta, para el encabezado de la pantalla."""

    reserva_id: int | None
    visita_id: int | None
    cliente_id: int | None
    nombre: str
    fecha: date
    hora: time | None
    mesa: str | None
    personas: int | None
    encuesta: EncuestaOut | None


class EncuestaDelDia(EncuestaOut):
    nombre: str
    mesa: str | None
    cliente_id: int | None


class EncuestasDia(_Base):
    fecha: date
    hechas: int
    con_problemas: int
    total_invitado: Decimal
    encuestas: list[EncuestaDelDia]


# --- Encuesta por WhatsApp del día siguiente -------------------------------------------------


class OpinionIn(_Entrada):
    """Lo que responde el cliente en la página pública de la encuesta."""

    experiencia: str = Field(pattern=_patron(CALIFICACIONES))
    vinos: str = Field(pattern=_patron(CALIFICACIONES_VINO))
    ambiente: str = Field(pattern=_patron(CALIFICACIONES))
    volveria: str = Field(pattern=_patron(VOLVERIA))
    lo_mejor: Texto(300) | None = None
    mejorar: Texto(1000) | None = None


class EncuestaWhatsappOut(_Base):
    id: int
    visita_id: int
    estado: str
    canal: str | None
    enviada: datetime | None
    enviada_por_nombre: str | None
    vence: datetime | None
    respondida: datetime | None
    experiencia: str | None
    vinos: str | None
    ambiente: str | None
    volveria: str | None
    lo_mejor: str | None
    mejorar: str | None
    requiere_llamado: bool
    llamado: datetime | None
    llamado_por_nombre: str | None


class SeguimientoItem(_Base):
    visita_id: int
    cliente_id: int
    nombre: str
    fecha: date
    mesa: str | None
    telefono: str | None = None
    motivo: str | None = None


class Seguimiento(_Base):
    automatico: bool
    para_enviar: list[SeguimientoItem]
    para_llamar: list[SeguimientoItem]


class EnvioWhatsapp(_Base):
    link: str
    texto: str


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
    encuesta: EncuestaOut | None = None
    encuesta_whatsapp: EncuestaWhatsappOut | None = None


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
