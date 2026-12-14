"""Sección 7: la PWA respeta la CSP, escapa lo que inserta y no cachea datos."""

import re
from pathlib import Path

STATIC = Path(__file__).parent.parent / "app" / "static"


# --- Sin scripts ni estilos inline (CSP estricta) ----------------------------------------------


def test_html_sin_scripts_ni_estilos_inline():
    for archivo in [STATIC / "index.html", *(STATIC.parent / "templates").glob("*.html")]:
        html = archivo.read_text()
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), archivo
        assert "<style" not in html and " style=" not in html, archivo
        assert not re.search(r"\son[a-z]+=", html), archivo


def test_app_js_no_genera_html_con_estilos_o_handlers_inline():
    js = (STATIC / "app.js").read_text()
    assert ' style="' not in js and 'style=\\"' not in js
    assert not re.search(r"\son(click|change|input|submit|load|error)=\"", js)
    assert "prompt(" not in js and "confirm(" not in js and "alert(" not in js


def test_app_js_escapa_lo_que_inserta():
    """Toda interpolación ${...} dentro de HTML pasa por esc() o por un helper que escapa.

    Excepciones revisadas a mano: `cuerpo` (HTML del diálogo, lo arma quien llama con esc),
    `extra` (atributos fijos escritos en el código) y `acciones` (botones de tarjetaReserva).
    """
    js = (STATIC / "app.js").read_text()
    helpers = (
        "esc|si|cada|campo|area|selector|chipsAlertas|tarjetaReserva|tarjetaCliente"
        "|botonEncuesta|resumenEncuesta|resumenEncuestasDia|opcion|pregunta"
        "|seccionSeguimiento|resumenWhatsapp"
    )
    seguros = re.compile(rf"^\$\{{\s*(({helpers})\(|(cuerpo|extra|acciones)\}})")
    sospechosos = []
    for plantilla in re.findall(r"`[^`]*`", js, flags=re.S):
        if "<" not in plantilla:
            continue
        for m in re.finditer(r"\$\{[^}]*\}", plantilla):
            if not seguros.match(m.group(0)):
                sospechosos.append(m.group(0))
    assert sospechosos == []
    assert js.count("innerHTML") == js.count("innerHTML =") + js.count("innerHTML=")  # solo asignaciones


def test_service_worker_no_cachea_api_y_se_versiona(mozo):
    sw = mozo.get("/sw.js").text
    assert re.search(r'const CACHE = "crm-mm-[0-9a-f]{12}"', sw)
    assert "/api/" in sw  # se excluye explícitamente
    index = mozo.get("/").text
    assert re.search(r"/static/app\.js\?v=[0-9a-f]{12}", index)


def test_pwa_responde_head(mozo):
    assert mozo.head("/").status_code == 200
