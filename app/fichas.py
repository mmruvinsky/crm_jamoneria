"""Reglas de negocio sobre las fichas de clientes: alta, teléfono único, borrado y fusión."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from . import models
from .auth import Actor
from .db import ahora
from .errores import ApiError, no_encontrado
from .util import hoy, normalizar_telefono

ANONIMO = "Cliente eliminado"

# Al fusionar, estos textos se juntan en vez de pisarse (una alergia nunca se pierde)
CAMPOS_QUE_SE_JUNTAN = ("alergias", "familiares", "notas_equipo", "preferencias_servicio", "no_le_gusta")
CAMPOS_QUE_SE_COMPLETAN = (
    "email", "cumpleanos", "aniversario", "empresa", "cargo", "idioma", "como_nos_conocio",
    "platos_favoritos", "vinos_favoritos", "punto_carne", "mesa_preferida",
)  # fmt: skip
ORDEN_NIVEL = {"normal": 0, "frecuente": 1, "vip": 2}


def cliente_o_404(db: Session, cid: int) -> models.Cliente:
    c = db.get(models.Cliente, cid)
    if not c:
        raise no_encontrado("Cliente")
    return c


def por_telefono(db: Session, norm: str | None, excepto: int | None = None) -> models.Cliente | None:
    if not norm:
        return None
    stmt = select(models.Cliente).where(models.Cliente.telefono_norm == norm)
    if excepto:
        stmt = stmt.where(models.Cliente.id != excepto)
    return db.scalar(stmt)


def error_telefono(existente: models.Cliente) -> ApiError:
    return ApiError(
        409,
        f"Ya existe una ficha con ese teléfono: {existente.nombre}",
        "telefono_duplicado",
        cliente_id=existente.id,
    )


def registrar_consentimiento(c: models.Cliente, nuevo: bool, actor: Actor) -> None:
    """Guarda cuándo y quién registró el consentimiento. Si se retira, se limpia."""
    if nuevo and not c.consentimiento_datos:
        c.consentimiento_datos = True
        c.consentimiento_datos_fecha = ahora()
        c.consentimiento_datos_por_id = actor.id
    elif not nuevo and c.consentimiento_datos:
        c.consentimiento_datos = False
        c.consentimiento_datos_fecha = None
        c.consentimiento_datos_por_id = None


def crear(db: Session, actor: Actor, datos: dict) -> models.Cliente:
    norm = normalizar_telefono(datos.get("telefono"))
    if existente := por_telefono(db, norm):
        raise error_telefono(existente)
    consentimiento = datos.pop("consentimiento_datos", False)
    c = models.Cliente(**datos, telefono_norm=norm)
    registrar_consentimiento(c, consentimiento, actor)
    db.add(c)
    db.flush()
    actor.auditar(db, "crear", "cliente", c.id)
    return c


def borrar(db: Session, actor: Actor, c: models.Cliente) -> None:
    """Derecho de supresión (Ley 25.326): no queda ningún dato personal de la ficha.

    - Notas, visitas y leyendas se borran con la ficha.
    - Reservas pendientes (confirmadas desde hoy en adelante): se borran.
    - Reservas pasadas o ya resueltas: quedan anónimas (para no alterar los cubiertos de cada día).
    - Encuestas: las de sus visitas se borran con ellas. Las de sus reservas anónimas quedan sin
      comentario (lo demás es sobre el plato, no sobre la persona).
    """
    pendientes = select(models.Reserva).where(
        models.Reserva.cliente_id == c.id,
        models.Reserva.fecha >= hoy(),
        models.Reserva.estado == "confirmada",
    )
    for r in db.scalars(pendientes):
        db.delete(r)
    db.flush()
    db.execute(
        update(models.Encuesta)
        .where(
            models.Encuesta.reserva_id.in_(select(models.Reserva.id).where(models.Reserva.cliente_id == c.id))
        )
        .values(comentario=None)
    )
    db.execute(
        update(models.Reserva)
        .where(models.Reserva.cliente_id == c.id)
        .values(cliente_id=None, nombre=ANONIMO, telefono=None, notas=None, ocasion=None)
    )
    cid = c.id
    db.delete(c)
    actor.auditar(db, "borrar", "cliente", cid)


def fusionar(db: Session, actor: Actor, queda_id: int, otro_id: int) -> models.Cliente:
    if queda_id == otro_id:
        raise ApiError(422, "No se puede fusionar una ficha consigo misma", "fusion_invalida")
    opciones = [
        selectinload(models.Cliente.notas),
        selectinload(models.Cliente.visitas),
        selectinload(models.Cliente.leyendas),
        selectinload(models.Cliente.reservas),
    ]
    queda = db.scalar(select(models.Cliente).where(models.Cliente.id == queda_id).options(*opciones))
    otro = db.scalar(select(models.Cliente).where(models.Cliente.id == otro_id).options(*opciones))
    if not queda or not otro:
        raise no_encontrado("Cliente")

    for campo in CAMPOS_QUE_SE_COMPLETAN:
        if not getattr(queda, campo) and getattr(otro, campo):
            setattr(queda, campo, getattr(otro, campo))
    for campo in CAMPOS_QUE_SE_JUNTAN:
        a, b = (getattr(queda, campo) or "").strip(), (getattr(otro, campo) or "").strip()
        if b and b.casefold() not in a.casefold():
            setattr(queda, campo, f"{a}\n{b}" if a else b)
    if ORDEN_NIVEL[otro.nivel] > ORDEN_NIVEL[queda.nivel]:
        queda.nivel = otro.nivel
    queda.consentimiento_whatsapp = queda.consentimiento_whatsapp or otro.consentimiento_whatsapp
    if otro.consentimiento_datos and not queda.consentimiento_datos:
        queda.consentimiento_datos = True
        queda.consentimiento_datos_fecha = otro.consentimiento_datos_fecha
        queda.consentimiento_datos_por_id = otro.consentimiento_datos_por_id
    telefono_heredado = None
    if not queda.telefono_norm and otro.telefono_norm:
        telefono_heredado = (otro.telefono, otro.telefono_norm)
        otro.telefono = otro.telefono_norm = None  # liberar el teléfono antes de pasarlo (índice único)
        db.flush()

    for hijo in (*otro.notas, *otro.visitas, *otro.leyendas, *otro.reservas):
        hijo.cliente_id = queda.id
    db.flush()
    db.expire(otro)
    db.delete(otro)
    db.flush()
    if telefono_heredado:
        queda.telefono, queda.telefono_norm = telefono_heredado
    queda.actualizado = ahora()
    actor.auditar(db, "fusionar", "cliente", queda.id, detalle=f"fusionada con #{otro_id} (borrada)")
    return queda
