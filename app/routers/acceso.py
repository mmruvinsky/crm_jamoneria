"""Habilitar un dispositivo (clave del restaurante) e ingresar con nombre + PIN."""

import html
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import auditoria, idempotencia, models, schemas
from ..auth import (
    Actor,
    dispositivo_de,
    get_actor,
    get_dispositivo,
    inactividad,
    limpiar_fallos,
    registrar_fallo,
    sesion_de,
    verificar_bloqueo,
)
from ..config import settings
from ..db import ahora, get_db
from ..errores import ApiError
from ..security import (
    COOKIE_DISPOSITIVO,
    COOKIE_PRE,
    COOKIE_SESION,
    PIN_HASH_FALSO,
    clave_restaurante_ok,
    csrf_para,
    csrf_valido,
    hash_ip,
    hash_token,
    nuevo_token,
    verificar_pin,
)
from ..util import hoy

router = APIRouter()
PLANTILLA = (Path(__file__).parent.parent / "templates" / "acceso.html").read_text(encoding="utf-8")
UN_ANIO = 400 * 24 * 3600  # máximo que aceptan los navegadores


def _cookie(resp: Response, nombre: str, valor: str, max_age: int, samesite: str = "lax") -> None:
    resp.set_cookie(nombre, valor, max_age=max_age, path="/", httponly=True, secure=True, samesite=samesite)


def _pagina(nonce: str, error: str = "", nombre: str = "", status: int = 200) -> HTMLResponse:
    cuerpo = (
        PLANTILLA.replace("{{csrf}}", html.escape(csrf_para(nonce, "acceso")))
        .replace("{{nombre}}", html.escape(nombre))
        .replace("{{error}}", f'<p class="error" role="alert">{html.escape(error)}</p>' if error else "")
    )
    r = HTMLResponse(cuerpo, status_code=status, headers={"Cache-Control": "no-store"})
    _cookie(r, COOKIE_PRE, nonce, 3600, samesite="strict")
    return r


@router.get("/acceso", response_class=HTMLResponse)
def acceso_form(request: Request, db: Session = Depends(get_db)):
    if dispositivo_de(request, db):
        return RedirectResponse("/", status_code=303)
    return _pagina(request.cookies.get(COOKIE_PRE) or nuevo_token())


@router.post("/acceso")
def acceso(
    request: Request,
    clave: str = Form("", max_length=200),
    nombre: str = Form("", max_length=60),
    csrf: str = Form("", max_length=100),
    db: Session = Depends(get_db),
):
    nonce = request.cookies.get(COOKIE_PRE)
    nombre = " ".join(nombre.split())[:60]
    if not csrf_valido(csrf, nonce, "acceso"):
        return _pagina(nuevo_token(), "La página venció. Probá de nuevo.", nombre, status=403)
    clave_ip = "estacion:" + hash_ip(request.client.host if request.client else None)
    try:
        verificar_bloqueo(db, clave_ip)
    except ApiError as e:
        return _pagina(nonce, e.detail, nombre, status=429)
    if not clave_restaurante_ok(clave):
        registrar_fallo(db, clave_ip)
        auditoria.registrar(db, "login_fallido", "dispositivo")
        db.commit()
        return _pagina(nonce, "Clave incorrecta", nombre, status=401)
    limpiar_fallos(db, clave_ip)
    token = nuevo_token()
    d = models.Dispositivo(nombre=nombre or "Estación", tipo="compartido", token_hash=hash_token(token))
    db.add(d)
    db.flush()
    auditoria.registrar(db, "crear", "dispositivo", d.id, dispositivo_id=d.id)
    db.commit()
    r = RedirectResponse("/", status_code=303)
    _cookie(r, COOKIE_DISPOSITIVO, token, UN_ANIO)
    r.delete_cookie(COOKIE_PRE, path="/", secure=True, httponly=True, samesite="strict")
    return r


# --- Sesión con PIN -------------------------------------------------------------


