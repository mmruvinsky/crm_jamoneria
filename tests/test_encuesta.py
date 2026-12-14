"""Encuesta de los 3 minutos: una por mesa, apenas se sirven los platos."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app import models
from app.db import SessionLocal
from app.util import hoy

TODO_BIEN = {"temperatura": "bien", "punto_carne": "bien", "sabor": "bien", "presentacion": "bien"}


def _cliente(c, nombre="Juan Pérez", telefono="2645550001"):
    r = c.post("/api/clientes", json={"nombre": nombre, "telefono": telefono})
    assert r.status_code == 201, r.text
    return r.json()


def _reserva_que_llego(c, telefono="2645550001", fecha=None, **extra):
    datos = {"nombre": "Juan Pérez", "fecha": (fecha or hoy()).isoformat(), "hora": "21:00", "personas": 4,
             "mesa": "11", **extra}  # fmt: skip
    if telefono:
        datos["telefono"] = telefono
    r = c.post("/api/reservas", json=datos)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    llego = c.post(f"/api/reservas/{rid}/llego", json={} if telefono else {"sin_ficha": True})
    assert llego.status_code == 200, llego.text
    return llego.json()


def _encuesta(c, headers=None, **datos):
    return c.post("/api/encuestas", json={**TODO_BIEN, **datos}, headers=headers or {})


def _item_briefing(c, rid):
    return next(i for i in c.get("/api/briefing").json()["reservas"] if i["reserva"]["id"] == rid)


# --- Carga ---------------------------------------------------------------------------------------


def test_todo_perfecto_en_un_toque(mozo):
    res = _reserva_que_llego(mozo)
    r = _encuesta(mozo, reserva_id=res["id"], plato="Ojo de bife", solucion="se_corrigio")
    assert r.status_code == 201, r.text
    e = r.json()
    # con ficha, la encuesta queda en la visita de esa reserva
    assert e["visita_id"] and e["reserva_id"] is None
    assert e["todo_bien"] and e["problemas"] == []
    assert e["plato"] is None and e["solucion"] is None  # si no falló nada, no hay plato que anotar
    assert e["autor_nombre"] == "Mozo Test" and e["fecha"] == hoy().isoformat()

    assert _item_briefing(mozo, res["id"])["encuesta"]["id"] == e["id"]
    mesa = mozo.get(f"/api/encuestas/mesa?reserva_id={res['id']}").json()
    assert mesa["encuesta"]["id"] == e["id"]
    assert (mesa["nombre"], mesa["mesa"], mesa["personas"]) == ("Juan Pérez", "11", 4)


def test_algo_salio_mal_y_se_invito(mozo, gerente):
    res = _reserva_que_llego(mozo)
    r = _encuesta(
        mozo, reserva_id=res["id"], punto_carne="mal", plato="Ojo de bife", solucion="se_invito",
        invitado="Postre y copa de espumante", costo_invitado="8000.50", comentario="Lo pidió jugoso",
    )  # fmt: skip
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["problemas"] == ["punto de la carne"] and not e["todo_bien"]
    assert e["invitado"] == "Postre y copa de espumante" and e["costo_invitado"] == "8000.50"

    dia = gerente.get("/api/encuestas").json()
    assert (dia["hechas"], dia["con_problemas"], dia["total_invitado"]) == (1, 1, "8000.50")
    assert dia["encuestas"][0]["nombre"] == "Juan Pérez" and dia["encuestas"][0]["mesa"] == "11"


def test_si_no_se_invito_no_queda_costo(mozo):
    res = _reserva_que_llego(mozo)
    r = _encuesta(mozo, reserva_id=res["id"], temperatura="mal", plato="Sopa", solucion="se_cambio",
                  invitado="Postre", costo_invitado="5000")  # fmt: skip
    assert r.status_code == 201, r.text
    assert r.json()["invitado"] is None and r.json()["costo_invitado"] is None


@pytest.mark.parametrize(
    ("datos", "mensaje"),
    [
        ({"sabor": "mal", "solucion": "se_cambio"}, "Indicá qué plato salió mal"),
        ({"sabor": "mal", "plato": "Risotto"}, "Indicá qué se hizo"),
        ({"sabor": "mal", "plato": "Risotto", "solucion": "se_invito"}, "Indicá qué se invitó"),
        ({"sabor": "regular"}, "sabor"),
        ({"temperatura": "no_aplica"}, "temperatura"),  # "no aplica" solo para el punto de la carne
        ({"solucion": "se_regalo", "sabor": "mal", "plato": "x"}, "solucion"),
        ({"costo_invitado": "-1", "sabor": "mal", "plato": "x", "solucion": "se_invito", "invitado": "x"},
         "costo_invitado"),
    ],
)  # fmt: skip
def test_validaciones(mozo, datos, mensaje):
    res = _reserva_que_llego(mozo)
    r = _encuesta(mozo, reserva_id=res["id"], **datos)
    assert r.status_code == 422 and mensaje in r.json()["detail"], r.text


def test_hay_que_indicar_una_sola_mesa(mozo):
    res = _reserva_que_llego(mozo)
    visita_id = _encuesta(mozo, reserva_id=res["id"]).json()["visita_id"]
    assert _encuesta(mozo).status_code == 422
    assert _encuesta(mozo, reserva_id=res["id"], visita_id=visita_id).status_code == 422
    assert mozo.get("/api/encuestas/mesa").status_code == 422


def test_solo_mesas_que_llegaron(mozo):
    r = mozo.post(
        "/api/reservas", json={"nombre": "Ana", "telefono": "2645550002", "fecha": hoy().isoformat()}
    )
    rid = r.json()["id"]
    r = _encuesta(mozo, reserva_id=rid)
    assert r.status_code == 409 and r.json()["code"] == "mesa_sin_llegar"
    assert _encuesta(mozo, reserva_id=99999).status_code == 404
    assert _encuesta(mozo, visita_id=99999).status_code == 404


def test_una_por_mesa_y_el_reintento_no_duplica(mozo):
    res = _reserva_que_llego(mozo)
    clave = {"Idempotency-Key": "encuesta-mesa-11-abc"}
    a = _encuesta(mozo, headers=clave, reserva_id=res["id"])
    b = _encuesta(mozo, headers=clave, reserva_id=res["id"])  # se cortó la red y reintentó
    assert a.status_code == 201 and b.status_code == 201 and a.json()["id"] == b.json()["id"]
    otra = _encuesta(mozo, reserva_id=res["id"])  # otra persona la vuelve a cargar
    assert otra.status_code == 409 and otra.json()["code"] == "encuesta_hecha"
    # por la visita es la misma mesa
    otra = _encuesta(mozo, visita_id=a.json()["visita_id"])
    assert otra.status_code == 409 and otra.json()["code"] == "encuesta_hecha"


def test_mesa_que_llego_sin_ficha(mozo, gerente):
    res = _reserva_que_llego(mozo, telefono=None)
    assert res["cliente_id"] is None
    r = _encuesta(mozo, reserva_id=res["id"], presentacion="mal", plato="Tabla", solucion="se_corrigio")
    assert r.status_code == 201, r.text
    assert r.json()["reserva_id"] == res["id"] and r.json()["visita_id"] is None
    assert _item_briefing(mozo, res["id"])["encuesta"]["problemas"] == ["presentación"]
    dia = gerente.get("/api/encuestas").json()
    assert dia["encuestas"][0]["nombre"] == "Juan Pérez" and dia["encuestas"][0]["cliente_id"] is None


def test_mesa_sin_reserva_desde_la_ficha(mozo):
    cli = _cliente(mozo)
    v = mozo.post(f"/api/clientes/{cli['id']}/visitas", json={"mesa": "Barra", "personas": 2}).json()
    mesa = mozo.get(f"/api/encuestas/mesa?visita_id={v['id']}").json()
    assert (mesa["reserva_id"], mesa["mesa"], mesa["encuesta"]) == (None, "Barra", None)
    r = _encuesta(mozo, visita_id=v["id"], punto_carne="no_aplica")
    assert r.status_code == 201, r.text
    ficha = mozo.get(f"/api/clientes/{cli['id']}").json()
    assert ficha["visitas"][0]["encuesta"]["punto_carne"] == "no_aplica"


# --- Uso de los datos ----------------------------------------------------------------------------


def test_briefing_avisa_lo_que_fallo_la_ultima_vez(mozo):
    cli = _cliente(mozo)
    ayer = (hoy() - timedelta(days=1)).isoformat()
    v = mozo.post(f"/api/clientes/{cli['id']}/visitas", json={"fecha": ayer}).json()
    r = _encuesta(mozo, visita_id=v["id"], punto_carne="mal", sabor="mal", plato="Ojo de bife",
                  solucion="se_cambio")  # fmt: skip
    assert r.status_code == 201 and r.json()["fecha"] == ayer

    res = mozo.post(
        "/api/reservas", json={"nombre": "Juan", "telefono": "2645550001", "fecha": hoy().isoformat()}
    )
    alertas = _item_briefing(mozo, res.json()["id"])["alertas"]
    aviso = [a for a in alertas if a["tipo"] == "encuesta"]
    assert aviso == [
        {"tipo": "encuesta", "texto": "La última vez falló: punto de la carne, sabor y sazón (Ojo de bife)"}
    ]


def test_si_la_ultima_vez_salio_todo_bien_no_hay_aviso(mozo):
    cli = _cliente(mozo)
    h = hoy()
    vieja = mozo.post(
        f"/api/clientes/{cli['id']}/visitas", json={"fecha": (h - timedelta(days=9)).isoformat()}
    )
    _encuesta(mozo, visita_id=vieja.json()["id"], sabor="mal", plato="Risotto", solucion="se_cambio")
    nueva = mozo.post(
        f"/api/clientes/{cli['id']}/visitas", json={"fecha": (h - timedelta(days=2)).isoformat()}
    )
    _encuesta(mozo, visita_id=nueva.json()["id"])

    res = mozo.post(
        "/api/reservas", json={"nombre": "Juan", "telefono": "2645550001", "fecha": h.isoformat()}
    )
    assert not [a for a in _item_briefing(mozo, res.json()["id"])["alertas"] if a["tipo"] == "encuesta"]


def test_resumen_del_dia_solo_para_gerente(mozo, gerente):
    assert mozo.get("/api/encuestas").status_code == 403
    vacio = gerente.get("/api/encuestas").json()
    assert (vacio["hechas"], vacio["con_problemas"], vacio["total_invitado"]) == (0, 0, "0.00")


def test_resumen_suma_lo_invitado_del_dia(mozo, gerente):
    for tel, costo in (("2645550001", "1000"), ("2645550002", "2500.50")):
        res = _reserva_que_llego(mozo, telefono=tel)
        _encuesta(mozo, reserva_id=res["id"], temperatura="mal", plato="Sopa", solucion="se_invito",
                  invitado="Postre", costo_invitado=costo)  # fmt: skip
    res = _reserva_que_llego(mozo, telefono="2645550003")
    _encuesta(mozo, reserva_id=res["id"])
    dia = gerente.get("/api/encuestas").json()
    assert (dia["hechas"], dia["con_problemas"], dia["total_invitado"]) == (3, 2, "3500.50")
    ayer = (hoy() - timedelta(days=1)).isoformat()
    assert gerente.get(f"/api/encuestas?fecha={ayer}").json()["hechas"] == 0


# --- Corregir, permisos y auditoría ----------------------------------------------------------


def test_borrar_la_borra_quien_la_hizo_o_un_gerente(mozo, gerente):
    res = _reserva_que_llego(gerente)
    eid = _encuesta(gerente, reserva_id=res["id"]).json()["id"]
    assert mozo.delete(f"/api/encuestas/{eid}").status_code == 403
    assert gerente.delete(f"/api/encuestas/{eid}").status_code == 204
    assert gerente.delete(f"/api/encuestas/{eid}").status_code == 404

    # borrada, se puede volver a hacer; el mozo borra la suya
    eid = _encuesta(mozo, reserva_id=res["id"]).json()["id"]
    assert mozo.delete(f"/api/encuestas/{eid}").status_code == 204


def test_queda_auditada(mozo, dueno):
    res = _reserva_que_llego(mozo)
    eid = _encuesta(mozo, reserva_id=res["id"]).json()["id"]
    mozo.delete(f"/api/encuestas/{eid}")
    registros = dueno.get("/api/admin/auditoria").json()
    hechas = {(a["accion"], a["entidad_id"]) for a in registros if a["entidad"] == "encuesta"}
    assert hechas == {("crear", eid), ("borrar", eid)}


# --- Datos personales ----------------------------------------------------------------------------


def _encuestas_en_base():
    with SessionLocal() as db:
        return db.scalars(select(models.Encuesta)).all()


def test_borrar_ficha_borra_sus_encuestas(mozo, gerente):
    res = _reserva_que_llego(mozo)
    _encuesta(mozo, reserva_id=res["id"], comentario="Festejaba con la familia")
    # además una mesa que llegó sin ficha y después se vinculó a la ficha
    sin = _reserva_que_llego(mozo, telefono=None)
    _encuesta(mozo, reserva_id=sin["id"], comentario="Vino con su señora")
    datos = {k: sin[k] for k in ("nombre", "fecha", "hora", "personas", "mesa", "estado")}
    assert (
        gerente.put(f"/api/reservas/{sin['id']}", json={**datos, "cliente_id": res["cliente_id"]}).status_code
        == 200
    )

    assert gerente.delete(f"/api/clientes/{res['cliente_id']}").status_code == 204
    quedan = _encuestas_en_base()
    # la de la visita se borró con la ficha; la de la reserva anónima quedó sin comentario
    assert [(e.reserva_id, e.comentario) for e in quedan] == [(sin["id"], None)]


def test_exportar_incluye_las_encuestas(mozo, dueno):
    res = _reserva_que_llego(mozo)
    _encuesta(mozo, reserva_id=res["id"], comentario="Todo de diez")
    datos = dueno.get(f"/api/clientes/{res['cliente_id']}/exportar").json()
    assert datos["ficha"]["visitas"][0]["encuesta"]["comentario"] == "Todo de diez"
    assert datos["encuestas_de_reservas"] == []


def test_fusionar_conserva_las_encuestas(mozo, gerente):
    a = _cliente(mozo, "Juan Pérez", "2645550001")
    b = _cliente(mozo, "Juan P.", "2645550009")
    v = mozo.post(f"/api/clientes/{b['id']}/visitas", json={}).json()
    _encuesta(mozo, visita_id=v["id"], sabor="mal", plato="Risotto", solucion="se_corrigio")
    assert gerente.post(f"/api/clientes/{a['id']}/fusionar", json={"otro_id": b["id"]}).status_code == 200
    ficha = gerente.get(f"/api/clientes/{a['id']}").json()
    assert ficha["visitas"][0]["encuesta"]["problemas"] == ["sabor y sazón"]


def test_borrar_la_reserva_sin_ficha_borra_su_encuesta(mozo, gerente):
    sin = _reserva_que_llego(mozo, telefono=None)
    _encuesta(mozo, reserva_id=sin["id"])
    assert gerente.delete(f"/api/reservas/{sin['id']}").status_code == 204
    assert _encuestas_en_base() == []
