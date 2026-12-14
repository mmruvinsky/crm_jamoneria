"""Errores confirmados del MVP (sección 1), base de datos (sección 2) y privacidad (sección 5)."""

from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app import models
from app.db import SessionLocal, engine
from app.util import hoy


def _cliente(c, **kw):
    r = c.post("/api/clientes", json={"nombre": "Cliente", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _reserva(c, **kw):
    datos = {"nombre": "Alguien", "fecha": hoy().isoformat(), **kw}
    r = c.post("/api/reservas", json=datos)
    assert r.status_code == 201, r.text
    return r.json()


def _volcado_texto() -> str:
    """Todo el contenido de la base como texto, para buscar datos que no deberían estar."""
    partes = []
    with engine.connect() as conn:
        for tabla in models.Base.metadata.sorted_tables:
            for fila in conn.execute(tabla.select()):
                partes.append(" ".join(str(v) for v in fila))
    return "\n".join(partes)


# --- 1.1 Borrar ficha no deja datos personales -------------------------------------


def test_borrar_ficha_no_deja_datos_personales(gerente, mozo):
    h = hoy()
    ana = _cliente(gerente, nombre="Ana Secreta", telefono="2645559876", alergias="maní")
    pasada = _reserva(
        gerente, nombre="Ana Secreta", telefono="2645559876", fecha=(h - timedelta(days=3)).isoformat(),
        ocasion="Cumple de Ana Secreta", notas="Llamar a Ana Secreta",
    )  # fmt: skip
    futura = _reserva(
        gerente, nombre="Ana Secreta", telefono="2645559876", fecha=(h + timedelta(days=5)).isoformat()
    )
    gerente.post(f"/api/reservas/{pasada['id']}/llego")
    mozo.post(f"/api/clientes/{ana['id']}/notas", json={"texto": "Ana Secreta festeja"})

    assert gerente.delete(f"/api/clientes/{ana['id']}").status_code == 204

    with SessionLocal() as db:
        assert db.get(models.Reserva, futura["id"]) is None  # la pendiente se borra
        r = db.get(models.Reserva, pasada["id"])  # la pasada queda anónima
        assert (r.nombre, r.telefono, r.notas, r.ocasion, r.cliente_id) == (
            "Cliente eliminado",
            None,
            None,
            None,
            None,
        )
        assert r.personas == 2  # los cubiertos de ese día no cambian
        aud = db.scalars(select(models.Auditoria).where(models.Auditoria.accion == "borrar")).one()
        assert (aud.entidad, aud.entidad_id, aud.detalle) == ("cliente", ana["id"], None)

    volcado = _volcado_texto()
    for dato in ("Ana Secreta", "2645559876", "maní"):
        assert dato not in volcado


# --- 1.2 Teléfono único también al editar -------------------------------------------


def test_editar_con_telefono_de_otra_ficha_da_409(gerente):
    ana = _cliente(gerente, nombre="Ana", telefono="2645551111")
    beto = _cliente(gerente, nombre="Beto", telefono="2645552222")
    r = gerente.put(f"/api/clientes/{beto['id']}", json={"nombre": "Beto", "telefono": "0264 15 555 1111"})
    assert r.status_code == 409
    assert r.json()["code"] == "telefono_duplicado" and r.json()["cliente_id"] == ana["id"]
    # su propio teléfono sí puede quedar igual
    assert (
        gerente.put(
            f"/api/clientes/{beto['id']}", json={"nombre": "Beto B", "telefono": "2645552222"}
        ).status_code
        == 200
    )


def test_restriccion_unica_de_telefono_en_la_base():
    with SessionLocal() as db:
        db.add_all(
            [models.Cliente(nombre="A", telefono_norm=None), models.Cliente(nombre="B", telefono_norm=None)]
        )
        db.commit()  # varios sin teléfono: permitido
        db.add_all([models.Cliente(nombre="C", telefono_norm="2640000000"),
                    models.Cliente(nombre="D", telefono_norm="2640000000")])  # fmt: skip
        with pytest.raises(IntegrityError):
            db.commit()


# --- 1.3 Reservas sin teléfono no duplican fichas + fusión ---------------------------


def test_reserva_sin_telefono_no_crea_ficha_sola(mozo):
    r1 = _reserva(mozo, nombre="Juan")
    r2 = _reserva(mozo, nombre="Juan")
    assert r1["cliente_id"] is None and r2["cliente_id"] is None
    assert mozo.get("/api/clientes?q=juan").json()["items"] == []
    # con confirmación explícita, sí
    r3 = _reserva(mozo, nombre="Juan", crear_ficha=True)
    assert r3["cliente_id"]


def test_llego_sin_ficha_pide_decision(mozo):
    juan = _cliente(mozo, nombre="Juan Sosa")
    r = _reserva(mozo, nombre="Juan")
    resp = mozo.post(f"/api/reservas/{r['id']}/llego")
    assert resp.status_code == 409 and resp.json()["code"] == "requiere_ficha"
    # elige la ficha sugerida
    resp = mozo.post(f"/api/reservas/{r['id']}/llego", json={"cliente_id": juan["id"]})
    assert resp.json()["estado"] == "llego" and resp.json()["cliente_id"] == juan["id"]
    assert len(mozo.get(f"/api/clientes/{juan['id']}").json()["visitas"]) == 1

    # o marca la llegada sin ficha: no hay visita
    r = _reserva(mozo, nombre="Otro")
    resp = mozo.post(f"/api/reservas/{r['id']}/llego", json={"sin_ficha": True})
    assert resp.json()["estado"] == "llego" and resp.json()["cliente_id"] is None

    # o crea una ficha nueva con confirmación
    r = _reserva(mozo, nombre="Nueva Persona")
    resp = mozo.post(f"/api/reservas/{r['id']}/llego", json={"crear_ficha": True})
    assert resp.json()["cliente_id"]


def test_fusionar_fichas(gerente, mozo):
    queda = _cliente(gerente, nombre="Juan Sosa", alergias="nueces", nivel="normal")
    otro = _cliente(gerente, nombre="Juan", telefono="2645553333", alergias="mariscos", email="juan@example.com",
                    nivel="vip", familiares="Esposa Laura")  # fmt: skip
    mozo.post(f"/api/clientes/{otro['id']}/notas", json={"texto": "Prefiere Cava"})
    mozo.post(f"/api/clientes/{otro['id']}/visitas", json={"mesa": "3"})
    gerente.post(f"/api/clientes/{otro['id']}/leyendas", json={"disparador": "x", "gesto": "y"})
    res = _reserva(gerente, nombre="Juan", telefono="2645553333")
    assert res["cliente_id"] == otro["id"]

    assert mozo.post(f"/api/clientes/{queda['id']}/fusionar", json={"otro_id": otro["id"]}).status_code == 403
    r = gerente.post(f"/api/clientes/{queda['id']}/fusionar", json={"otro_id": otro["id"]})
    assert r.status_code == 200, r.text
    f = r.json()
    assert f["nombre"] == "Juan Sosa"
    assert "nueces" in f["alergias"] and "mariscos" in f["alergias"]  # ninguna alergia se pierde
    assert f["email"] == "juan@example.com" and f["telefono"] == "2645553333" and f["nivel"] == "vip"
    assert len(f["notas"]) == 1 and len(f["visitas"]) == 1 and len(f["leyendas"]) == 1
    assert gerente.get(f"/api/clientes/{otro['id']}").status_code == 404
    assert gerente.get(f"/api/reservas?fecha={hoy().isoformat()}").json()[0]["cliente_id"] == queda["id"]
    assert (
        gerente.post(f"/api/clientes/{queda['id']}/fusionar", json={"otro_id": queda["id"]}).status_code
        == 422
    )


# --- 1.4 Búsqueda sin acentos -------------------------------------------------------


@pytest.mark.parametrize("q", ["perez", "PEREZ", "pérez", "jose perez", "perez jose", "josé", "bodega anon"])
def test_busqueda_ignora_acentos_y_mayusculas(mozo, q):
    jose = _cliente(mozo, nombre="José Pérez", empresa="Bodega Añón")
    ids = [c["id"] for c in mozo.get("/api/clientes", params={"q": q}).json()["items"]]
    assert ids == [jose["id"]]


def test_busqueda_no_interpreta_comodines(mozo):
    _cliente(mozo, nombre="Ana")
    assert mozo.get("/api/clientes", params={"q": "%"}).json()["items"] == []
    assert mozo.get("/api/clientes", params={"q": "_"}).json()["items"] == []


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="índices de trigramas solo en PostgreSQL")
def test_postgres_tiene_indices_de_trigramas():
    with engine.connect() as conn:
        assert conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'")).scalar()
        defs = (
            conn.execute(text("SELECT indexdef FROM pg_indexes WHERE tablename = 'clientes'")).scalars().all()
        )
    assert any("gin_trgm_ops" in d and "busqueda" in d for d in defs)
    assert any("UNIQUE" in d and "telefono_norm" in d and "WHERE" in d for d in defs)


# --- 2. Base de datos -----------------------------------------------------------------


def test_paginacion_de_clientes(mozo):
    with SessionLocal() as db:
        db.add_all(models.Cliente(nombre=f"Cliente {i:02d}") for i in range(35))
        db.commit()
    p1 = mozo.get("/api/clientes?q=cliente").json()
    assert len(p1["items"]) == 30 and p1["hay_mas"] is True
    p2 = mozo.get("/api/clientes?q=cliente&offset=30").json()
    assert len(p2["items"]) == 5 and p2["hay_mas"] is False
    assert {c["id"] for c in p1["items"]}.isdisjoint({c["id"] for c in p2["items"]})
    assert mozo.get("/api/clientes?limite=101").status_code == 422


def test_montos_en_decimal_sin_float(mozo, gerente):
    c = _cliente(mozo)
    r = mozo.post(f"/api/clientes/{c['id']}/visitas", json={"total": "1234567.89"})
    assert r.status_code == 201 and r.json()["total"] == "1234567.89"
    r = gerente.post(
        f"/api/clientes/{c['id']}/leyendas", json={"disparador": "a", "gesto": "b", "costo": "0.10"}
    )
    assert r.json()["costo"] == "0.10"
    with SessionLocal() as db:
        from decimal import Decimal

        v = db.scalars(select(models.Visita)).one()
        assert isinstance(v.total, Decimal) and v.total == Decimal("1234567.89")
    assert mozo.post(f"/api/clientes/{c['id']}/visitas", json={"total": "1.234"}).status_code == 422
    assert mozo.post(f"/api/clientes/{c['id']}/visitas", json={"total": "-5"}).status_code == 422


def test_migraciones_coinciden_con_los_modelos():
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    with engine.connect() as conn:
        diferencias = compare_metadata(MigrationContext.configure(conn), models.Base.metadata)
    assert diferencias == []


def test_una_reserva_genera_una_sola_visita_en_la_base(mozo):
    c = _cliente(mozo)
    r = _reserva(mozo, cliente_id=c["id"])
    with SessionLocal() as db:
        db.add_all([models.Visita(cliente_id=c["id"], reserva_id=r["id"], fecha=hoy()),
                    models.Visita(cliente_id=c["id"], reserva_id=r["id"], fecha=hoy())])  # fmt: skip
        with pytest.raises(IntegrityError):
            db.commit()


# --- 5. Privacidad --------------------------------------------------------------------


def test_alergias_no_salen_en_la_busqueda(mozo):
    c = _cliente(mozo, nombre="Ana", alergias="celíaca", telefono="2645550000")
    item = mozo.get("/api/clientes?q=ana").json()["items"][0]
    assert "alergias" not in item and item["tiene_alergias"] is True
    reserva = _reserva(mozo, telefono="2645550000")
    listado = mozo.get("/api/reservas").json()
    assert "alergias" not in listado[0]["cliente"] and reserva["cliente_id"] == c["id"]
    # en la ficha y en el briefing sí
    assert mozo.get(f"/api/clientes/{c['id']}").json()["alergias"] == "celíaca"
    alertas = mozo.get("/api/briefing").json()["reservas"][0]["alertas"]
    assert any(a["tipo"] == "alergia" and "celíaca" in a["texto"] for a in alertas)


def test_consentimiento_de_datos_registra_fecha_y_usuario(mozo, gerente):
    c = _cliente(mozo, nombre="Ana")
    assert c["consentimiento_datos"] is False and c["consentimiento_datos_fecha"] is None
    r = gerente.put(f"/api/clientes/{c['id']}", json={"nombre": "Ana", "consentimiento_datos": True}).json()
    assert r["consentimiento_datos"] and r["consentimiento_datos_fecha"]
    assert r["consentimiento_datos_por_nombre"] == "Gerente Test"
    assert r["consentimiento_whatsapp"] is False  # son independientes
    # editar otra cosa no cambia quién lo registró
    r2 = gerente.put(
        f"/api/clientes/{c['id']}", json={"nombre": "Ana B", "consentimiento_datos": True}
    ).json()
    assert r2["consentimiento_datos_fecha"] == r["consentimiento_datos_fecha"]
    r3 = gerente.put(
        f"/api/clientes/{c['id']}", json={"nombre": "Ana B", "consentimiento_datos": False}
    ).json()
    assert r3["consentimiento_datos"] is False and r3["consentimiento_datos_por_nombre"] is None


def test_exportar_ficha_solo_dueno_y_queda_auditado(dueno, gerente):
    c = _cliente(gerente, nombre="Ana", telefono="2645551234")
    _reserva(gerente, telefono="2645551234")
    assert gerente.get(f"/api/clientes/{c['id']}/exportar").status_code == 403
    r = dueno.get(f"/api/clientes/{c['id']}/exportar")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.json()["ficha"]["nombre"] == "Ana" and len(r.json()["reservas"]) == 1
    aud = dueno.get("/api/admin/auditoria").json()
    assert any(a["accion"] == "exportar" and a["entidad_id"] == c["id"] for a in aud)
