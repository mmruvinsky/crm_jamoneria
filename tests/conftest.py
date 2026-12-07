"""Base de tests: corre contra SQLite por defecto o contra PostgreSQL con TEST_DATABASE_URL.

La base se arma con las migraciones de Alembic (no con create_all), así los tests también
prueban la migración.
"""

import os
import re
from pathlib import Path

os.environ.update(
    {
        "APP_ENV": "test",
        "ACCESS_KEY": "clave-del-restaurante-de-test",
        "SECRET_KEY": "s" * 48,
        "DATABASE_URL": os.getenv("TEST_DATABASE_URL", "sqlite:///./test.db"),
        "ALLOWED_HOSTS": "testserver",
    }
)

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.cli import crear_usuario
from app.db import Base, engine
from app.main import app

RAIZ = Path(__file__).parent.parent
CLAVE = os.environ["ACCESS_KEY"]
PINES = {"dueno": "2580", "gerente": "1357", "mozo": "8642"}


def _base_limpia() -> None:
    if engine.dialect.name == "sqlite":
        engine.dispose()
        archivo = engine.url.database
        if archivo and os.path.exists(archivo):
            os.remove(archivo)
    else:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))


@pytest.fixture(scope="session", autouse=True)
def esquema():
    _base_limpia()
    cfg = Config(str(RAIZ / "alembic.ini"))
    cfg.set_main_option("script_location", str(RAIZ / "alembic"))
    command.upgrade(cfg, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def vaciar_tablas():
    yield
    with engine.begin() as conn:
        for tabla in reversed(Base.metadata.sorted_tables):
            conn.execute(tabla.delete())


def nuevo_cliente() -> TestClient:
    # https: las cookies son Secure y con prefijo __Host-
    return TestClient(app, base_url="https://testserver")


def habilitar(c: TestClient, nombre: str = "Salón") -> TestClient:
    html = c.get("/acceso").text
    csrf = re.search(r'name="csrf" value="([^"]+)"', html).group(1)
    r = c.post("/acceso", data={"clave": CLAVE, "nombre": nombre, "csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303, r.text
    estado = c.get("/api/estado").json()
    c.headers["X-CSRF-Token"] = estado["csrf"]
    return c


def ingresar(c: TestClient, usuario_id: int, pin: str):
    return c.post("/api/sesion", json={"usuario_id": usuario_id, "pin": pin})


@pytest.fixture
def usuarios():
    return {rol: crear_usuario(f"{rol.capitalize()} Test", pin, rol) for rol, pin in PINES.items()}


def _logueado(usuarios, rol: str) -> TestClient:
    c = habilitar(nuevo_cliente(), f"Estación {rol}")
    assert ingresar(c, usuarios[rol].id, PINES[rol]).status_code == 204
    c.usuario = usuarios[rol]
    return c


@pytest.fixture
def dueno(usuarios):
    return _logueado(usuarios, "dueno")


@pytest.fixture
def gerente(usuarios):
    return _logueado(usuarios, "gerente")


@pytest.fixture
def mozo(usuarios):
    return _logueado(usuarios, "mozo")
