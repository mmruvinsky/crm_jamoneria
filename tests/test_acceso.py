"""Sección 3 (acceso, usuarios y roles) y 4 (auditoría)."""

import os
import subprocess
import sys
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app import cli, models
from app.db import SessionLocal, ahora
from app.security import COOKIE_DISPOSITIVO, hash_token, problema_pin
from app.util import hoy
from tests.conftest import CLAVE, PINES, habilitar, ingresar, nuevo_cliente

# --- Arranque seguro ----------------------------------------------------------------------


def _arrancar(env_extra: dict) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("ACCESS_KEY", "SECRET_KEY", "APP_ENV", "DOMINIO")}
    env.update({"DATABASE_URL": "sqlite:///./test_arranque.db", "ALLOWED_HOSTS": ""}, **env_extra)
    return subprocess.run([sys.executable, "-c", "import app.main"], env=env, capture_output=True, text=True)


@pytest.mark.parametrize(
    "env, falta",
    [
        ({"SECRET_KEY": "s" * 40, "DOMINIO": "crm.ejemplo.com"}, "ACCESS_KEY"),
        ({"ACCESS_KEY": "clave-larga-123", "DOMINIO": "crm.ejemplo.com"}, "SECRET_KEY"),
        ({"ACCESS_KEY": "corta", "SECRET_KEY": "s" * 40, "DOMINIO": "crm.ejemplo.com"}, "ACCESS_KEY"),
        ({"ACCESS_KEY": "clave-larga-123", "SECRET_KEY": "s" * 40}, "DOMINIO"),
    ],
)
def test_produccion_no_arranca_sin_secretos(env, falta):
    r = _arrancar(env)
    assert r.returncode != 0 and "ConfigError" in r.stderr and falta in r.stderr


def test_produccion_arranca_con_todo_configurado():
    r = _arrancar(
        {"ACCESS_KEY": "clave-larga-123", "SECRET_KEY": "s" * 40, "DOMINIO": "https://crm.ejemplo.com"}
    )
    assert r.returncode == 0, r.stderr


def test_no_hay_usuarios_por_defecto():
    with SessionLocal() as db:
        assert db.scalars(select(models.Usuario)).all() == []


