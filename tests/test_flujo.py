"""Flujo completo del servicio (el test original del MVP, ahora con login)."""

from datetime import date, timedelta

from app.util import dias_hasta_aniversario, hoy, normalizar_telefono, normalizar_texto


def test_normalizar_telefono():
    assert normalizar_telefono("+54 9 264 412-3456") == "2644123456"
    assert normalizar_telefono("0264 15 412 3456") == "2644123456"
    assert normalizar_telefono("2644123456") == "2644123456"
    assert normalizar_telefono("") is None


def test_normalizar_texto():
    assert normalizar_texto("  José   PÉREZ ") == "jose perez"
    assert normalizar_texto("Müller Ñandú") == "muller nandu"
    assert normalizar_texto(None) == ""


def test_dias_hasta_aniversario():
    assert dias_hasta_aniversario(date(1980, 12, 10), date(2026, 12, 7)) == 3
    assert dias_hasta_aniversario(date(1980, 12, 1), date(2026, 12, 7)) == 359
    assert dias_hasta_aniversario(date(1980, 2, 29), date(2027, 2, 27)) == 2  # año no bisiesto: 1 de marzo


def test_flujo_completo(gerente):
    c = gerente
    h = hoy()
    en2 = h + timedelta(days=2)
    cumple = date(1976, en2.month, en2.day)  # 1976 es bisiesto: sirve hasta para el 29/2
    r = c.post(
        "/api/clientes",
        json={
            "nombre": "Ana Pérez", "telefono": "+54 9 264 555-1111", "alergias": "celíaca",
            "nivel": "vip", "cumpleanos": cumple.isoformat(), "empresa": "Vicuña",
            "consentimiento_datos": True,
        },
    )  # fmt: skip
    assert r.status_code == 201, r.text
    ana = r.json()
    assert ana["consentimiento_datos_por_nombre"] == "Gerente Test"

    # teléfono duplicado escrito distinto
    r = c.post("/api/clientes", json={"nombre": "Ana", "telefono": "2645551111"})
    assert r.status_code == 409 and r.json()["cliente_id"] == ana["id"]

    # búsqueda por nombre, empresa y teléfono
    assert c.get("/api/clientes?q=pérez").json()["items"][0]["id"] == ana["id"]
    assert c.get("/api/clientes?q=vicu").json()["items"][0]["id"] == ana["id"]
    assert c.get("/api/clientes?q=555 1111").json()["items"][0]["id"] == ana["id"]

    # reserva por teléfono se vincula sola a la ficha
    r = c.post(
        "/api/reservas",
        json={"nombre": "Ana", "telefono": "0264 155551111", "fecha": h.isoformat(),
              "hora": "21:30", "personas": 4, "mesa": "Cava 11"},
    )  # fmt: skip
    assert r.json()["cliente_id"] == ana["id"]
    res_ana = r.json()

    # reserva con teléfono de alguien nuevo crea ficha
    r = c.post(
        "/api/reservas", json={"nombre": "Juan Gómez", "telefono": "2641234567", "fecha": h.isoformat()}
    )
    assert r.json()["cliente_id"] and r.json()["cliente_id"] != ana["id"]

    c.post(f"/api/clientes/{ana['id']}/notas", json={"texto": "Le gustó el Malbec"})
    c.post(f"/api/clientes/{ana['id']}/leyendas", json={"disparador": "Cumple", "gesto": "Postre con vela"})

    b = c.get("/api/briefing").json()
    assert b["cubiertos"] == 6
    item = next(i for i in b["reservas"] if i["reserva"]["id"] == res_ana["id"])
    tipos = {a["tipo"] for a in item["alertas"]}
    assert {"alergia", "vip", "cumpleanos", "primera"} <= tipos
    assert "consentimiento" not in tipos
    assert item["notas"][0]["texto"] == "Le gustó el Malbec"
    assert item["notas"][0]["autor"] == "Gerente Test"
    assert item["leyendas"][0]["gesto"] == "Postre con vela"
    assert b["fechas_especiales_semana"][0]["nombre"] == "Ana Pérez"

    # Juan no dio consentimiento: el briefing lo avisa
    juan = next(i for i in b["reservas"] if i["cliente"] and i["cliente"]["nombre"] == "Juan Gómez")
    assert "consentimiento" in {a["tipo"] for a in juan["alertas"]}

    # llegada crea visita una sola vez, firmada por quien la marcó
    c.post(f"/api/reservas/{res_ana['id']}/llego")
    c.post(f"/api/reservas/{res_ana['id']}/llego")
    ficha = c.get(f"/api/clientes/{ana['id']}").json()
    assert len(ficha["visitas"]) == 1 and ficha["visitas"][0]["mesa"] == "Cava 11"
    assert ficha["visitas"][0]["autor_nombre"] == "Gerente Test"

    # derecho a borrar
    assert c.delete(f"/api/clientes/{ana['id']}").status_code == 204
    assert c.get(f"/api/clientes/{ana['id']}").status_code == 404


def test_spa_y_estaticos(mozo):
    r = mozo.get("/")
    assert r.status_code == 200 and "MM" in r.text
    sw = mozo.get("/sw.js")
    assert sw.status_code == 200 and "__VERSION__" not in sw.text
    assert mozo.get("/static/app.js").status_code == 200
    assert mozo.get("/manifest.webmanifest").status_code == 200
    assert mozo.get("/api/no-existe").status_code == 404
