"""Seguimiento del día siguiente: encuestas por WhatsApp para enviar y clientes para llamar."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import models, schemas, whatsapp
from ..auth import Actor, get_actor, requiere
from ..config import settings
from ..db import ahora, get_db
from ..errores import ApiError, no_encontrado
from ..util import hoy

router = APIRouter(prefix="/api/seguimiento")


def _item(v: models.Visita, motivo: str | None = None, con_telefono: bool = False) -> dict:
    return {
        "visita_id": v.id, "cliente_id": v.cliente_id, "nombre": v.cliente.nombre, "fecha": v.fecha,
        "mesa": v.mesa, "telefono": v.cliente.telefono if con_telefono else None, "motivo": motivo,
    }  # fmt: skip


def _visita_o_404(db: Session, vid: int) -> models.Visita:
    v = db.get(models.Visita, vid)
    if not v:
        raise no_encontrado("Visita")
    return v


@router.get("", response_model=schemas.Seguimiento)
def seguimiento(db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """Lo que hay que hacer hoy con los clientes de los días anteriores.

    `para_llamar` (con teléfono) es solo para gerente o dueño.
    """
    h = hoy()
    return {
        "automatico": settings.whatsapp_automatico,
        "para_enviar": [_item(v) for v in whatsapp.para_enviar(db, h)],
        "para_llamar": [_item(p.visita, p.motivo, con_telefono=True) for p in whatsapp.para_llamar(db, h)]
        if actor.puede("gerente")
        else [],
    }


@router.post("/{vid}/enviar", response_model=schemas.EnvioWhatsapp)
def enviar(vid: int, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """Arma el mensaje con un link nuevo y lo marca como enviado. La PWA abre WhatsApp con él.

    Si se toca dos veces, el link anterior deja de servir: vale el último que se mandó.
    """
    v = _visita_o_404(db, vid)
    if motivo := whatsapp.motivo_para_no_enviar(v, hoy()):
        raise ApiError(409, motivo, "no_se_envia")
    token = whatsapp.preparar(db, v, "manual", actor.id)
    actor.auditar(db, "crear", "encuesta_whatsapp", v.encuesta_whatsapp.id, detalle="un toque")
    db.commit()
    texto = whatsapp.texto(v.cliente.nombre, v.fecha, hoy(), token)
    return {"link": whatsapp.link_whatsapp(whatsapp.numero(v.cliente.telefono_norm), texto), "texto": texto}


@router.post("/{vid}/omitir", status_code=204)
def omitir(vid: int, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """No mandarle la encuesta a esta visita (sale de la lista)."""
    v = _visita_o_404(db, vid)
    ew = v.encuesta_whatsapp
    if ew and ew.estado == "respondida":
        raise ApiError(409, "Ya respondió la encuesta", "no_se_envia")
    ew = ew or models.EncuestaWhatsapp(visita=v)
    ew.estado, ew.token_hash, ew.vence = "omitida", None, None
    db.add(ew)
    db.flush()
    actor.auditar(db, "editar", "encuesta_whatsapp", ew.id, detalle="omitida")
    db.commit()


@router.post("/{vid}/llamado", status_code=204)
def llamado(vid: int, db: Session = Depends(get_db), actor: Actor = Depends(requiere("gerente"))):
    """El gerente ya llamó al cliente: sale de "Para llamar"."""
    v = _visita_o_404(db, vid)
    ew = v.encuesta_whatsapp or models.EncuestaWhatsapp(visita=v, estado="omitida")
    ew.llamado = ahora()
    ew.llamado_por_id = actor.id
    db.add(ew)
    db.flush()
    actor.auditar(db, "editar", "encuesta_whatsapp", ew.id, detalle="llamado")
    db.commit()
