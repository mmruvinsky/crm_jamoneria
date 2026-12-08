from sqlalchemy.orm import Session

from . import models


def registrar(
    db: Session,
    accion: str,
    entidad: str,
    entidad_id: int | None = None,
    *,
    usuario_id: int | None = None,
    dispositivo_id: int | None = None,
    detalle: str | None = None,
) -> None:
    """Agrega un registro a la sesión de base (se guarda con el commit de la operación).

    `detalle` es solo para datos no personales, por ejemplo "fusionada con #12" o "rol: gerente".
    """
    db.add(
        models.Auditoria(
            accion=accion,
            entidad=entidad,
            entidad_id=entidad_id,
            usuario_id=usuario_id,
            dispositivo_id=dispositivo_id,
            detalle=detalle[:200] if detalle else None,
        )
    )
