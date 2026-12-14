"""Envíos idempotentes: la PWA manda un Idempotency-Key por formulario y, si reintenta, no se duplica."""

import re
from collections.abc import Callable
from datetime import timedelta

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models
from .db import ahora
from .errores import ApiError

_CLAVE = re.compile(r"[A-Za-z0-9_-]{8,64}")


def _clave(request: Request) -> str | None:
    clave = request.headers.get("idempotency-key")
    if clave is None:
        return None
    if not _CLAVE.fullmatch(clave):
        raise ApiError(422, "Idempotency-Key inválida", "idempotencia")
    return clave


def _previo(db: Session, usuario_id: int, clave: str, ruta: str) -> int | None:
    fila = db.scalar(
        select(models.Idempotencia).where(
            models.Idempotencia.usuario_id == usuario_id, models.Idempotencia.clave == clave
        )
    )
    if not fila:
        return None
    if fila.ruta != ruta:
        raise ApiError(422, "Idempotency-Key repetida en otra operación", "idempotencia")
    return fila.recurso_id


def ejecutar[T](
    db: Session,
    request: Request,
    usuario_id: int,
    crear: Callable[[], int],
    cargar: Callable[[int], T | None],
) -> T:
    """`crear` agrega y hace flush, y devuelve el id. Hace commit. Si la clave ya se usó, no crea nada."""
    ruta = f"{request.method} {request.url.path}"[:120]
    clave = _clave(request)

    def repetido() -> T | None:
        previo = _previo(db, usuario_id, clave, ruta) if clave else None
        if previo is None:
            return None
        obj = cargar(previo)
        if obj is None:
            raise ApiError(409, "Esto ya se había guardado y después se borró", "idempotencia_borrado")
        return obj

    if (obj := repetido()) is not None:
        return obj
    nuevo_id = crear()
    if clave:
        db.add(models.Idempotencia(usuario_id=usuario_id, clave=clave, ruta=ruta, recurso_id=nuevo_id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if (obj := repetido()) is not None:  # el mismo envío llegó dos veces a la vez
            return obj
        raise
    return cargar(nuevo_id)


def purgar_viejas(db: Session) -> None:
    db.execute(delete(models.Idempotencia).where(models.Idempotencia.creado < ahora() - timedelta(days=2)))
