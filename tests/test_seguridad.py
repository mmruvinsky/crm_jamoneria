"""Secciones 5 (logs sin datos personales), 6 (seguridad web), 7 (PWA) y 8 (healthcheck)."""

import logging
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import models
from app.db import SessionLocal
from app.util import hoy
from tests.conftest import nuevo_cliente

STATIC = Path(__file__).parent.parent / "app" / "static"


# --- Headers ---------------------------------------------------------------------------------


@pytest.mark.parametrize("ruta", ["/acceso", "/healthz", "/static/app.js", "/api/clientes"])
def test_headers_de_seguridad(ruta):
    h = nuevo_cliente().get(ruta, follow_redirects=False).headers
    csp = h["content-security-policy"]
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert "script-src 'self'" in csp and "style-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert h["strict-transport-security"].startswith("max-age=31536000")
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert "camera=()" in h["permissions-policy"]


def test_api_no_se_cachea(mozo):
    assert mozo.get("/api/clientes").headers["cache-control"] == "no-store"


def test_host_no_permitido():
    c = nuevo_cliente()
    assert c.get("/healthz", headers={"Host": "otro-dominio.example"}).status_code == 400


def _logs_del_servidor(caplog) -> str:
    # httpx2 es el cliente de los tests (lo que "manda el navegador"), no un log del servidor
    return "\n".join(
        f"{r.getMessage()} {r.exc_text or ''}" for r in caplog.records if not r.name.startswith("httpx")
    )


# --- Errores y validación ---------------------------------------------------------------------


def test_error_500_generico_sin_datos(mozo, monkeypatch, caplog):
    from app.routers import clientes

    dato = " ".join(["Juan", "Pérez", "2645551111"])  # armado en runtime: no aparece en el código fuente

    def falla(*_a, **_k):
        raise RuntimeError(dato)

    monkeypatch.setattr(clientes, "cargar_ficha", falla)
    with caplog.at_level(logging.INFO):
        r = mozo.get("/api/clientes/1")
    assert r.status_code == 500 and r.json() == {"detail": "Algo salió mal. Probá de nuevo.", "code": "error"}
    texto = _logs_del_servidor(caplog)
    assert "Juan" not in texto and "2645551111" not in texto
    assert "RuntimeError" in texto
    assert r.headers["x-content-type-options"] == "nosniff"


def test_logs_sin_datos_personales(mozo, gerente, caplog):
    with caplog.at_level(logging.DEBUG):
        r = mozo.post("/api/clientes", json={"nombre": "Lucía Privada", "telefono": "2645559999"})
        mozo.get("/api/clientes", params={"q": "Lucía Privada"})
        mozo.get("/api/clientes", params={"q": "2645559999"})
        mozo.post("/api/clientes", json={"nombre": "Lucía Privada", "telefono": "2645559999"})  # 409
        gerente.put(f"/api/clientes/{r.json()['id']}", json={"nombre": "x" * 500})  # 422
    texto = _logs_del_servidor(caplog)
    assert "/api/clientes" in texto  # sí se loguea el pedido
    for dato in ("Lucía", "Privada", "2645559999", "Luc%C3%ADa"):
        assert dato not in texto


@pytest.mark.parametrize(
    "datos, campo",
    [
        ({"nombre": "x" * 121}, "nombre"),
        ({"nombre": ""}, "nombre"),
        ({"nombre": "Ana", "email": "no-es-email"}, "email"),
        ({"nombre": "Ana", "telefono": "llamar a Juan"}, "telefono"),
        ({"nombre": "Ana", "alergias": "x" * 2001}, "alergias"),
        ({"nombre": "Ana", "nivel": "superstar"}, "nivel"),
        ({"nombre": "Ana", "cumpleanos": "2999-01-01"}, "cumpleanos"),
    ],
)
def test_validacion_de_clientes(mozo, datos, campo):
    r = mozo.post("/api/clientes", json=datos)
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validacion" and body["errores"][0]["campo"] == campo
    assert "input" not in str(body) and "x" * 50 not in str(body)  # no devuelve lo recibido


@pytest.mark.parametrize(
    "cambio",
    [{"personas": 0}, {"personas": 101}, {"fecha": (hoy() + timedelta(days=800)).isoformat()},
     {"fecha": "2001-01-01"}, {"origen": "paloma"}, {"notas": "x" * 1001}, {"hora": "25:00"}],
)  # fmt: skip
def test_validacion_de_reservas(mozo, cambio):
    r = mozo.post("/api/reservas", json={"nombre": "Ana", "fecha": hoy().isoformat(), **cambio})
    assert r.status_code == 422, r.text


def test_mensajes_de_validacion_en_castellano(mozo):
    r = mozo.post("/api/clientes", json={"nombre": "x" * 121})
    assert "tiene más de 120 caracteres" in r.json()["detail"]


# --- Idempotencia -------------------------------------------------------------------------------


def test_reintento_con_la_misma_clave_no_duplica(mozo):
    cid = mozo.post("/api/clientes", json={"nombre": "Ana"}).json()["id"]
    h = {"Idempotency-Key": "k-1234567890abcdef"}
    a = mozo.post(f"/api/clientes/{cid}/notas", json={"texto": "Una sola vez"}, headers=h)
    b = mozo.post(f"/api/clientes/{cid}/notas", json={"texto": "Una sola vez"}, headers=h)
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    r1 = mozo.post("/api/reservas", json={"nombre": "Ana", "fecha": hoy().isoformat()},
                   headers={"Idempotency-Key": "res-1234567890"})  # fmt: skip
    r2 = mozo.post("/api/reservas", json={"nombre": "Ana", "fecha": hoy().isoformat()},
                   headers={"Idempotency-Key": "res-1234567890"})  # fmt: skip
    assert r1.json()["id"] == r2.json()["id"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(models.Nota)) == 1
        assert db.scalar(select(func.count()).select_from(models.Reserva)) == 1
    # la misma clave en otra ruta es un error, no una respuesta equivocada
    r = mozo.post(f"/api/clientes/{cid}/visitas", json={}, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "idempotencia"


# --- Healthcheck ------------------------------------------------------------------------------


def test_healthcheck_verifica_la_base(monkeypatch):
    c = nuevo_cliente()
    assert c.get("/healthz").json()["db"] is True

    from app import main

    class Rota:
        def __enter__(self):
            raise ConnectionError("sin base")

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(main, "SessionLocal", Rota)
    r = c.get("/healthz")
    assert r.status_code == 503 and r.json()["db"] is False
