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


def _url_publica(dominio: str, hosts: list[str]) -> str:
    """Base de los links que se mandan por WhatsApp (https://crm.tudominio.com.ar)."""
    if "://" in dominio:
        return dominio.rstrip("/")
    return f"https://{dominio or hosts[0]}".rstrip("/")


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
    url_publica: str
    google_resena_url: str
    whatsapp_token: str
    whatsapp_phone_id: str
    whatsapp_plantilla: str
    whatsapp_idioma: str
    whatsapp_api_version: str

    @property
    def produccion(self) -> bool:
        return self.env not in ("development", "test")

    @property
    def whatsapp_automatico(self) -> bool:
        """Con la API de Meta configurada, las encuestas del día siguiente salen solas."""
        return bool(self.whatsapp_token and self.whatsapp_phone_id)


def cargar() -> Config:
    env = os.getenv("APP_ENV", "production").strip().lower()
    dominio = os.getenv("DOMINIO", "").strip()
    hosts = _hosts(dominio, os.getenv("ALLOWED_HOSTS", ""))
    cfg = Config(
        env=env,
        database_url=os.getenv("DATABASE_URL", "").strip(),
        access_key=os.getenv("ACCESS_KEY", ""),
        secret_key=os.getenv("SECRET_KEY", ""),
        allowed_hosts=hosts,
        tz=os.getenv("APP_TZ", "America/Argentina/San_Juan"),
        inactividad_compartido_min=_int("INACTIVIDAD_COMPARTIDO_MIN", 10),
        inactividad_personal_min=_int("INACTIVIDAD_PERSONAL_MIN", 480),
        sesion_max_horas=_int("SESION_MAX_HORAS", 16),
        login_max_intentos=_int("LOGIN_MAX_INTENTOS", 5),
        login_bloqueo_min=_int("LOGIN_BLOQUEO_MIN", 15),
        url_publica=_url_publica(dominio, hosts),
        google_resena_url=os.getenv("GOOGLE_RESENA_URL", "").strip(),
        whatsapp_token=os.getenv("WHATSAPP_TOKEN", "").strip(),
        whatsapp_phone_id=os.getenv("WHATSAPP_PHONE_ID", "").strip(),
        whatsapp_plantilla=os.getenv("WHATSAPP_PLANTILLA", "encuesta_visita").strip(),
        whatsapp_idioma=os.getenv("WHATSAPP_IDIOMA", "es_AR").strip(),
        whatsapp_api_version=os.getenv("WHATSAPP_API_VERSION", "v23.0").strip(),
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
    if cfg.google_resena_url and not cfg.google_resena_url.startswith("https://"):
        faltan.append("GOOGLE_RESENA_URL (tiene que empezar con https://)")
    if bool(cfg.whatsapp_token) != bool(cfg.whatsapp_phone_id):
        faltan.append("WHATSAPP_TOKEN y WHATSAPP_PHONE_ID (van los dos juntos)")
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
