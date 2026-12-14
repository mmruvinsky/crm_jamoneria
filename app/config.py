"""Configuración leída del entorno.

En producción (APP_ENV distinto de "development" o "test") la app no arranca si falta
un secreto obligatorio: es preferible no levantar a levantar abierta.
"""

import os
from dataclasses import dataclass
from urllib.parse import urlparse


class ConfigError(RuntimeError):
    pass


def _int(nombre: str, defecto: int) -> int:
    valor = os.getenv(nombre, "").strip()
    if not valor:
        return defecto
    try:
        return int(valor)
    except ValueError as e:
        raise ConfigError(f"{nombre} tiene que ser un número entero") from e


def _hosts(dominio: str, extra: str) -> list[str]:
    hosts = []
    if dominio:
        host = urlparse(dominio if "://" in dominio else f"//{dominio}").hostname
        if host:
            hosts.append(host)
    hosts += [h.strip() for h in extra.split(",") if h.strip()]
    # el healthcheck del contenedor entra por localhost
    return [*dict.fromkeys([*hosts, "localhost", "127.0.0.1"])]


@dataclass(frozen=True)
class Config:
    env: str
    database_url: str
    access_key: str
    secret_key: str
    allowed_hosts: list[str]
    tz: str
    inactividad_compartido_min: int
    inactividad_personal_min: int
    sesion_max_horas: int
    login_max_intentos: int
    login_bloqueo_min: int

    @property
    def produccion(self) -> bool:
        return self.env not in ("development", "test")


def cargar() -> Config:
    env = os.getenv("APP_ENV", "production").strip().lower()
    cfg = Config(
        env=env,
        database_url=os.getenv("DATABASE_URL", "").strip(),
        access_key=os.getenv("ACCESS_KEY", ""),
        secret_key=os.getenv("SECRET_KEY", ""),
        allowed_hosts=_hosts(os.getenv("DOMINIO", ""), os.getenv("ALLOWED_HOSTS", "")),
        tz=os.getenv("APP_TZ", "America/Argentina/San_Juan"),
        inactividad_compartido_min=_int("INACTIVIDAD_COMPARTIDO_MIN", 10),
        inactividad_personal_min=_int("INACTIVIDAD_PERSONAL_MIN", 480),
        sesion_max_horas=_int("SESION_MAX_HORAS", 16),
        login_max_intentos=_int("LOGIN_MAX_INTENTOS", 5),
        login_bloqueo_min=_int("LOGIN_BLOQUEO_MIN", 15),
    )
    validar(cfg)
    return cfg


def validar(cfg: Config) -> None:
    faltan = []
    if not cfg.database_url and cfg.produccion:
        faltan.append("DATABASE_URL")
    if len(cfg.access_key) < 12:
        faltan.append("ACCESS_KEY (12 caracteres o más)")
    if len(cfg.secret_key) < 32:
        faltan.append("SECRET_KEY (32 caracteres o más)")
    if cfg.produccion and cfg.allowed_hosts == ["localhost", "127.0.0.1"]:
        faltan.append("DOMINIO o ALLOWED_HOSTS")
    if faltan:
        raise ConfigError("Falta configurar: " + ", ".join(faltan) + ". La app no arranca sin esto.")
    for nombre, valor in (
        ("INACTIVIDAD_COMPARTIDO_MIN", cfg.inactividad_compartido_min),
        ("INACTIVIDAD_PERSONAL_MIN", cfg.inactividad_personal_min),
        ("SESION_MAX_HORAS", cfg.sesion_max_horas),
        ("LOGIN_MAX_INTENTOS", cfg.login_max_intentos),
        ("LOGIN_BLOQUEO_MIN", cfg.login_bloqueo_min),
    ):
        if valor < 1:
            raise ConfigError(f"{nombre} tiene que ser mayor que 0")


settings = cargar()