def _usuario_json(u: models.Usuario) -> dict:
    return {"id": u.id, "nombre": u.nombre, "rol": u.rol}


@router.get("/api/estado")
def estado(request: Request, db: Session = Depends(get_db), d: models.Dispositivo = Depends(get_dispositivo)):
    """Lo que la PWA necesita para arrancar: quién está, token CSRF, fecha y zona del restaurante."""
    s = sesion_de(request, db, d)
    return {
        "dispositivo": {"id": d.id, "nombre": d.nombre, "tipo": d.tipo},
        "usuario": _usuario_json(s.usuario) if s else None,
        "csrf": csrf_para(request.cookies[COOKIE_DISPOSITIVO], "api"),
        "hoy": hoy().isoformat(),
        "tz": settings.tz,
        "inactividad_min": int(inactividad(d).total_seconds() // 60),
    }


@router.get("/api/sesion/usuarios", response_model=list[schemas.UsuarioPublico])
def usuarios_para_ingresar(db: Session = Depends(get_db), _: models.Dispositivo = Depends(get_dispositivo)):
    return db.scalars(
        select(models.Usuario)
        .where(models.Usuario.activo.is_(True), models.Usuario.eliminado.is_(None))
        .order_by(models.Usuario.nombre)
    ).all()


@router.post("/api/sesion")
def ingresar(
    data: schemas.LoginIn,
    db: Session = Depends(get_db),
    d: models.Dispositivo = Depends(get_dispositivo),
):
    clave_usuario = f"pin:{data.usuario_id}"
    clave_disp = f"pin-disp:{d.id}"
    verificar_bloqueo(db, clave_usuario)
    verificar_bloqueo(db, clave_disp)
    u = db.get(models.Usuario, data.usuario_id)
    valido = u is not None and u.activo and u.eliminado is None
    # se verifica siempre un hash, así la respuesta tarda lo mismo exista o no el usuario
    pin_ok = verificar_pin(data.pin, u.pin_hash if valido else PIN_HASH_FALSO)
    if not (valido and pin_ok):
        registrar_fallo(db, clave_usuario)
        registrar_fallo(db, clave_disp, maximo=settings.login_max_intentos * 3)
        auditoria.registrar(
            db, "login_fallido", "usuario", data.usuario_id if valido else None, dispositivo_id=d.id
        )
        db.commit()
        raise ApiError(401, "PIN incorrecto", "pin_incorrecto")

    limpiar_fallos(db, clave_usuario)
    limpiar_fallos(db, clave_disp)
    # en una estación entra una persona por vez: se cierra la sesión anterior del dispositivo
    db.execute(delete(models.Sesion).where(models.Sesion.dispositivo_id == d.id))
    db.execute(delete(models.Sesion).where(models.Sesion.expira < ahora()))
    idempotencia.purgar_viejas(db)
    token = nuevo_token()
    db.add(
        models.Sesion(
            token_hash=hash_token(token),
            usuario_id=u.id,
            dispositivo_id=d.id,
            expira=ahora() + timedelta(hours=settings.sesion_max_horas),
        )
    )
    auditoria.registrar(db, "login", "usuario", u.id, usuario_id=u.id, dispositivo_id=d.id)
    db.commit()
    r = Response(status_code=204)
    _cookie(r, COOKIE_SESION, token, settings.sesion_max_horas * 3600)
    return r


@router.delete("/api/sesion", status_code=204)
def salir(request: Request, db: Session = Depends(get_db), d: models.Dispositivo = Depends(get_dispositivo)):
    s = sesion_de(request, db, d)
    if s:
        db.delete(s)
        db.commit()
    r = Response(status_code=204)
    r.delete_cookie(COOKIE_SESION, path="/", secure=True, httponly=True, samesite="lax")
    return r


@router.get("/api/yo")
def yo(actor: Actor = Depends(get_actor)):
    return _usuario_json(actor.usuario)
