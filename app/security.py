"""Tokens, PIN y CSRF.

- Los tokens de dispositivo y de sesión son aleatorios (256 bits). En la base se guarda solo su SHA-256.
- El PIN se pasa por HMAC con SECRET_KEY (pepper) y después por argon2: con un PIN de 4 a 6 dígitos,
  una copia de la base sola no alcanza para adivinarlos.
- CSRF: el token es un HMAC de SECRET_KEY sobre el token del dispositivo (o sobre un nonce previo
  al acceso). Nunca viaja en una cookie legible por JavaScript.
"""

import hashlib
import hmac
import itertools
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .config import settings

_ph = PasswordHasher()
_SECRET = settings.secret_key.encode()

# Prefijo __Host-: solo HTTPS, sin Domain, Path=/. Ningún subdominio puede pisarlas.
COOKIE_DISPOSITIVO = "__Host-crm_disp"
COOKIE_SESION = "__Host-crm_ses"
COOKIE_PRE = "__Host-crm_pre"


def nuevo_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _pepper(pin: str) -> str:
    return hmac.new(_SECRET, b"pin:" + pin.encode(), hashlib.sha256).hexdigest()


def hash_pin(pin: str) -> str:
    return _ph.hash(_pepper(pin))


def verificar_pin(pin: str, pin_hash: str) -> bool:
    try:
        return _ph.verify(pin_hash, _pepper(pin))
    except (VerificationError, InvalidHashError):
        return False


# hash de un PIN imposible, para tardar lo mismo cuando el usuario no existe
PIN_HASH_FALSO = hash_pin("x-no-es-un-pin")


def problema_pin(pin: str) -> str | None:
    """Devuelve el motivo si el PIN no sirve, o None si está bien."""
    if not re.fullmatch(r"\d{4,6}", pin or ""):
        return "El PIN tiene que tener de 4 a 6 números"
    if len(set(pin)) == 1:
        return "El PIN no puede ser un mismo número repetido"
    digitos = [int(c) for c in pin]
    pasos = {b - a for a, b in itertools.pairwise(digitos)}
    if pasos in ({1}, {-1}):
        return "El PIN no puede ser una secuencia (1234, 4321…)"
    return None


def csrf_para(valor: str, proposito: str) -> str:
    return hmac.new(_SECRET, f"csrf:{proposito}:{valor}".encode(), hashlib.sha256).hexdigest()


def csrf_valido(recibido: str | None, valor: str | None, proposito: str) -> bool:
    if not recibido or not valor:
        return False
    return hmac.compare_digest(recibido, csrf_para(valor, proposito))


def clave_restaurante_ok(clave: str) -> bool:
    return hmac.compare_digest(clave.encode(), settings.access_key.encode())


def hash_ip(ip: str | None) -> str:
    # para limitar intentos sin guardar la IP
    return hmac.new(_SECRET, f"ip:{ip or '-'}".encode(), hashlib.sha256).hexdigest()[:32]
