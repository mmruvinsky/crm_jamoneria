"""Encuesta por WhatsApp del día siguiente: a quién se le manda, el mensaje y el envío.

Dos formas de enviar, que conviven:
- Un toque: en "Hoy" el equipo toca "Enviar" y se abre WhatsApp con el mensaje escrito (wa.me).
- Automática: si está configurada la API oficial de Meta (WhatsApp Cloud API), el comando
  `python -m app.cli enviar-encuestas` (por cron) las manda solas con una plantilla aprobada.

Reglas para mandarla:
- La visita fue en los últimos DIAS_PARA_ENVIAR días (sin contar hoy).
- El cliente aceptó recibir WhatsApp y tiene un teléfono argentino de 10 dígitos.
- Si la encuesta de los 3 minutos de esa mesa tuvo un problema, no se manda: la llama el gerente.
- Como mucho una cada DIAS_ENTRE_ENCUESTAS días por cliente, para no cansar a los habituales.
"""

import json
import logging
import secrets
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import auditoria, models
from .config import settings
from .db import ahora
from .security import hash_token

log = logging.getLogger("crm.whatsapp")

DIAS_PARA_ENVIAR = 3
DIAS_ENTRE_ENCUESTAS = 30
DIAS_VALIDEZ_LINK = 7
DIAS_PARA_LLAMAR = 14
DIAS_SEMANA = ("el lunes", "el martes", "el miércoles", "el jueves", "el viernes", "el sábado", "el domingo")


class ErrorEnvio(RuntimeError):
    pass


def numero(telefono_norm: str | None) -> str | None:
    """Número para WhatsApp: celular argentino 54 9 + área + número."""
    if telefono_norm and len(telefono_norm) == 10 and telefono_norm.isdigit():
        return "549" + telefono_norm
    return None


def cuando(fecha: date, hoy: date) -> str:
    return "ayer" if fecha == hoy - timedelta(days=1) else DIAS_SEMANA[fecha.weekday()]


def primer_nombre(nombre: str) -> str:
    return (nombre.split() or ["!"])[0]


def link_encuesta(token: str) -> str:
    return f"{settings.url_publica}/e/{token}"


def texto(nombre: str, fecha: date, hoy: date, token: str) -> str:
    return (
        f"Hola {primer_nombre(nombre)}, gracias por visitarnos {cuando(fecha, hoy)} en MM Jamonería. "
        f"¿Nos regala 30 segundos para contarnos cómo le fue? {link_encuesta(token)}"
    )


def link_whatsapp(tel: str, mensaje: str) -> str:
    return f"https://wa.me/{tel}?text={quote(mensaje)}"


# --- A quién -----------------------------------------------------------------------------


def _visitas_recientes(db: Session, hoy: date, dias: int) -> list[models.Visita]:
    return db.scalars(
        select(models.Visita)
        .where(models.Visita.fecha >= hoy - timedelta(days=dias), models.Visita.fecha < hoy)
        .options(
            selectinload(models.Visita.cliente),
            selectinload(models.Visita.encuesta),
            selectinload(models.Visita.encuesta_whatsapp),
        )
        .order_by(models.Visita.fecha.desc(), models.Visita.id.desc())
    ).all()


def _encuestados_hace_poco(db: Session, hoy: date) -> set[int]:
    """Clientes que ya recibieron una encuesta en los últimos DIAS_ENTRE_ENCUESTAS días."""
    filas = db.scalars(
        select(models.Visita.cliente_id)
        .join(models.EncuestaWhatsapp)
        .where(
            models.EncuestaWhatsapp.estado.in_(("enviada", "respondida")),
            models.Visita.fecha >= hoy - timedelta(days=DIAS_ENTRE_ENCUESTAS),
        )
    )
    return set(filas)


def motivo_para_no_enviar(v: models.Visita, hoy: date) -> str | None:
    """Por qué no se le puede mandar la encuesta de esta visita (None: se puede)."""
    c = v.cliente
    if v.encuesta_whatsapp and v.encuesta_whatsapp.estado == "respondida":
        return "Ya respondió la encuesta"
    if not (hoy - timedelta(days=DIAS_PARA_ENVIAR) <= v.fecha < hoy):
        return "La encuesta se manda en los días siguientes a la visita"
    if not c.consentimiento_whatsapp:
        return "El cliente no aceptó recibir mensajes por WhatsApp"
    if not numero(c.telefono_norm):
        return "La ficha no tiene un celular argentino"
    if v.encuesta and not v.encuesta.todo_bien:
        return "La mesa tuvo un problema: la llama el gerente"
    return None


def para_enviar(db: Session, hoy: date) -> list[models.Visita]:
    ya = _encuestados_hace_poco(db, hoy)
    lista = []
    for v in _visitas_recientes(db, hoy, DIAS_PARA_ENVIAR):
        if v.encuesta_whatsapp or v.cliente_id in ya or motivo_para_no_enviar(v, hoy):
            continue
        ya.add(v.cliente_id)  # dos visitas en estos días: una sola encuesta, por la más reciente
        lista.append(v)
    return lista


