"""Encuesta de los 3 minutos.

Apenas se sirven los platos, el encargado de la mesa pregunta cómo están. Pasados los 3 minutos
ya no se puede arreglar un plato: lo único que queda es invitar algo. Por eso la encuesta es por
mesa, se carga en segundos y, si algo falló, se registra qué plato fue y qué se hizo.
"""

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import idempotencia, models, schemas
from ..auth import Actor, get_actor, requiere
from ..db import get_db
from ..errores import ApiError, no_encontrado, sin_permiso
from ..util import hoy

router = APIRouter(prefix="/api")


def _mesa(
    db: Session, reserva_id: int | None, visita_id: int | None
) -> tuple[models.Reserva | None, models.Visita | None]:
    """Devuelve (reserva, visita) de la mesa. Si la reserva tiene visita, la encuesta va en la visita."""
    if (reserva_id is None) == (visita_id is None):
        raise ApiError(422, "Indicá la mesa: una reserva o una visita", "validacion")
    if visita_id is not None:
        v = db.get(models.Visita, visita_id)
        if not v:
            raise no_encontrado("Visita")
        return (db.get(models.Reserva, v.reserva_id) if v.reserva_id else None), v
    r = db.get(models.Reserva, reserva_id)
    if not r:
        raise no_encontrado("Reserva")
    if r.estado != "llego":
        raise ApiError(409, "Primero marcá que la mesa llegó", "mesa_sin_llegar")
    return r, db.scalar(select(models.Visita).where(models.Visita.reserva_id == r.id))


def _encuesta_de(db: Session, r: models.Reserva | None, v: models.Visita | None) -> models.Encuesta | None:
    if v is not None:
        return db.scalar(select(models.Encuesta).where(models.Encuesta.visita_id == v.id))
    return db.scalar(select(models.Encuesta).where(models.Encuesta.reserva_id == r.id))


@router.get("/encuestas/mesa", response_model=schemas.MesaEncuesta)
def mesa_de_la_encuesta(
    reserva_id: int | None = Query(None, ge=1),
    visita_id: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
    _: Actor = Depends(get_actor),
):
    """Encabezado de la pantalla (mesa, nombre, personas) y la encuesta, si ya se hizo."""
    r, v = _mesa(db, reserva_id, visita_id)
    return {
        "reserva_id": r.id if r else None,
        "visita_id": v.id if v else None,
        "cliente_id": v.cliente_id if v else r.cliente_id,
        "nombre": v.cliente.nombre if v else r.nombre,
        "fecha": v.fecha if v else r.fecha,
        "hora": r.hora if r else None,
        "mesa": (v.mesa if v else None) or (r.mesa if r else None),
        "personas": (v.personas if v else None) or (r.personas if r else None),
        "encuesta": _encuesta_de(db, r, v),
    }


@router.post("/encuestas", response_model=schemas.EncuestaOut, status_code=201)
def crear_encuesta(
    data: schemas.EncuestaIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
):
    def crear() -> int:
        r, v = _mesa(db, data.reserva_id, data.visita_id)
        if _encuesta_de(db, r, v):
            raise ApiError(409, "Esta mesa ya tiene la encuesta hecha", "encuesta_hecha")
        e = models.Encuesta(
            **data.model_dump(exclude={"reserva_id", "visita_id"}),
            visita_id=v.id if v else None,
            reserva_id=None if v else r.id,
            fecha=v.fecha if v else r.fecha,
            autor_id=actor.id,
        )
        db.add(e)
        db.flush()
        actor.auditar(db, "crear", "encuesta", e.id)
        return e.id

    return idempotencia.ejecutar(db, request, actor.id, crear, lambda i: db.get(models.Encuesta, i))


@router.delete("/encuestas/{eid}", status_code=204)
def borrar_encuesta(eid: int, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """Para corregir una carga equivocada: la borra quien la hizo o un gerente, y se vuelve a hacer."""
    e = db.get(models.Encuesta, eid)
    if not e:
        raise no_encontrado("Encuesta")
    if e.autor_id != actor.id and not actor.puede("gerente"):
        raise sin_permiso()
    db.delete(e)
    actor.auditar(db, "borrar", "encuesta", eid)
    db.commit()


@router.get("/encuestas", response_model=schemas.EncuestasDia)
def encuestas_del_dia(
    fecha: date | None = None,
    db: Session = Depends(get_db),
    _: Actor = Depends(requiere("gerente")),
):
    """Resumen del día para el gerente: cuántas se hicieron, qué falló y cuánto se invitó."""
    fecha = fecha or hoy()
    encuestas = db.scalars(
        select(models.Encuesta)
        .where(models.Encuesta.fecha == fecha)
        .options(
            selectinload(models.Encuesta.visita).selectinload(models.Visita.cliente),
            selectinload(models.Encuesta.reserva),
        )
        .order_by(models.Encuesta.creado, models.Encuesta.id)
    ).all()
    items = []
    for e in encuestas:
        if e.visita:
            mesa = {
                "nombre": e.visita.cliente.nombre,
                "mesa": e.visita.mesa,
                "cliente_id": e.visita.cliente_id,
            }
        else:
            mesa = {"nombre": e.reserva.nombre, "mesa": e.reserva.mesa, "cliente_id": e.reserva.cliente_id}
        items.append({**schemas.EncuestaOut.model_validate(e).model_dump(), **mesa})
    return {
        "fecha": fecha,
        "hechas": len(encuestas),
        "con_problemas": sum(1 for e in encuestas if not e.todo_bien),
        "total_invitado": sum((e.costo_invitado or Decimal(0) for e in encuestas), Decimal("0.00")),
        "encuestas": items,
    }
