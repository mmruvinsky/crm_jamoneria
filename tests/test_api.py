import os
from datetime import date, timedelta

os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "sqlite:///./test.db")
if os.path.exists("test.db"):
    os.remove("test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.util import dias_hasta_aniversario, hoy, normalizar_telefono  # noqa: E402

Base.metadata.drop_all(engine)
Base.metadata.create_all(engine)
c = TestClient(app)


def test_normalizar_telefono():
    assert normalizar_telefono("+54 9 264 412-3456") == "2644123456"
    assert normalizar_telefono("0264 15 412 3456") == "2644123456"
    assert normalizar_telefono("2644123456") == "2644123456"
    assert normalizar_telefono("") is None


def test_dias_hasta_aniversario():
    assert dias_hasta_aniversario(date(1980, 12, 10), date(2026, 12, 7)) == 3
    assert dias_hasta_aniversario(date(1980, 12, 1), date(2026, 12, 7)) == 359


def test_flujo_completo():
    h = hoy()
    cumple = date(1975, (h + timedelta(days=2)).month, (h + timedelta(days=2)).day)
    r = c.post("/api/clientes", json={"nombre": "Ana Pérez", "telefono": "+54 9 264 555-1111",
                                      "alergias": "celíaca", "nivel": "vip", "cumpleanos": cumple.isoformat(),
                                      "empresa": "Vicuña"})
    assert r.status_code == 201, r.text
    ana = r.json()

    # teléfono duplicado escrito distinto
    assert c.post("/api/clientes", json={"nombre": "Ana", "telefono": "2645551111"}).status_code == 409

    # búsqueda por nombre, empresa y teléfono
    assert c.get("/api/clientes?q=pérez").json()[0]["id"] == ana["id"]
    assert c.get("/api/clientes?q=vicu").json()[0]["id"] == ana["id"]
    assert c.get("/api/clientes?q=555 1111").json()[0]["id"] == ana["id"]

    # reserva por teléfono se vincula sola a la ficha
    r = c.post("/api/reservas", json={"nombre": "Ana", "telefono": "0264 155551111", "fecha": h.isoformat(),
                                      "hora": "21:30", "personas": 4, "mesa": "Cava 11"})
    assert r.json()["cliente_id"] == ana["id"]
    res_ana = r.json()

    # reserva de alguien nuevo crea ficha
    r = c.post("/api/reservas", json={"nombre": "Juan Gómez", "telefono": "2641234567", "fecha": h.isoformat()})
    assert r.json()["cliente_id"] and r.json()["cliente_id"] != ana["id"]

    c.post(f"/api/clientes/{ana['id']}/notas", json={"texto": "Le gustó el Malbec", "autor": "Lucas"})
    c.post(f"/api/clientes/{ana['id']}/leyendas", json={"disparador": "Cumple", "gesto": "Postre con vela"})

    b = c.get("/api/briefing").json()
    assert b["cubiertos"] == 6
    item = next(i for i in b["reservas"] if i["reserva"]["id"] == res_ana["id"])
    tipos = {a["tipo"] for a in item["alertas"]}
    assert {"alergia", "vip", "cumpleanos", "primera"} <= tipos
    assert item["notas"][0]["texto"] == "Le gustó el Malbec"
    assert item["leyendas"][0]["gesto"] == "Postre con vela"
    assert b["fechas_especiales_semana"][0]["nombre"] == "Ana Pérez"

    # llegada crea visita una sola vez
    c.post(f"/api/reservas/{res_ana['id']}/llego")
    c.post(f"/api/reservas/{res_ana['id']}/llego")
    ficha = c.get(f"/api/clientes/{ana['id']}").json()
    assert len(ficha["visitas"]) == 1 and ficha["visitas"][0]["mesa"] == "Cava 11"

    # derecho a borrar
    assert c.delete(f"/api/clientes/{ana['id']}").status_code == 204
    assert c.get(f"/api/clientes/{ana['id']}").status_code == 404


def test_spa_y_estaticos():
    assert "MM" in c.get("/").text
    assert c.get("/sw.js").status_code == 200
    assert c.get("/static/app.js").status_code == 200
