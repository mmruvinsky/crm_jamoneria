from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, UTCDateTime, ahora
from .util import normalizar_texto

ROLES = ("mozo", "gerente", "dueno")
NIVELES = ("normal", "frecuente", "vip")
ESTADOS_RESERVA = ("confirmada", "llego", "no_vino", "cancelada")
ORIGENES = ("whatsapp", "telefono", "presencial")
ESTADOS_LEYENDA = ("idea", "preparada", "hecha")
TIPOS_DISPOSITIVO = ("compartido", "personal")
ACCIONES = ("crear", "editar", "borrar", "fusionar", "exportar", "login", "login_fallido", "revocar")
# Encuesta de los 3 minutos
RESPUESTAS = ("bien", "mal")
RESPUESTAS_CARNE = ("bien", "mal", "no_aplica")
SOLUCIONES = ("se_corrigio", "se_cambio", "se_invito", "no_quiso_cambio")
# Encuesta por WhatsApp del día siguiente (misma escala que la encuesta en papel)
CALIFICACIONES = ("excelente", "buena", "regular", "mala")
CALIFICACIONES_VINO = (*CALIFICACIONES, "no_tomo")
VOLVERIA = ("si", "tal_vez", "no")
ESTADOS_WHATSAPP = ("enviada", "respondida", "omitida")
CANALES_WHATSAPP = ("manual", "api")
PREGUNTAS_ENCUESTA = {
    "temperatura": "temperatura del plato",
    "punto_carne": "punto de la carne",
    "sabor": "sabor y sazón",
    "presentacion": "presentación",
}


def _en(col: str, valores: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in valores)})"


def _fk_usuario() -> Mapped[int | None]:
    return mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"), index=True)


# --- Personas y acceso ----------------------------------------------------------