@dataclass
class ParaLlamar:
    visita: models.Visita
    motivo: str


def _calif(valor: str | None) -> str:
    return {"excelente": "Excelente", "buena": "Buena", "regular": "Regular", "mala": "Mala"}.get(
        valor or "", ""
    )


def para_llamar(db: Session, hoy: date) -> list[ParaLlamar]:
    lista = []
    # mesas con problema en la encuesta de los 3 minutos (a esas no se les manda la de WhatsApp)
    for v in _visitas_recientes(db, hoy, DIAS_PARA_ENVIAR):
        e = v.encuesta
        if not (e and not e.todo_bien and v.cliente.telefono):
            continue
        if v.encuesta_whatsapp and v.encuesta_whatsapp.llamado:
            continue
        motivo = "En la mesa falló: " + ", ".join(e.problemas) + (f" ({e.plato})" if e.plato else "")
        lista.append(ParaLlamar(v, motivo))
    # respuestas por WhatsApp con mala experiencia o que no volverían
    respuestas = db.scalars(
        select(models.EncuestaWhatsapp)
        .where(
            models.EncuestaWhatsapp.estado == "respondida",
            models.EncuestaWhatsapp.llamado.is_(None),
            models.EncuestaWhatsapp.respondida >= ahora() - timedelta(days=DIAS_PARA_LLAMAR),
        )
        .options(selectinload(models.EncuestaWhatsapp.visita).selectinload(models.Visita.cliente))
        .order_by(models.EncuestaWhatsapp.respondida)
    ).all()
    for ew in respuestas:
        if not ew.requiere_llamado:
            continue
        partes = []
        if ew.experiencia in ("regular", "mala"):
            partes.append(f"calificó la experiencia como {_calif(ew.experiencia)}")
        if ew.volveria == "no":
            partes.append("respondió que no volvería")
        lista.append(ParaLlamar(ew.visita, "Por WhatsApp " + " y ".join(partes)))
    return lista


# --- Envío -----------------------------------------------------------------------------


def preparar(db: Session, v: models.Visita, canal: str, usuario_id: int | None) -> str:
    """Crea (o renueva) el link de la encuesta de esta visita y devuelve el token, sin hash."""
    token = secrets.token_urlsafe(16)  # 128 bits: link corto para WhatsApp
    ew = v.encuesta_whatsapp or models.EncuestaWhatsapp(visita=v)
    ew.estado = "enviada"
    ew.canal = canal
    ew.token_hash = hash_token(token)
    ew.enviada = ahora()
    ew.enviada_por_id = usuario_id
    ew.vence = ahora() + timedelta(days=DIAS_VALIDEZ_LINK)
    db.add(ew)
    db.flush()
    return token


def enviar_plantilla(tel: str, nombre: str, token: str) -> None:
    """Manda la plantilla aprobada por Meta. El cuerpo lleva {{1}} = nombre y el botón URL
    termina en /e/{{1}} = token. No se loguea la respuesta de Meta: puede traer el número."""
    url = f"https://graph.facebook.com/{settings.whatsapp_api_version}/{settings.whatsapp_phone_id}/messages"
    cuerpo = {
        "messaging_product": "whatsapp",
        "to": tel,
        "type": "template",
        "template": {
            "name": settings.whatsapp_plantilla,
            "language": {"code": settings.whatsapp_idioma},
            "components": [
                {"type": "body", "parameters": [{"type": "text", "text": primer_nombre(nombre)}]},
                {
                    "type": "button",
                    "sub_type": "url",
                    "index": "0",
                    "parameters": [{"type": "text", "text": token}],
                },
            ],
        },
    }
    pedido = urllib.request.Request(
        url,
        data=json.dumps(cuerpo).encode(),
        headers={"Authorization": f"Bearer {settings.whatsapp_token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(pedido, timeout=20) as r:  # noqa: S310 (URL fija de Meta)
            if r.status >= 300:
                raise ErrorEnvio(f"Meta respondió {r.status}")
    except urllib.error.HTTPError as e:
        raise ErrorEnvio(f"Meta respondió {e.code}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ErrorEnvio(f"Sin conexión con Meta ({type(e).__name__})") from None


def enviar_automaticas(db: Session, hoy: date, enviar=enviar_plantilla) -> tuple[int, int]:
    """Manda las pendientes por la API. Devuelve (enviadas, fallidas). Las que fallan quedan
    en "Hoy" para mandarlas con un toque."""
    enviadas = fallidas = 0
    for v in para_enviar(db, hoy):
        token = preparar(db, v, "api", None)
        try:
            enviar(numero(v.cliente.telefono_norm), v.cliente.nombre, token)
        except ErrorEnvio as e:
            db.rollback()
            fallidas += 1
            log.warning("No se pudo mandar la encuesta de la visita #%s: %s", v.id, e)
            continue
        auditoria.registrar(db, "crear", "encuesta_whatsapp", v.encuesta_whatsapp.id, detalle="automática")
        db.commit()
        enviadas += 1
    return enviadas, fallidas
