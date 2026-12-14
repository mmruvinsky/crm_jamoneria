"""Página pública de la encuesta por WhatsApp: /e/<token>.

Sin login ni JavaScript. El token (al azar, 128 bits) es la única llave: se guarda solo su hash,
vence a los 7 días y sirve para una sola respuesta. La página no muestra ningún dato del cliente,
así que si reenvía el link no se filtra nada. El token no queda en los logs (ver main.py).
"""

import html
import re
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auditoria, models, schemas
from ..config import settings
from ..db import ahora, get_db
from ..security import hash_token

router = APIRouter()
PLANTILLA = (Path(__file__).parent.parent / "templates" / "opinion.html").read_text(encoding="utf-8")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")

ESCALA = [("excelente", "Excelente"), ("buena", "Buena"), ("regular", "Regular"), ("mala", "Mala")]
PREGUNTAS = [
    ("experiencia", "Su experiencia en la jamonería", ESCALA),
    ("vinos", "Vinos y maridaje", [*ESCALA, ("no_tomo", "No tomé vino")]),
    ("ambiente", "Ambiente (música, temperatura, comodidad)", ESCALA),
    ("volveria", "¿Volvería a visitarnos?", [("si", "Sí, seguro"), ("tal_vez", "Tal vez"), ("no", "No")]),
]
e = html.escape


def _pagina(contenido: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        PLANTILLA.replace("{{contenido}}", contenido),
        status_code=status,
        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"},
    )


def _no_disponible() -> HTMLResponse:
    return _pagina(
        "<h1>Este link ya no está disponible</h1><p>Puede que haya vencido. ¡Gracias por visitarnos!</p>",
        status=404,
    )


def _baja_form(token: str) -> str:
    return (
        f'<form method="post" action="/e/{e(token)}/baja" class="op-baja">'
        '<button type="submit" class="op-link">No quiero recibir más mensajes</button></form>'
    )


def _gracias(token: str) -> HTMLResponse:
    resena = ""
    if settings.google_resena_url:
        resena = (
            "<p>¿Nos ayuda con una reseña? A otros les sirve para conocernos.</p>"
            f'<a class="op-btn" href="{e(settings.google_resena_url)}" target="_blank"'
            ' rel="noopener noreferrer">'
            "Dejar una reseña en Google</a>"
        )
    return _pagina(f"<h1>¡Muchas gracias!</h1><p>Recibimos su opinión.</p>{resena}{_baja_form(token)}")


def _formulario(token: str, valores: dict | None = None, error: str = "", status: int = 200) -> HTMLResponse:
    valores = valores or {}
    preguntas = ""
    for n, (campo, texto, opciones) in enumerate(PREGUNTAS):
        botones = "".join(
            f'<input type="radio" id="{campo}-{v}" name="{campo}" value="{v}"'
            f"{' required' if i == 0 else ''}{' checked' if valores.get(campo) == v else ''}>"
            f'<label for="{campo}-{v}">{e(t)}</label>'
            for i, (v, t) in enumerate(opciones)
        )
        preguntas += (
            f'<fieldset class="op-pregunta"><legend>{n + 1}. {e(texto)}</legend>'
            f'<div class="op-opciones">{botones}</div></fieldset>'
        )
    aviso = f'<p class="op-error" role="alert">{e(error)}</p>' if error else ""
    contenido = (
        "<h1>Gracias por visitarnos</h1>"
        "<p>Son 30 segundos. Su opinión nos ayuda a mejorar.</p>"
        f'{aviso}<form method="post" action="/e/{e(token)}" class="op-form">{preguntas}'
        '<label for="lo_mejor">5. ¿Qué fue lo que más le gustó? <span>(opcional)</span></label>'
        f'<input id="lo_mejor" name="lo_mejor" maxlength="300" placeholder="Ej: el jamón ibérico, el Malbec…"'
        f' value="{e(valores.get("lo_mejor") or "")}">'
        '<label for="mejorar">6. ¿Algo que podamos mejorar? <span>(opcional)</span></label>'
        f'<textarea id="mejorar" name="mejorar" maxlength="1000">{e(valores.get("mejorar") or "")}</textarea>'
        '<button type="submit" class="op-btn">Enviar</button></form>'
        f"{_baja_form(token)}"
    )
    return _pagina(contenido, status)


def _encuesta(db: Session, token: str) -> models.EncuestaWhatsapp | None:
    if not _TOKEN.fullmatch(token):
        return None
    return db.scalar(
        select(models.EncuestaWhatsapp).where(models.EncuestaWhatsapp.token_hash == hash_token(token))
    )


def _vigente(ew: models.EncuestaWhatsapp | None) -> bool:
    return bool(ew and ew.estado in ("enviada", "respondida") and ew.vence and ew.vence > ahora())


def _origen_ajeno(request: Request) -> bool:
    """Rechaza el envío desde otro sitio. Con Referrer-Policy no-referrer el navegador manda
    "Origin: null" en los formularios propios: eso se acepta (la llave es el token del link)."""
    origen = request.headers.get("origin")
    if not origen or origen == "null":
        return False
    return urlparse(origen).hostname not in settings.allowed_hosts


@router.get("/e/{token}", response_class=HTMLResponse)
def ver(token: str, db: Session = Depends(get_db)):
    ew = _encuesta(db, token)
    if not _vigente(ew):
        return _no_disponible()
    return _gracias(token) if ew.estado == "respondida" else _formulario(token)


@router.post("/e/{token}", response_class=HTMLResponse)
async def responder(token: str, request: Request, db: Session = Depends(get_db)):
    if _origen_ajeno(request):
        return _no_disponible()
    ew = _encuesta(db, token)
    if not _vigente(ew):
        return _no_disponible()
    if ew.estado == "respondida":  # doble toque en "Enviar"
        return _gracias(token)
    form = await request.form()
    valores = {k: str(form.get(k, ""))[:1000] for k in ("experiencia", "vinos", "ambiente", "volveria")}
    valores |= {
        "lo_mejor": str(form.get("lo_mejor", ""))[:300],
        "mejorar": str(form.get("mejorar", ""))[:1000],
    }
    try:
        datos = schemas.OpinionIn.model_validate(valores)
    except ValidationError:
        return _formulario(token, valores, "Marque una opción en cada pregunta, por favor.", status=422)
    for campo, valor in datos.model_dump().items():
        setattr(ew, campo, valor)
    ew.estado = "respondida"
    ew.respondida = ahora()
    auditoria.registrar(db, "editar", "encuesta_whatsapp", ew.id, detalle="respondida por el cliente")
    db.commit()
    return _gracias(token)


@router.post("/e/{token}/baja", response_class=HTMLResponse)
def baja(token: str, request: Request, db: Session = Depends(get_db)):
    """El cliente pide no recibir más mensajes: se le quita el consentimiento de WhatsApp.

    Vale aunque el link haya vencido: la baja siempre tiene que poder pedirse.
    """
    if _origen_ajeno(request):
        return _no_disponible()
    ew = _encuesta(db, token)
    if not ew or ew.estado == "omitida":
        return _no_disponible()
    c = ew.visita.cliente
    if c.consentimiento_whatsapp:
        c.consentimiento_whatsapp = False
        auditoria.registrar(db, "editar", "cliente", c.id, detalle="baja de WhatsApp desde la encuesta")
        db.commit()
    return _pagina("<h1>Listo</h1><p>No le vamos a enviar más mensajes por WhatsApp.</p>")
