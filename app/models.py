from datetime import date, datetime, time

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, Time, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class Cliente(Base):
    __tablename__ = "clientes"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), index=True)
    telefono: Mapped[str | None] = mapped_column(String(40), index=True)
    telefono_norm: Mapped[str | None] = mapped_column(String(40), index=True)
    email: Mapped[str | None] = mapped_column(String(120))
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
    nivel: Mapped[str] = mapped_column(String(20), default="normal")  # vip | frecuente | normal
    consentimiento_whatsapp: Mapped[bool] = mapped_column(Boolean, default=False)
    notas_equipo: Mapped[str | None] = mapped_column(Text)
    creado: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    actualizado: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    notas: Mapped[list["Nota"]] = relationship(back_populates="cliente", cascade="all, delete-orphan", order_by="Nota.creado.desc()")
    visitas: Mapped[list["Visita"]] = relationship(back_populates="cliente", cascade="all, delete-orphan", order_by="Visita.fecha.desc()")
    leyendas: Mapped[list["Leyenda"]] = relationship(back_populates="cliente", cascade="all, delete-orphan", order_by="Leyenda.creado.desc()")
    reservas: Mapped[list["Reserva"]] = relationship(back_populates="cliente")


class Reserva(Base):
    __tablename__ = "reservas"

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("clientes.id", ondelete="SET NULL"), index=True)
    nombre: Mapped[str] = mapped_column(String(120))
    telefono: Mapped[str | None] = mapped_column(String(40))
    fecha: Mapped[date] = mapped_column(Date, index=True)
    hora: Mapped[time | None] = mapped_column(Time)
    personas: Mapped[int] = mapped_column(Integer, default=2)
    mesa: Mapped[str | None] = mapped_column(String(40))
    ocasion: Mapped[str | None] = mapped_column(String(120))
    notas: Mapped[str | None] = mapped_column(Text)
    origen: Mapped[str | None] = mapped_column(String(20))  # whatsapp | telefono | presencial
    estado: Mapped[str] = mapped_column(String(20), default="confirmada")  # confirmada | llego | no_vino | cancelada
    creado: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    cliente: Mapped[Cliente | None] = relationship(back_populates="reservas")


class Visita(Base):
    __tablename__ = "visitas"

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"), index=True)
    reserva_id: Mapped[int | None] = mapped_column(ForeignKey("reservas.id", ondelete="SET NULL"))
    fecha: Mapped[date] = mapped_column(Date, index=True)
    mesa: Mapped[str | None] = mapped_column(String(40))
    mozo: Mapped[str | None] = mapped_column(String(80))
    personas: Mapped[int | None] = mapped_column(Integer)
    ocasion: Mapped[str | None] = mapped_column(String(120))
    total: Mapped[float | None] = mapped_column(Numeric(14, 2))
    satisfaccion: Mapped[int | None] = mapped_column(Integer)  # 1 a 5
    notas: Mapped[str | None] = mapped_column(Text)
    creado: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    cliente: Mapped[Cliente] = relationship(back_populates="visitas")


class Nota(Base):
    """Lo que el equipo escucha en la mesa. Texto libre, carga en segundos."""

    __tablename__ = "notas"

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"), index=True)
    texto: Mapped[str] = mapped_column(Text)
    autor: Mapped[str | None] = mapped_column(String(80))
    creado: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    cliente: Mapped[Cliente] = relationship(back_populates="notas")


class Leyenda(Base):
    __tablename__ = "leyendas"

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id", ondelete="CASCADE"), index=True)
    disparador: Mapped[str] = mapped_column(Text)  # qué sabemos
    gesto: Mapped[str] = mapped_column(Text)
    costo: Mapped[float | None] = mapped_column(Numeric(14, 2))
    responsable: Mapped[str | None] = mapped_column(String(80))
    fecha_objetivo: Mapped[date | None] = mapped_column(Date)
    estado: Mapped[str] = mapped_column(String(20), default="idea")  # idea | preparada | hecha
    reaccion: Mapped[str | None] = mapped_column(Text)
    creado: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    cliente: Mapped[Cliente] = relationship(back_populates="leyendas")
