"""Encuesta por WhatsApp del día siguiente: a quién se manda, la página pública y el seguimiento."""

import logging
import re
from dataclasses import replace
from datetime import timedelta
from urllib.parse import unquote

import pytest
from conftest import nuevo_cliente
from sqlalchemy import select

from app import models, whatsapp
from app.config import ConfigError, settings, validar
from app.db import SessionLocal, ahora
from app.routers import opinion
from app.util import hoy

RESPUESTA = {"experiencia": "excelente", "vinos": "buena", "ambiente": "excelente", "volveria": "si"}


def _cliente(c, nombre="Juan Pérez", telefono="2645550001", whatsapp_ok=True):
    r = c.post(
        "/api/clientes", json={"nombre": nombre, "telefono": telefono, "consentimiento_whatsapp": whatsapp_ok}
    )
    assert r.status_code == 201, r.text
    return r.json()


def _visita(c, cid, dias_atras=1, **extra):
    fecha = (hoy() - timedelta(days=dias_atras)).isoformat()
    r = c.post(f"/api/clientes/{cid}/visitas", json={"fecha": fecha, "mesa": "11", **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _para_enviar(c):
    return [i["visita_id"] for i in c.get("/api/seguimiento").json()["para_enviar"]]


def _enviar(c, vid):
    r = c.post(f"/api/seguimiento/{vid}/enviar")
    assert r.status_code == 200, r.text
    token = re.search(r"/e/([A-Za-z0-9_-]+)", unquote(r.json()["link"])).group(1)
    return r.json(), token


def _ew(vid):
    with SessionLocal() as db:
        return db.scalar(select(models.EncuestaWhatsapp).where(models.EncuestaWhatsapp.visita_id == vid))


# --- A quién se le manda -----------------------------------------------------------------------


def test_a_quien_se_le_manda(mozo):
    si = _visita(mozo, _cliente(mozo)["id"])
    sin_permiso = _visita(mozo, _cliente(mozo, "Ana", "2645550002", whatsapp_ok=False)["id"])
    sin_tel = _visita(mozo, _cliente(mozo, "Luis", None)["id"])
    corto = _visita(mozo, _cliente(mozo, "Eva", "4555-1234")["id"])  # sin código de área: no es celular
    hoy_mismo = _visita(mozo, _cliente(mozo, "Pía", "2645550003")["id"], dias_atras=0)
    vieja = _visita(mozo, _cliente(mozo, "Leo", "2645550004")["id"], dias_atras=4)
    assert _para_enviar(mozo) == [si["id"]]
    for v in (sin_permiso, sin_tel, corto, hoy_mismo, vieja):
        assert mozo.post(f"/api/seguimiento/{v['id']}/enviar").status_code == 409


def test_una_sola_por_cliente(mozo):
    cid = _cliente(mozo)["id"]
    _visita(mozo, cid, dias_atras=2)
    reciente = _visita(mozo, cid, dias_atras=1)
    assert _para_enviar(mozo) == [reciente["id"]]  # dos visitas en estos días: la más reciente


def test_no_mas_de_una_cada_30_dias(mozo):
    cid = _cliente(mozo)["id"]
    anterior = _visita(mozo, cid, dias_atras=10)
    with SessionLocal() as db:
        db.add(models.EncuestaWhatsapp(visita_id=anterior["id"], estado="enviada", canal="manual"))
        db.commit()
    _visita(mozo, cid, dias_atras=1)
    assert _para_enviar(mozo) == []


def test_mesa_con_problema_no_recibe_encuesta_y_se_llama(mozo, gerente):
    cid = _cliente(mozo)["id"]
    v = _visita(mozo, cid)
    r = mozo.post("/api/encuestas", json={"visita_id": v["id"], "temperatura": "bien", "punto_carne": "mal",
                                          "sabor": "bien", "presentacion": "bien", "plato": "Ojo de bife",
                                          "solucion": "se_cambio"})  # fmt: skip
    assert r.status_code == 201
    assert _para_enviar(mozo) == []
    r = mozo.post(f"/api/seguimiento/{v['id']}/enviar")
    assert r.status_code == 409 and "la llama el gerente" in r.json()["detail"]

    llamar = gerente.get("/api/seguimiento").json()["para_llamar"]
    assert [(i["visita_id"], i["telefono"]) for i in llamar] == [(v["id"], "2645550001")]
    assert llamar[0]["motivo"] == "En la mesa falló: punto de la carne (Ojo de bife)"
    assert mozo.get("/api/seguimiento").json()["para_llamar"] == []  # el teléfono, solo gerente

    assert mozo.post(f"/api/seguimiento/{v['id']}/llamado").status_code == 403
    assert gerente.post(f"/api/seguimiento/{v['id']}/llamado").status_code == 204
    assert gerente.get("/api/seguimiento").json()["para_llamar"] == []


def test_omitir(mozo):
    v = _visita(mozo, _cliente(mozo)["id"])
    assert mozo.post(f"/api/seguimiento/{v['id']}/omitir").status_code == 204
    assert _para_enviar(mozo) == []
    assert _ew(v["id"]).estado == "omitida"


# --- Envío de un toque -----------------------------------------------------------------------


def test_enviar_arma_el_mensaje_de_whatsapp(mozo):
    v = _visita(mozo, _cliente(mozo)["id"])
    envio, token = _enviar(mozo, v["id"])
    assert envio["link"].startswith("https://wa.me/5492645550001?text=")
    assert envio["texto"] == (
        "Hola Juan, gracias por visitarnos ayer en MM Jamonería. "
        f"¿Nos regala 30 segundos para contarnos cómo le fue? https://testserver/e/{token}"
    )
    assert _para_enviar(mozo) == []
    ew = _ew(v["id"])
    assert (ew.estado, ew.canal, ew.enviada_por_id) == ("enviada", "manual", mozo.usuario.id)
    assert ew.token_hash and token not in ew.token_hash  # se guarda solo el hash


def test_reenviar_invalida_el_link_anterior(mozo):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, viejo = _enviar(mozo, v["id"])
    _, nuevo = _enviar(mozo, v["id"])
    publico = nuevo_cliente()
    assert publico.get(f"/e/{viejo}").status_code == 404
    assert publico.get(f"/e/{nuevo}").status_code == 200


# --- Página pública ----------------------------------------------------------------------------


def test_el_cliente_responde_sin_login(mozo):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, token = _enviar(mozo, v["id"])
    publico = nuevo_cliente()  # sin dispositivo ni sesión
    pagina = publico.get(f"/e/{token}")
    assert pagina.status_code == 200 and "Su experiencia en la jamonería" in pagina.text
    assert "Juan" not in pagina.text and "2645550001" not in pagina.text  # nada del cliente
    assert "Relación precio" not in pagina.text
    assert pagina.headers["cache-control"] == "no-store"

    r = publico.post(f"/e/{token}", data={**RESPUESTA, "lo_mejor": "El jamón ibérico", "mejorar": ""})
    assert r.status_code == 200 and "¡Muchas gracias!" in r.text
    ficha = mozo.get(f"/api/clientes/{v['cliente_id']}").json()
    ew = ficha["visitas"][0]["encuesta_whatsapp"]
    assert ew["estado"] == "respondida" and ew["lo_mejor"] == "El jamón ibérico" and ew["mejorar"] is None
    assert (ew["experiencia"], ew["vinos"], ew["ambiente"], ew["volveria"]) == (
        "excelente",
        "buena",
        "excelente",
        "si",
    )

    # se responde una sola vez
    otra = publico.post(f"/e/{token}", data={**RESPUESTA, "experiencia": "mala"})
    assert "¡Muchas gracias!" in otra.text and _ew(v["id"]).experiencia == "excelente"
    assert "¡Muchas gracias!" in publico.get(f"/e/{token}").text


def test_faltan_respuestas(mozo):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, token = _enviar(mozo, v["id"])
    r = nuevo_cliente().post(
        f"/e/{token}", data={"experiencia": "buena", "vinos": "no_tomo", "lo_mejor": "El vermú"}
    )
    assert r.status_code == 422 and "Marque una opción en cada pregunta" in r.text
    assert 'value="buena" checked' in r.text and "El vermú" in r.text  # lo marcado no se pierde
    assert _ew(v["id"]).estado == "enviada"


def test_link_vencido_o_inventado(mozo):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, token = _enviar(mozo, v["id"])
    with SessionLocal() as db:
        ew = db.scalar(select(models.EncuestaWhatsapp).where(models.EncuestaWhatsapp.visita_id == v["id"]))
        ew.vence = ahora() - timedelta(minutes=1)
        db.commit()
    publico = nuevo_cliente()
    assert publico.get(f"/e/{token}").status_code == 404
    assert publico.post(f"/e/{token}", data=RESPUESTA).status_code == 404
    assert publico.get("/e/no-existe-este-link-123").status_code == 404
    assert publico.get("/e/corto").status_code == 404


def test_otro_sitio_no_puede_responder(mozo):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, token = _enviar(mozo, v["id"])
    r = nuevo_cliente().post(f"/e/{token}", data=RESPUESTA, headers={"Origin": "https://malo.example"})
    assert r.status_code == 404 and _ew(v["id"]).estado == "enviada"
    # el formulario propio llega con "Origin: null" (Referrer-Policy no-referrer): se acepta
    r = nuevo_cliente().post(f"/e/{token}", data=RESPUESTA, headers={"Origin": "null"})
    assert r.status_code == 200 and _ew(v["id"]).estado == "respondida"


def test_baja_de_whatsapp(mozo, dueno):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, token = _enviar(mozo, v["id"])
    r = nuevo_cliente().post(f"/e/{token}/baja")
    assert r.status_code == 200 and "No le vamos a enviar más mensajes" in r.text
    assert mozo.get(f"/api/clientes/{v['cliente_id']}").json()["consentimiento_whatsapp"] is False
    detalles = [a["detalle"] for a in dueno.get("/api/admin/auditoria").json() if a["entidad"] == "cliente"]
    assert "baja de WhatsApp desde la encuesta" in detalles


def test_resena_de_google_para_todos(mozo, monkeypatch):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, token = _enviar(mozo, v["id"])
    monkeypatch.setattr(
        opinion, "settings", replace(settings, google_resena_url="https://g.page/r/abc/review")
    )
    malo = {**RESPUESTA, "experiencia": "mala", "volveria": "no"}
    r = nuevo_cliente().post(f"/e/{token}", data=malo)
    assert 'href="https://g.page/r/abc/review"' in r.text  # también a quien respondió mal


def test_el_link_no_queda_en_los_logs(mozo, caplog):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, token = _enviar(mozo, v["id"])
    with caplog.at_level(logging.INFO, logger="crm"):
        nuevo_cliente().get(f"/e/{token}")
    assert "/e/…" in caplog.text and token not in caplog.text


# --- Después de la respuesta -----------------------------------------------------------------


def test_mala_respuesta_va_a_llamar(mozo, gerente):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, token = _enviar(mozo, v["id"])
    nuevo_cliente().post(f"/e/{token}", data={**RESPUESTA, "experiencia": "regular", "volveria": "no"})
    llamar = gerente.get("/api/seguimiento").json()["para_llamar"]
    assert (
        llamar[0]["motivo"] == "Por WhatsApp calificó la experiencia como Regular y respondió que no volvería"
    )
    gerente.post(f"/api/seguimiento/{v['id']}/llamado")
    assert gerente.get("/api/seguimiento").json()["para_llamar"] == []
    assert _ew(v["id"]).llamado_por_id == gerente.usuario.id


def test_buena_respuesta_no_va_a_llamar(mozo, gerente):
    v = _visita(mozo, _cliente(mozo)["id"])
    _, token = _enviar(mozo, v["id"])
    nuevo_cliente().post(f"/e/{token}", data=RESPUESTA)
    assert gerente.get("/api/seguimiento").json()["para_llamar"] == []
    assert mozo.post(f"/api/seguimiento/{v['id']}/omitir").status_code == 409


def test_briefing_muestra_lo_que_conto(mozo):
    cli = _cliente(mozo)
    v = _visita(mozo, cli["id"])
    _, token = _enviar(mozo, v["id"])
    nuevo_cliente().post(f"/e/{token}", data={**RESPUESTA, "experiencia": "regular", "lo_mejor": "El ibérico",
                                              "mejorar": "Tardó la cuenta"})  # fmt: skip
    r = mozo.post(
        "/api/reservas", json={"nombre": "Juan", "telefono": "2645550001", "fecha": hoy().isoformat()}
    )
    item = next(
        i for i in mozo.get("/api/briefing").json()["reservas"] if i["reserva"]["id"] == r.json()["id"]
    )
    assert item["cliente"]["opinion"] == {"lo_mejor": "El ibérico", "mejorar": "Tardó la cuenta"}
    assert {"tipo": "encuesta", "texto": "La última vez calificó su experiencia como regular"} in item[
        "alertas"
    ]


def test_borrar_ficha_borra_la_encuesta(mozo, gerente):
    v = _visita(mozo, _cliente(mozo)["id"])
    _enviar(mozo, v["id"])
    assert gerente.delete(f"/api/clientes/{v['cliente_id']}").status_code == 204
    assert _ew(v["id"]) is None


# --- Envío automático (API de Meta) --------------------------------------------------------------


def test_envio_automatico(mozo):
    ok = _visita(mozo, _cliente(mozo)["id"])
    falla = _visita(mozo, _cliente(mozo, "Ana", "2645550002")["id"])
    mandados = []

    def enviar(tel, nombre, token):
        if nombre == "Ana":
            raise whatsapp.ErrorEnvio("Meta respondió 400")
        mandados.append((tel, nombre, token))

    with SessionLocal() as db:
        assert whatsapp.enviar_automaticas(db, hoy(), enviar) == (1, 1)
    assert [(t, n) for t, n, _ in mandados] == [("5492645550001", "Juan Pérez")]
    assert _ew(ok["id"]).canal == "api"
    assert nuevo_cliente().get(f"/e/{mandados[0][2]}").status_code == 200
    assert _para_enviar(mozo) == [falla["id"]]  # la que falló queda para mandarla con un toque


def test_cli_sin_api_no_manda_nada(capsys):
    from app.cli import main

    assert main(["enviar-encuestas"]) == 0
    assert "no está configurada" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("cambios", "falta"),
    [
        ({"whatsapp_token": "abc"}, "WHATSAPP_TOKEN y WHATSAPP_PHONE_ID"),
        ({"google_resena_url": "http://g.page/x"}, "GOOGLE_RESENA_URL"),
    ],
)
def test_config_de_whatsapp(cambios, falta):
    with pytest.raises(ConfigError, match=falta):
        validar(replace(settings, **cambios))
