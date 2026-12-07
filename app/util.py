import os
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.getenv("APP_TZ", "America/Argentina/San_Juan"))


def hoy() -> date:
    return datetime.now(TZ).date()


def normalizar_telefono(tel: str | None) -> str | None:
    """Deja solo dígitos y se queda con los últimos 10 (código de área + número en Argentina).

    Así "+54 9 264 412-3456", "0264 15 412 3456" y "2644123456" terminan iguales
    en la mayoría de los casos.
    """
    if not tel:
        return None
    d = re.sub(r"\D", "", tel)
    if not d:
        return None
    if d.startswith("54"):
        d = d[2:]
    if d.startswith("9") and len(d) == 11:
        d = d[1:]
    if d.startswith("0"):
        d = d[1:]
    # quitar el "15" de celulares viejos: 264 15 4123456 -> 2644123456
    m = re.fullmatch(r"(\d{2,4})15(\d{6,8})", d)
    if m and len(m.group(1) + m.group(2)) == 10:
        d = m.group(1) + m.group(2)
    return d[-10:]


def dias_hasta_aniversario(fecha: date | None, desde: date) -> int | None:
    """Días hasta la próxima ocurrencia de esa fecha (cumpleaños o aniversario)."""
    if not fecha:
        return None
    try:
        prox = fecha.replace(year=desde.year)
    except ValueError:  # 29 de febrero
        prox = date(desde.year, 3, 1)
    if prox < desde:
        try:
            prox = fecha.replace(year=desde.year + 1)
        except ValueError:
            prox = date(desde.year + 1, 3, 1)
    return (prox - desde).days
