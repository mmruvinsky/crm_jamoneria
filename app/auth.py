"""Dispositivo habilitado + persona logueada con PIN + rol."""

from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import auditoria, models
from .config import settings
from .db import ahora, get_db
from .errores import ApiError, sin_permiso
from .security import COOKIE_DISPOSITIVO, COOKIE_SESION, csrf_valido, hash_token

METODOS_SEGUROS = {"GET", "HEAD", "OPTIONS"}
JERARQUIA = {"mozo": 1, "gerente": 2, "dueno": 3}


def inactividad(dispositivo: models.Dispositivo) -> timedelta:
    minutos = (
        settings.inactividad_personal_min
        if dispositivo.tipo == "personal"
        else settings.inactividad_compartido_min
    )
    return timedelta(minutes=minutos)


def dispositivo_de(request: Request, db: Session) -> models.Dispositivo | None:
    token = request.cookies.get(COOKIE_DISPOSITIVO)
    if not token:
        return None
    return db.scalar(
        select(models.Dispositivo).where(
            models.Dispositivo.token_hash == hash_token(token), models.Dispositivo.revocado.is_(None)
        )
    )


def _origen_valido(request: Request) -> bool:
    origen = request.headers.get("origin")
    if not origen:
        return True  # los navegadores lo mandan en POST/PUT/DELETE; sin él, alcanza el token CSRF
    return urlparse(origen).hostname in settings.allowed_hosts


def get_dispositivo(request: Request, db: Session = Depends(get_db)) -> models.Dispositivo:
    d = dispositivo_de(request, db)
    if not d:
        raise ApiError(401, "Este dispositivo no está habilitado", "sin_dispositivo")
    if request.method not in METODOS_SEGUROS:
        token = request.cookies.get(COOKIE_DISPOSITIVO)
        if not _origen_valido(request) or not csrf_valido(request.headers.get("x-csrf-token"), token, "api"):
            raise ApiError(403, "La solicitud no es válida. Recargá la página.", "csrf")
    if ahora() - d.ultimo_uso > timedelta(minutes=5):
        d.ultimo_uso = ahora()
        db.commit()
    return d


@dataclass
class Actor:
    usuario: models.Usuario
    dispositivo: models.Dispositivo
    sesion: models.Sesion

    @property
    def id(self) -> int:
        return self.usuario.id

    @property
    def rol(self) -> str:
        return self.usuario.rol

    def puede(self, rol_minimo: str) -> bool:
        return JERARQUIA[self.usuario.rol] >= JERARQUIA[rol_minimo]

    def auditar(self, db: Session, accion: str, entidad: str, entidad_id: int | None = None, **kw):
        auditoria.registrar(
            db, accion, entidad, entidad_id, usuario_id=self.id, dispositivo_id=self.dispositivo.id, **kw
        )


def sesion_de(request: Request, db: Session, d: models.Dispositivo) -> models.Sesion | None:
    """Sesión válida de este dispositivo, o None. Borra la sesión si venció."""
    token = request.cookies.get(COOKIE_SESION)
    if not token:
        return None
    s = db.scalar(select(models.Sesion).where(models.Sesion.token_hash == hash_token(token)))
    if not s or s.dispositivo_id != d.id:
        return None
    t = ahora()
    if t > s.expira or t - s.ultima_actividad > inactividad(d) or not s.usuario.activo or s.usuario.eliminado:
        db.delete(s)
        db.commit()
        return None
    return s


def get_actor(
    request: Request, db: Session = Depends(get_db), d: models.Dispositivo = Depends(get_dispositivo)
) -> Actor:
    s = sesion_de(request, db, d)
    if not s:
        raise ApiError(401, "Ingresá con tu PIN", "sin_sesion")
    # cada pedido cuenta como actividad (con un mínimo de escrituras)
    if ahora() - s.ultima_actividad > timedelta(seconds=20):
        s.ultima_actividad = ahora()
        db.commit()
    return Actor(usuario=s.usuario, dispositivo=d, sesion=s)


def requiere(rol_minimo: str):
    def dep(actor: Actor = Depends(get_actor)) -> Actor:
        if not actor.puede(rol_minimo):
            raise sin_permiso()
        return actor

    return dep


# --- Límite de intentos ---------------------------------------------------------


def verificar_bloqueo(db: Session, clave: str) -> None:
    i = db.get(models.IntentoLogin, clave)
    if i and i.bloqueado_hasta and i.bloqueado_hasta > ahora():
        minutos = max(1, int((i.bloqueado_hasta - ahora()).total_seconds() // 60) + 1)
        raise ApiError(
            429,
            f"Demasiados intentos. Probá de nuevo en {minutos} minuto{'s' if minutos > 1 else ''}.",
            "bloqueado",
        )


def registrar_fallo(db: Session, clave: str, maximo: int | None = None) -> None:
    maximo = maximo or settings.login_max_intentos
    ventana = timedelta(minutes=settings.login_bloqueo_min)
    i = db.get(models.IntentoLogin, clave)
    t = ahora()
    if not i or t - i.primer_fallo > ventana:
        if i:
            db.delete(i)
            db.flush()
        i = models.IntentoLogin(clave=clave, fallos=0, primer_fallo=t)
        db.add(i)
    i.fallos += 1
    if i.fallos >= maximo:
        i.bloqueado_hasta = t + ventana
        i.fallos = 0
        i.primer_fallo = t


def limpiar_fallos(db: Session, clave: str) -> None:
    i = db.get(models.IntentoLogin, clave)
    if i:
        db.delete(i)