class Usuario(Base):
    """Persona del equipo. Al eliminarla no se borra la fila: su nombre sigue en notas,
    visitas, leyendas y auditoría, pero no aparece en ningún listado ni puede entrar."""

    __tablename__ = "usuarios"
    __table_args__ = (
        CheckConstraint(_en("rol", ROLES), name="rol"),
        # el nombre es único entre las personas no eliminadas (se puede reutilizar)
        Index(
            "uq_usuarios_nombre_vigente",
            "nombre",
            unique=True,
            postgresql_where=text("eliminado IS NULL"),
            sqlite_where=text("eliminado IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80))
    rol: Mapped[str] = mapped_column(String(10))
    pin_hash: Mapped[str] = mapped_column(String(200))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    eliminado: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Dispositivo(Base):
    """Estación o celular habilitado con la clave del restaurante. Solo se guarda el hash del token."""

    __tablename__ = "dispositivos"
    __table_args__ = (CheckConstraint(_en("tipo", TIPOS_DISPOSITIVO), name="tipo"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(60))
    tipo: Mapped[str] = mapped_column(String(12), default="compartido")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    ultimo_uso: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    revocado: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Sesion(Base):
    __tablename__ = "sesiones"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    dispositivo_id: Mapped[int] = mapped_column(ForeignKey("dispositivos.id", ondelete="CASCADE"), index=True)
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    ultima_actividad: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    expira: Mapped[datetime] = mapped_column(UTCDateTime)

    usuario: Mapped[Usuario] = relationship(lazy="joined")
    dispositivo: Mapped[Dispositivo] = relationship(lazy="joined")


class IntentoLogin(Base):
    """Fallos recientes por clave ("estacion:<hash de IP>" o "pin:<usuario>") para bloquear un rato."""

    __tablename__ = "intentos_login"

    clave: Mapped[str] = mapped_column(String(80), primary_key=True)
    fallos: Mapped[int] = mapped_column(Integer, default=0)
    primer_fallo: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    bloqueado_hasta: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Auditoria(Base):
    """Quién hizo qué y cuándo. Nunca guarda datos personales de clientes: solo ids."""

    __tablename__ = "auditoria"
    __table_args__ = (
        CheckConstraint(_en("accion", ACCIONES), name="accion"),
        Index(None, "entidad", "entidad_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora, index=True)
    usuario_id: Mapped[int | None] = _fk_usuario()
    dispositivo_id: Mapped[int | None] = mapped_column(
        ForeignKey("dispositivos.id", ondelete="SET NULL"), index=True
    )
    accion: Mapped[str] = mapped_column(String(20))
    entidad: Mapped[str] = mapped_column(String(20))
    entidad_id: Mapped[int | None] = mapped_column(Integer)
    detalle: Mapped[str | None] = mapped_column(String(200))

    usuario: Mapped[Usuario | None] = relationship()

    @property
    def usuario_nombre(self) -> str | None:
        return self.usuario.nombre if self.usuario else None


class Idempotencia(Base):
    """Evita duplicados si la PWA reintenta un envío. Guarda solo el id creado, no el contenido."""

    __tablename__ = "idempotencia"
    __table_args__ = (UniqueConstraint("usuario_id", "clave"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    clave: Mapped[str] = mapped_column(String(64))
    ruta: Mapped[str] = mapped_column(String(120))
    recurso_id: Mapped[int] = mapped_column(Integer)
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora, index=True)


# --- Clientes -------------------------------------------------------------------


class Cliente(Base):
    __tablename__ = "clientes"
    __table_args__ = (
        CheckConstraint(_en("nivel", NIVELES), name="nivel"),
        # un teléfono, una ficha (los null no cuentan)
        Index(
            "uq_clientes_telefono_norm",
            "telefono_norm",
            unique=True,
            postgresql_where=text("telefono_norm IS NOT NULL"),
            sqlite_where=text("telefono_norm IS NOT NULL"),
        ),
        # búsquedas con LIKE '%...%': índices de trigramas en PostgreSQL
        Index(
            "ix_clientes_busqueda_trgm",
            "busqueda",
            postgresql_using="gin",
            postgresql_ops={"busqueda": "gin_trgm_ops"},
        ),
        Index(
            "ix_clientes_telefono_norm_trgm",
            "telefono_norm",
            postgresql_using="gin",
            postgresql_ops={"telefono_norm": "gin_trgm_ops"},
        ),
        Index(None, "nombre", "id"),
        Index(None, "actualizado"),
        Index(None, "cumpleanos"),
        Index(None, "aniversario"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    telefono: Mapped[str | None] = mapped_column(String(40))
    telefono_norm: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(254))
    cumpleanos: Mapped[date | None] = mapped_column(Date)
    aniversario: Mapped[date | None] = mapped_column(Date)
    familiares: Mapped[str | None] = mapped_column(Text)  # familia y acompañantes
    empresa: Mapped[str | None] = mapped_column(String(120))
    cargo: Mapped[str | None] = mapped_column(String(120))
    idioma: Mapped[str | None] = mapped_column(String(40))
    como_nos_conocio: Mapped[str | None] = mapped_column(String(120))
    platos_favoritos: Mapped[str | None] = mapped_column(Text)
    vinos_favoritos: Mapped[str | None] = mapped_column(Text)
    punto_carne: Mapped[str | None] = mapped_column(String(40))
    mesa_preferida: Mapped[str | None] = mapped_column(String(40))
    preferencias_servicio: Mapped[str | None] = mapped_column(Text)
    no_le_gusta: Mapped[str | None] = mapped_column(Text)
    alergias: Mapped[str | None] = mapped_column(Text)  # dato de salud: uso solo para el servicio
    nivel: Mapped[str] = mapped_column(String(20), default="normal")
    consentimiento_whatsapp: Mapped[bool] = mapped_column(Boolean, default=False)
    # Ley 25.326: consentimiento para guardar sus datos, con fecha y quién lo registró
    consentimiento_datos: Mapped[bool] = mapped_column(Boolean, default=False)
    consentimiento_datos_fecha: Mapped[datetime | None] = mapped_column(UTCDateTime)
    consentimiento_datos_por_id: Mapped[int | None] = _fk_usuario()
    notas_equipo: Mapped[str | None] = mapped_column(Text)
    # nombre y empresa sin acentos ni mayúsculas, para buscar "perez" y encontrar "Pérez"
    busqueda: Mapped[str] = mapped_column(String(250), default="")
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)
    actualizado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora, onupdate=ahora)

    notas: Mapped[list["Nota"]] = relationship(
        back_populates="cliente", cascade="all, delete-orphan", order_by="Nota.creado.desc()"
    )
    visitas: Mapped[list["Visita"]] = relationship(
        back_populates="cliente", cascade="all, delete-orphan", order_by="Visita.fecha.desc()"
    )
    leyendas: Mapped[list["Leyenda"]] = relationship(
        back_populates="cliente", cascade="all, delete-orphan", order_by="Leyenda.creado.desc()"
    )
    reservas: Mapped[list["Reserva"]] = relationship(back_populates="cliente")
    consentimiento_datos_por: Mapped[Usuario | None] = relationship()

    @property
    def tiene_alergias(self) -> bool:
        return bool(self.alergias and self.alergias.strip())

    @property
    def consentimiento_datos_por_nombre(self) -> str | None:
        return self.consentimiento_datos_por.nombre if self.consentimiento_datos_por else None


@event.listens_for(Cliente, "before_insert")
@event.listens_for(Cliente, "before_update")
def _cliente_busqueda(_mapper, _conn, c: Cliente) -> None:
    c.busqueda = normalizar_texto(f"{c.nombre or ''} {c.empresa or ''}")[:250]


class Reserva(Base):
    __tablename__ = "reservas"
    __table_args__ = (
        CheckConstraint(_en("estado", ESTADOS_RESERVA), name="estado"),
        CheckConstraint(f"origen IS NULL OR {_en('origen', ORIGENES)}", name="origen"),
        CheckConstraint("personas BETWEEN 1 AND 100", name="personas"),
        Index(None, "fecha", "hora"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id", ondelete="SET NULL"), index=True)
    nombre: Mapped[str] = mapped_column(String(120))
    telefono: Mapped[str | None] = mapped_column(String(40))
    fecha: Mapped[date] = mapped_column(Date)
    hora: Mapped[time | None] = mapped_column(Time)
    personas: Mapped[int] = mapped_column(Integer, default=2)
    mesa: Mapped[str | None] = mapped_column(String(40))
    ocasion: Mapped[str | None] = mapped_column(String(120))
    notas: Mapped[str | None] = mapped_column(Text)
    origen: Mapped[str | None] = mapped_column(String(20))
    estado: Mapped[str] = mapped_column(String(20), default="confirmada")
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)

    cliente: Mapped[Cliente | None] = relationship(back_populates="reservas")


class Visita(Base):
    __tablename__ = "visitas"
    __table_args__ = (
        CheckConstraint("personas IS NULL OR personas BETWEEN 1 AND 100", name="personas"),
        CheckConstraint("total IS NULL OR total >= 0", name="total"),
        CheckConstraint("satisfaccion IS NULL OR satisfaccion BETWEEN 1 AND 5", name="satisfaccion"),
        Index(None, "cliente_id", "fecha"),
        Index(None, "fecha"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    # una reserva genera como mucho una visita
    reserva_id: Mapped[int | None] = mapped_column(
        ForeignKey("reservas.id", ondelete="SET NULL"), unique=True
    )
    fecha: Mapped[date] = mapped_column(Date)
    mesa: Mapped[str | None] = mapped_column(String(40))
    personas: Mapped[int | None] = mapped_column(Integer)
    ocasion: Mapped[str | None] = mapped_column(String(120))
    total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    satisfaccion: Mapped[int | None] = mapped_column(Integer)
    notas: Mapped[str | None] = mapped_column(Text)
    autor_id: Mapped[int | None] = _fk_usuario()
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)

    cliente: Mapped[Cliente] = relationship(back_populates="visitas")
    autor: Mapped[Usuario | None] = relationship(lazy="joined")
    # la encuesta se borra con la visita (y con la ficha, derecho de supresión)
    encuesta: Mapped["Encuesta | None"] = relationship(
        back_populates="visita", cascade="all, delete-orphan", passive_deletes=True
    )
    encuesta_whatsapp: Mapped["EncuestaWhatsapp | None"] = relationship(
        back_populates="visita", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def autor_nombre(self) -> str | None:
        return self.autor.nombre if self.autor else None


class Encuesta(Base):
    """Encuesta de los 3 minutos: una por mesa, apenas se sirven los platos.

    Va en la visita cuando la mesa tiene ficha. Si la reserva llegó sin ficha, va en la reserva.
    """

    __tablename__ = "encuestas"
    __table_args__ = (
        CheckConstraint(_en("temperatura", RESPUESTAS), name="temperatura"),
        CheckConstraint(_en("punto_carne", RESPUESTAS_CARNE), name="punto_carne"),
        CheckConstraint(_en("sabor", RESPUESTAS), name="sabor"),
        CheckConstraint(_en("presentacion", RESPUESTAS), name="presentacion"),
        CheckConstraint(f"solucion IS NULL OR {_en('solucion', SOLUCIONES)}", name="solucion"),
        CheckConstraint("costo_invitado IS NULL OR costo_invitado >= 0", name="costo_invitado"),
        CheckConstraint("(visita_id IS NULL) <> (reserva_id IS NULL)", name="mesa"),
        Index(None, "fecha"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    visita_id: Mapped[int | None] = mapped_column(ForeignKey("visitas.id", ondelete="CASCADE"), unique=True)
    reserva_id: Mapped[int | None] = mapped_column(ForeignKey("reservas.id", ondelete="CASCADE"), unique=True)
    fecha: Mapped[date] = mapped_column(Date)  # el día de la mesa
    temperatura: Mapped[str] = mapped_column(String(10))
    punto_carne: Mapped[str] = mapped_column(String(10))
    sabor: Mapped[str] = mapped_column(String(10))
    presentacion: Mapped[str] = mapped_column(String(10))
    plato: Mapped[str | None] = mapped_column(String(120))  # qué plato falló
    solucion: Mapped[str | None] = mapped_column(String(20))
    invitado: Mapped[str | None] = mapped_column(String(200))  # qué se invitó
    costo_invitado: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    comentario: Mapped[str | None] = mapped_column(Text)
    autor_id: Mapped[int | None] = _fk_usuario()
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)

    visita: Mapped[Visita | None] = relationship(back_populates="encuesta")
    reserva: Mapped["Reserva | None"] = relationship()
    autor: Mapped[Usuario | None] = relationship(lazy="joined")

    @property
    def problemas(self) -> list[str]:
        return [texto for campo, texto in PREGUNTAS_ENCUESTA.items() if getattr(self, campo) == "mal"]

    @property
    def todo_bien(self) -> bool:
        return not self.problemas

    @property
    def autor_nombre(self) -> str | None:
        return self.autor.nombre if self.autor else None


class EncuestaWhatsapp(Base):
    """Encuesta que recibe el cliente por WhatsApp al día siguiente de la visita.

    El link lleva un token al azar; acá se guarda solo su hash. Se responde una vez y vence.
    `omitida`: no se mandó (el equipo la salteó, o la mesa tuvo un problema y se la llama).
    """

    __tablename__ = "encuestas_whatsapp"
    __table_args__ = (
        CheckConstraint(_en("estado", ESTADOS_WHATSAPP), name="estado"),
        CheckConstraint(f"canal IS NULL OR {_en('canal', CANALES_WHATSAPP)}", name="canal"),
        CheckConstraint(f"experiencia IS NULL OR {_en('experiencia', CALIFICACIONES)}", name="experiencia"),
        CheckConstraint(f"vinos IS NULL OR {_en('vinos', CALIFICACIONES_VINO)}", name="vinos"),
        CheckConstraint(f"ambiente IS NULL OR {_en('ambiente', CALIFICACIONES)}", name="ambiente"),
        CheckConstraint(f"volveria IS NULL OR {_en('volveria', VOLVERIA)}", name="volveria"),
        Index(None, "respondida"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    visita_id: Mapped[int] = mapped_column(ForeignKey("visitas.id", ondelete="CASCADE"), unique=True)
    estado: Mapped[str] = mapped_column(String(12))
    canal: Mapped[str | None] = mapped_column(String(10))
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    enviada: Mapped[datetime | None] = mapped_column(UTCDateTime)
    enviada_por_id: Mapped[int | None] = _fk_usuario()
    vence: Mapped[datetime | None] = mapped_column(UTCDateTime)
    respondida: Mapped[datetime | None] = mapped_column(UTCDateTime)
    experiencia: Mapped[str | None] = mapped_column(String(10))
    vinos: Mapped[str | None] = mapped_column(String(10))
    ambiente: Mapped[str | None] = mapped_column(String(10))
    volveria: Mapped[str | None] = mapped_column(String(10))
    lo_mejor: Mapped[str | None] = mapped_column(String(300))
    mejorar: Mapped[str | None] = mapped_column(Text)
    llamado: Mapped[datetime | None] = mapped_column(UTCDateTime)  # el gerente ya lo llamó
    llamado_por_id: Mapped[int | None] = _fk_usuario()
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)

    visita: Mapped[Visita] = relationship(back_populates="encuesta_whatsapp")
    enviada_por: Mapped[Usuario | None] = relationship(foreign_keys=[enviada_por_id], lazy="joined")
    llamado_por: Mapped[Usuario | None] = relationship(foreign_keys=[llamado_por_id], lazy="joined")

    @property
    def requiere_llamado(self) -> bool:
        return self.estado == "respondida" and (
            self.experiencia in ("regular", "mala") or self.volveria == "no"
        )

    @property
    def enviada_por_nombre(self) -> str | None:
        return self.enviada_por.nombre if self.enviada_por else None

    @property
    def llamado_por_nombre(self) -> str | None:
        return self.llamado_por.nombre if self.llamado_por else None


class Nota(Base):
    """Lo que el equipo escucha en la mesa. Texto libre, carga en segundos."""

    __tablename__ = "notas"
    __table_args__ = (Index(None, "cliente_id", "creado"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"))
    texto: Mapped[str] = mapped_column(Text)
    autor_id: Mapped[int | None] = _fk_usuario()
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)

    cliente: Mapped[Cliente] = relationship(back_populates="notas")
    autor: Mapped[Usuario | None] = relationship(lazy="joined")

    @property
    def autor_nombre(self) -> str | None:
        return self.autor.nombre if self.autor else None


class Leyenda(Base):
    __tablename__ = "leyendas"
    __table_args__ = (
        CheckConstraint(_en("estado", ESTADOS_LEYENDA), name="estado"),
        CheckConstraint("costo IS NULL OR costo >= 0", name="costo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"), index=True)
    disparador: Mapped[str] = mapped_column(Text)  # qué sabemos
    gesto: Mapped[str] = mapped_column(Text)
    costo: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    responsable: Mapped[str | None] = mapped_column(String(80))  # a quién se le asigna (texto libre)
    fecha_objetivo: Mapped[date | None] = mapped_column(Date)
    estado: Mapped[str] = mapped_column(String(20), default="idea")
    reaccion: Mapped[str | None] = mapped_column(Text)
    autor_id: Mapped[int | None] = _fk_usuario()
    creado: Mapped[datetime] = mapped_column(UTCDateTime, default=ahora)

    cliente: Mapped[Cliente] = relationship(back_populates="leyendas")
    autor: Mapped[Usuario | None] = relationship(lazy="joined")

    @property
    def autor_nombre(self) -> str | None:
        return self.autor.nombre if self.autor else None