def test_cli_crear_dueno(monkeypatch, capsys):
    pines = iter(["4826", "4826"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(pines))
    assert cli.main(["crear-dueno", "--nombre", "Miguel"]) == 0
    with SessionLocal() as db:
        u = db.scalars(select(models.Usuario)).one()
        assert (u.nombre, u.rol, u.activo) == ("Miguel", "dueno", True)
        assert "4826" not in u.pin_hash and u.pin_hash.startswith("$argon2")
    pines = iter(["1234", "1234"])
    assert cli.main(["crear-dueno", "--nombre", "Otro"]) == 1
    assert "secuencia" in capsys.readouterr().err


@pytest.mark.parametrize("pin, ok", [("4826", True), ("905173", True), ("1111", False), ("1234", False),
                                     ("9876", False), ("123", False), ("1234567", False), ("12a4", False)])  # fmt: skip
def test_reglas_de_pin(pin, ok):
    assert (problema_pin(pin) is None) == ok


# --- Estación habilitada ----------------------------------------------------------------------


def test_sin_dispositivo_no_hay_acceso():
    c = nuevo_cliente()
    r = c.get("/api/clientes")
    assert r.status_code == 401 and r.json()["code"] == "sin_dispositivo"
    assert c.get("/", follow_redirects=False).headers["location"] == "/acceso"
    assert c.get("/healthz").status_code == 200


def test_habilitar_guarda_solo_el_hash_y_cookies_seguras():
    c = nuevo_cliente()
    html = c.get("/acceso").text
    csrf = html.split('name="csrf" value="')[1].split('"')[0]
    r = c.post("/acceso", data={"clave": CLAVE, "nombre": "Salón", "csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(COOKIE_DISPOSITIVO)
    for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
        assert flag.lower() in cookie.lower()
    token = c.cookies.get(COOKIE_DISPOSITIVO)
    with SessionLocal() as db:
        d = db.scalars(select(models.Dispositivo)).one()
        assert d.token_hash == hash_token(token) and token not in d.token_hash
        assert (d.nombre, d.tipo) == ("Salón", "compartido")


def test_acceso_exige_csrf_y_clave():
    c = nuevo_cliente()
    c.get("/acceso")
    assert c.post("/acceso", data={"clave": CLAVE, "csrf": "falso"}).status_code == 403
    html = c.get("/acceso").text
    csrf = html.split('name="csrf" value="')[1].split('"')[0]
    r = c.post("/acceso", data={"clave": "mal", "csrf": csrf})
    assert r.status_code == 401 and "Clave incorrecta" in r.text


def test_acceso_se_bloquea_tras_varios_intentos():
    c = nuevo_cliente()
    html = c.get("/acceso").text
    csrf = html.split('name="csrf" value="')[1].split('"')[0]
    for _ in range(5):
        assert c.post("/acceso", data={"clave": "mal", "csrf": csrf}).status_code == 401
    r = c.post("/acceso", data={"clave": CLAVE, "csrf": csrf})
    assert r.status_code == 429 and "Demasiados intentos" in r.text
    with SessionLocal() as db:
        fallos = db.scalars(select(models.Auditoria).where(models.Auditoria.accion == "login_fallido")).all()
        assert len(fallos) == 5


def test_dispositivo_revocado_pierde_acceso(dueno, mozo):
    did = mozo.get("/api/estado").json()["dispositivo"]["id"]
    assert dueno.post(f"/api/admin/dispositivos/{did}/revocar").status_code == 200
    assert mozo.get("/api/clientes").json()["code"] == "sin_dispositivo"


# --- PIN y sesión ------------------------------------------------------------------------------


def test_sin_pin_no_hay_datos(usuarios):
    c = habilitar(nuevo_cliente())
    r = c.get("/api/clientes")
    assert r.status_code == 401 and r.json()["code"] == "sin_sesion"
    # la lista para elegir quién entra no muestra roles ni nada más
    lista = c.get("/api/sesion/usuarios").json()
    assert {u["nombre"] for u in lista} == {"Dueno Test", "Gerente Test", "Mozo Test"}
    assert set(lista[0]) == {"id", "nombre"}


def test_pin_incorrecto_y_bloqueo(usuarios):
    c = habilitar(nuevo_cliente())
    mozo = usuarios["mozo"]
    for _ in range(5):
        r = ingresar(c, mozo.id, "0000")
        assert r.status_code == 401 and r.json()["code"] == "pin_incorrecto"
    r = ingresar(c, mozo.id, PINES["mozo"])
    assert r.status_code == 429 and r.json()["code"] == "bloqueado"
    # el bloqueo es por persona: otro puede entrar
    assert ingresar(c, usuarios["gerente"].id, PINES["gerente"]).status_code == 204
    with SessionLocal() as db:
        aud = db.scalars(select(models.Auditoria).where(models.Auditoria.accion == "login_fallido")).all()
        assert len(aud) == 5 and all(a.entidad_id == mozo.id for a in aud)


def test_usuario_inactivo_no_entra(dueno, usuarios):
    mozo = usuarios["mozo"]
    r = dueno.put(
        f"/api/admin/usuarios/{mozo.id}", json={"nombre": mozo.nombre, "rol": "mozo", "activo": False}
    )
    assert r.status_code == 200
    c = habilitar(nuevo_cliente())
    assert ingresar(c, mozo.id, PINES["mozo"]).status_code == 401


def _envejecer_sesiones(minutos: int):
    with SessionLocal() as db:
        db.execute(update(models.Sesion).values(ultima_actividad=ahora() - timedelta(minutes=minutos)))
        db.commit()


def test_cierre_por_inactividad_en_estacion_compartida(mozo):
    assert mozo.get("/api/estado").json()["inactividad_min"] == 10
    _envejecer_sesiones(9)
    assert mozo.get("/api/clientes").status_code == 200
    _envejecer_sesiones(11)
    r = mozo.get("/api/clientes")
    assert r.status_code == 401 and r.json()["code"] == "sin_sesion"


def test_dispositivo_personal_tiene_mas_margen(dueno, mozo):
    did = mozo.get("/api/estado").json()["dispositivo"]["id"]
    r = dueno.put(f"/api/admin/dispositivos/{did}", json={"nombre": "Celular", "tipo": "personal"})
    assert r.status_code == 200
    _envejecer_sesiones(60)
    assert mozo.get("/api/clientes").status_code == 200
    assert mozo.get("/api/estado").json()["inactividad_min"] == 480


def test_un_login_cierra_la_sesion_anterior_del_dispositivo(usuarios):
    c = habilitar(nuevo_cliente())
    assert ingresar(c, usuarios["gerente"].id, PINES["gerente"]).status_code == 204
    assert c.get("/api/yo").json()["rol"] == "gerente"
    assert ingresar(c, usuarios["mozo"].id, PINES["mozo"]).status_code == 204
    assert c.get("/api/yo").json()["rol"] == "mozo"
    with SessionLocal() as db:
        assert len(db.scalars(select(models.Sesion)).all()) == 1


def test_salir(mozo):
    assert mozo.delete("/api/sesion").status_code == 204
    assert mozo.get("/api/clientes").json()["code"] == "sin_sesion"


def test_csrf_en_la_api(mozo):
    token = mozo.headers.pop("X-CSRF-Token")
    r = mozo.post("/api/clientes", json={"nombre": "Sin token"})
    assert r.status_code == 403 and r.json()["code"] == "csrf"
    r = mozo.post("/api/clientes", json={"nombre": "Otro origen"},
                  headers={"X-CSRF-Token": token, "Origin": "https://malicioso.example"})  # fmt: skip
    assert r.status_code == 403
    r = mozo.post(
        "/api/clientes",
        json={"nombre": "Ok"},
        headers={"X-CSRF-Token": token, "Origin": "https://testserver"},
    )
    assert r.status_code == 201


# --- Roles -----------------------------------------------------------------------------------


def test_permisos_del_mozo(mozo, gerente):
    c = mozo.post("/api/clientes", json={"nombre": "Ana"})
    assert c.status_code == 201  # puede crear fichas
    cid = c.json()["id"]
    assert mozo.get(f"/api/clientes/{cid}").status_code == 200
    assert mozo.post(f"/api/clientes/{cid}/visitas", json={}).status_code == 201
    r = mozo.post("/api/reservas", json={"nombre": "Ana", "fecha": hoy().isoformat(), "cliente_id": cid})
    assert r.status_code == 201
    rid = r.json()["id"]
    assert mozo.post(f"/api/reservas/{rid}/llego").status_code == 200

    assert mozo.put(f"/api/clientes/{cid}", json={"nombre": "X"}).status_code == 403
    assert mozo.delete(f"/api/clientes/{cid}").status_code == 403
    assert (
        mozo.post(f"/api/clientes/{cid}/leyendas", json={"disparador": "a", "gesto": "b"}).status_code == 403
    )
    assert (
        mozo.put(f"/api/reservas/{rid}", json={"nombre": "Ana", "fecha": hoy().isoformat()}).status_code
        == 403
    )
    assert mozo.delete(f"/api/reservas/{rid}").status_code == 403
    assert mozo.get("/api/admin/usuarios").status_code == 403
    assert mozo.get("/api/admin/auditoria").status_code == 403
    assert mozo.get(f"/api/clientes/{cid}/exportar").status_code == 403

    # notas: borra las suyas, no las de otros
    propia = mozo.post(f"/api/clientes/{cid}/notas", json={"texto": "mía"}).json()
    ajena = gerente.post(f"/api/clientes/{cid}/notas", json={"texto": "del gerente"}).json()
    assert mozo.delete(f"/api/notas/{ajena['id']}").status_code == 403
    assert mozo.delete(f"/api/notas/{propia['id']}").status_code == 204
    assert gerente.delete(f"/api/notas/{ajena['id']}").status_code == 204


def test_permisos_del_gerente(gerente):
    cid = gerente.post("/api/clientes", json={"nombre": "Ana"}).json()["id"]
    assert gerente.put(f"/api/clientes/{cid}", json={"nombre": "Ana B"}).status_code == 200
    assert (
        gerente.post(f"/api/clientes/{cid}/leyendas", json={"disparador": "a", "gesto": "b"}).status_code
        == 201
    )
    assert gerente.get("/api/admin/usuarios").status_code == 403
    assert gerente.get("/api/admin/dispositivos").status_code == 403
    assert gerente.get(f"/api/clientes/{cid}/exportar").status_code == 403
    assert gerente.delete(f"/api/clientes/{cid}").status_code == 204


def test_dueno_administra_usuarios(dueno, usuarios):
    r = dueno.post("/api/admin/usuarios", json={"nombre": "Lucas", "rol": "mozo", "pin": "4826"})
    assert r.status_code == 201 and "pin" not in r.json() and "pin_hash" not in r.json()
    assert (
        dueno.post("/api/admin/usuarios", json={"nombre": "Lucas", "rol": "mozo", "pin": "4826"}).status_code
        == 409
    )
    assert (
        dueno.post("/api/admin/usuarios", json={"nombre": "Débil", "rol": "mozo", "pin": "0000"}).status_code
        == 422
    )
    # no se puede dejar al restaurante sin dueño
    yo = usuarios["dueno"]
    r = dueno.put(
        f"/api/admin/usuarios/{yo.id}", json={"nombre": yo.nombre, "rol": "gerente", "activo": True}
    )
    assert r.status_code == 409 and r.json()["code"] == "ultimo_dueno"


def test_autor_sale_de_la_sesion(mozo):
    cid = mozo.post("/api/clientes", json={"nombre": "Ana"}).json()["id"]
    # ya no se acepta un autor escrito a mano
    assert mozo.post(f"/api/clientes/{cid}/notas", json={"texto": "x", "autor": "Otro"}).status_code == 422
    n = mozo.post(f"/api/clientes/{cid}/notas", json={"texto": "Le gustó el Malbec"}).json()
    assert n["autor_nombre"] == "Mozo Test" and n["autor_id"] == mozo.usuario.id


# --- Auditoría -------------------------------------------------------------------------------


def test_auditoria_registra_acciones(dueno, gerente, mozo):
    cid = mozo.post("/api/clientes", json={"nombre": "Ana Auditada", "telefono": "2645557777"}).json()["id"]
    gerente.put(f"/api/clientes/{cid}", json={"nombre": "Ana Auditada", "telefono": "2645557777"})
    otro = gerente.post("/api/clientes", json={"nombre": "Ana 2"}).json()["id"]
    gerente.post(f"/api/clientes/{cid}/fusionar", json={"otro_id": otro})
    gerente.delete(f"/api/clientes/{cid}")

    aud = dueno.get("/api/admin/auditoria").json()
    acciones = [(a["accion"], a["entidad"], a["entidad_id"]) for a in aud if a["entidad"] == "cliente"]
    assert ("crear", "cliente", cid) in acciones
    assert ("editar", "cliente", cid) in acciones
    assert ("fusionar", "cliente", cid) in acciones
    assert ("borrar", "cliente", cid) in acciones
    borrado = next(a for a in aud if a["accion"] == "borrar")
    assert borrado["usuario_nombre"] == "Gerente Test" and borrado["dispositivo_id"]
    texto = str(aud)
    assert "Ana Auditada" not in texto and "2645557777" not in texto
    assert any(a["accion"] == "login" for a in aud)


# --- Eliminar personas del equipo -------------------------------------------------------------


def test_dueno_elimina_una_persona_y_su_nombre_queda_en_el_historial(dueno, mozo, usuarios):
    m = usuarios["mozo"]
    cid = mozo.post("/api/clientes", json={"nombre": "Ana"}).json()["id"]
    mozo.post(f"/api/clientes/{cid}/notas", json={"texto": "Le gustó el Malbec"})

    assert dueno.delete(f"/api/admin/usuarios/{m.id}").status_code == 204

    # ya no figura en Equipo ni en la pantalla de ingreso, y su sesión se cerró
    assert m.id not in [u["id"] for u in dueno.get("/api/admin/usuarios").json()]
    assert "Mozo Test" not in [u["nombre"] for u in dueno.get("/api/sesion/usuarios").json()]
    assert mozo.get("/api/clientes").json()["code"] == "sin_sesion"
    c = habilitar(nuevo_cliente())
    assert ingresar(c, m.id, PINES["mozo"]).status_code == 401

    # lo que cargó sigue a su nombre, y la auditoría también
    assert dueno.get(f"/api/clientes/{cid}").json()["notas"][0]["autor_nombre"] == "Mozo Test"
    aud = dueno.get("/api/admin/auditoria").json()
    assert any(
        a["accion"] == "crear" and a["entidad"] == "cliente" and a["usuario_nombre"] == "Mozo Test"
        for a in aud
    )
    assert any(a["accion"] == "borrar" and a["entidad"] == "usuario" and a["entidad_id"] == m.id for a in aud)

    # el PIN se borró y ya no se puede editar
    with SessionLocal() as db:
        assert not db.get(models.Usuario, m.id).pin_hash.startswith("$argon2")
    assert dueno.put(f"/api/admin/usuarios/{m.id}", json={"nombre": "X", "rol": "mozo"}).status_code == 404
    assert dueno.delete(f"/api/admin/usuarios/{m.id}").status_code == 404

    # el nombre se puede volver a usar
    r = dueno.post("/api/admin/usuarios", json={"nombre": "Mozo Test", "rol": "mozo", "pin": "4826"})
    assert r.status_code == 201


def test_no_se_puede_eliminar_a_uno_mismo_ni_al_ultimo_dueno(dueno, usuarios):
    yo = usuarios["dueno"]
    r = dueno.delete(f"/api/admin/usuarios/{yo.id}")
    assert r.status_code == 409 and r.json()["code"] == "eliminarse"
    otro = dueno.post("/api/admin/usuarios", json={"nombre": "Socia", "rol": "dueno", "pin": "4826"}).json()
    assert dueno.delete(f"/api/admin/usuarios/{otro['id']}").status_code == 204


def test_solo_el_dueno_elimina_personas(gerente, usuarios):
    assert gerente.delete(f"/api/admin/usuarios/{usuarios['mozo'].id}").status_code == 403
