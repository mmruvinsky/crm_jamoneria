"""Administración: solo el dueño."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from .. import models, schemas
from ..auth import Actor, requiere
from ..db import ahora, get_db
from ..errores import ApiError, no_encontrado
from ..security import hash_pin, problema_pin

router = APIRouter(prefix="/api/admin")
solo_dueno = requiere("dueno")


def _validar_pin(pin: str) -> None:
    if motivo := problema_pin(pin):
        raise ApiError(422, motivo, "pin_invalido")


def _duenos_activos(db: Session) -> int:
    return db.scalar(
        select(func.count()).where(
            models.Usuario.rol == "dueno", models.Usuario.activo.is_(True), models.Usuario.eliminado.is_(None)
        )
    )


def _usuario_o_404(db: Session, uid: int) -> models.Usuario:
    u = db.get(models.Usuario, uid)
    if not u or u.eliminado:
        raise no_encontrado("Usuario")
    return u


def _commit_nombre(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise ApiError(409, "Ya hay una persona con ese nombre", "nombre_duplicado") from e


@router.get("/usuarios", response_model=list[schemas.UsuarioOut])
def listar_usuarios(db: Session = Depends(get_db), _: Actor = Depends(solo_dueno)):
    return db.scalars(
        select(models.Usuario)
        .where(models.Usuario.eliminado.is_(None))
        .order_by(models.Usuario.activo.desc(), models.Usuario.nombre)
    ).all()


@router.post("/usuarios", response_model=schemas.UsuarioOut, status_code=201)
def crear_usuario(
    data: schemas.UsuarioCrear, db: Session = Depends(get_db), actor: Actor = Depends(solo_dueno)
):
    _validar_pin(data.pin)
    u = models.Usuario(nombre=data.nombre, rol=data.rol, pin_hash=hash_pin(data.pin), activo=True)
    db.add(u)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise ApiError(409, "Ya hay una persona con ese nombre", "nombre_duplicado") from e
    actor.auditar(db, "crear", "usuario", u.id, detalle=f"rol: {u.rol}")
    _commit_nombre(db)
    return u


@router.put("/usuarios/{uid}", response_model=schemas.UsuarioOut)
def editar_usuario(
    uid: int, data: schemas.UsuarioEditar, db: Session = Depends(get_db), actor: Actor = Depends(solo_dueno)
):
    u = _usuario_o_404(db, uid)
    deja_de_ser_dueno = u.rol == "dueno" and u.activo and (data.rol != "dueno" or not data.activo)
    if deja_de_ser_dueno and _duenos_activos(db) <= 1:
        raise ApiError(409, "Tiene que quedar al menos un dueño activo", "ultimo_dueno")
    cambios = []
    if data.rol != u.rol:
        cambios.append(f"rol: {data.rol}")
    if data.activo != u.activo:
        cambios.append("activo" if data.activo else "desactivado")
    u.nombre, u.rol, u.activo = data.nombre, data.rol, data.activo
    if data.pin:
        _validar_pin(data.pin)
        u.pin_hash = hash_pin(data.pin)
        cambios.append("PIN nuevo")
    if not u.activo or data.pin:
        db.execute(delete(models.Sesion).where(models.Sesion.usuario_id == uid))
    actor.auditar(db, "editar", "usuario", uid, detalle=", ".join(cambios) or None)
    _commit_nombre(db)
    return u


@router.delete("/usuarios/{uid}", status_code=204)
def eliminar_usuario(uid: int, db: Session = Depends(get_db), actor: Actor = Depends(solo_dueno)):
    """Saca a la persona del equipo: no puede entrar ni aparece en listados, y su PIN se borra.

    La fila queda para que su nombre siga en las notas, visitas, leyendas y auditoría.
    """
    u = _usuario_o_404(db, uid)
    if u.id == actor.id:
        raise ApiError(409, "No podés eliminarte a vos mismo", "eliminarse")
    if u.rol == "dueno" and u.activo and _duenos_activos(db) <= 1:
        raise ApiError(409, "Tiene que quedar al menos un dueño activo", "ultimo_dueno")
    u.eliminado = ahora()
    u.activo = False
    u.pin_hash = "!eliminado"  # no es un hash válido: ningún PIN coincide
    db.execute(delete(models.Sesion).where(models.Sesion.usuario_id == uid))
    actor.auditar(db, "borrar", "usuario", uid)
    db.commit()


@router.get("/dispositivos", response_model=list[schemas.DispositivoOut])
def listar_dispositivos(db: Session = Depends(get_db), _: Actor = Depends(solo_dueno)):
    return db.scalars(
        select(models.Dispositivo).order_by(
            models.Dispositivo.revocado.is_not(None), models.Dispositivo.nombre
        )
    ).all()


def _dispositivo_o_404(db: Session, did: int) -> models.Dispositivo:
    d = db.get(models.Dispositivo, did)
    if not d:
        raise no_encontrado("Dispositivo")
    return d


@router.put("/dispositivos/{did}", response_model=schemas.DispositivoOut)
def editar_dispositivo(
    did: int,
    data: schemas.DispositivoEditar,
    db: Session = Depends(get_db),
    actor: Actor = Depends(solo_dueno),
):
    d = _dispositivo_o_404(db, did)
    d.nombre, d.tipo = data.nombre, data.tipo
    actor.auditar(db, "editar", "dispositivo", did, detalle=f"tipo: {d.tipo}")
    db.commit()
    return d


@router.post("/dispositivos/{did}/revocar", response_model=schemas.DispositivoOut)
def revocar_dispositivo(did: int, db: Session = Depends(get_db), actor: Actor = Depends(solo_dueno)):
    d = _dispositivo_o_404(db, did)
    if not d.revocado:
        d.revocado = ahora()
        db.execute(delete(models.Sesion).where(models.Sesion.dispositivo_id == did))
        actor.auditar(db, "revocar", "dispositivo", did)
        db.commit()
    return d


@router.get("/auditoria", response_model=list[schemas.AuditoriaOut])
def ver_auditoria(
    offset: int = Query(0, ge=0),
    limite: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: Actor = Depends(solo_dueno),
):
    return db.scalars(
        select(models.Auditoria)
        .options(selectinload(models.Auditoria.usuario))
        .order_by(models.Auditoria.id.desc())
        .offset(offset)
        .limit(limite)
    ).all()
