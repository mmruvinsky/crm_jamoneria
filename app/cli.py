"""Comandos de consola.

    python -m app.cli crear-dueno [--nombre "Miguel"]
    python -m app.cli enviar-encuestas      (por cron, una vez por día)

No hay usuarios ni claves por defecto: el primer dueño se crea acá.
En Docker: docker compose exec app python -m app.cli crear-dueno
"""

import argparse
import getpass
import sys

from sqlalchemy.exc import IntegrityError

from . import auditoria, models, whatsapp
from .config import settings
from .db import SessionLocal
from .security import hash_pin, problema_pin
from .util import hoy


def crear_usuario(nombre: str, pin: str, rol: str = "dueno") -> models.Usuario:
    nombre = " ".join(nombre.split())
    if not nombre or len(nombre) > 80:
        raise ValueError("El nombre tiene que tener entre 1 y 80 caracteres")
    if motivo := problema_pin(pin):
        raise ValueError(motivo)
    with SessionLocal() as db:
        u = models.Usuario(nombre=nombre, rol=rol, pin_hash=hash_pin(pin), activo=True)
        db.add(u)
        try:
            db.flush()
        except IntegrityError as e:
            raise ValueError("Ya hay una persona con ese nombre") from e
        auditoria.registrar(db, "crear", "usuario", u.id, detalle=f"rol: {rol} (consola)")
        db.commit()
        return u


def _crear_dueno(args) -> int:
    nombre = args.nombre or input("Nombre del dueño: ")
    pin = getpass.getpass("PIN (4 a 6 números): ")
    if pin != getpass.getpass("Repetí el PIN: "):
        print("Los PIN no coinciden.", file=sys.stderr)
        return 1
    try:
        u = crear_usuario(nombre, pin, "dueno")
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    print(
        f"Listo: {u.nombre} (dueño, #{u.id}). Habilitá una estación con la clave del restaurante e ingresá."
    )
    return 0


def _enviar_encuestas(_args) -> int:
    """Manda por la API de Meta las encuestas del día siguiente que estén pendientes."""
    if not settings.whatsapp_automatico:
        print(
            "La API de WhatsApp no está configurada (WHATSAPP_TOKEN y WHATSAPP_PHONE_ID): no se manda nada."
        )
        return 0
    with SessionLocal() as db:
        enviadas, fallidas = whatsapp.enviar_automaticas(db, hoy())
    print(
        f"Encuestas enviadas: {enviadas}. Fallidas: {fallidas} (quedan en Hoy para mandarlas con un toque)."
    )
    return 1 if fallidas and not enviadas else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("crear-dueno", help="crea un usuario con rol dueño")
    c.add_argument("--nombre")
    sub.add_parser(
        "enviar-encuestas", help="manda las encuestas por WhatsApp del día siguiente (API de Meta)"
    )
    args = p.parse_args(argv)
    if args.comando == "crear-dueno":
        return _crear_dueno(args)
    if args.comando == "enviar-encuestas":
        return _enviar_encuestas(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
