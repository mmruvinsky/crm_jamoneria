import hashlib
import logging
import time
import traceback
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .auth import dispositivo_de
from .config import settings
from .db import SessionLocal
from .errores import ApiError
from .routers import acceso, admin, clientes, encuestas, opinion, reservas, seguimiento

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("crm")
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _version_estaticos() -> str:
    """Cambia con cada despliegue que toque la PWA: renueva la caché del service worker."""
    h = hashlib.sha256()
    for f in sorted(STATIC.rglob("*")):
        if f.is_file():
            h.update(f.relative_to(STATIC).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:12]


VERSION = _version_estaticos()
INDEX = (STATIC / "index.html").read_text(encoding="utf-8").replace("__VERSION__", VERSION)
SW = (STATIC / "sw.js").read_text(encoding="utf-8").replace("__VERSION__", VERSION)

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; manifest-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
HEADERS_SEGURIDAD = {
    "Content-Security-Policy": CSP,
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}

app = FastAPI(title="CRM MM Jamonería", docs_url=None, redoc_url=None, openapi_url=None)


def _ruta_para_log(ruta: str) -> str:
    # el link de la encuesta por WhatsApp es la llave para responderla: no va a los logs
    return "/e/…" + ("/baja" if ruta.endswith("/baja") else "") if ruta.startswith("/e/") else ruta


@app.middleware("http")
async def seguridad_y_log(request: Request, call_next):
    """Headers de seguridad, 500 genérico y log de cada pedido SIN query string ni datos personales."""
    inicio = time.perf_counter()
    try:
        resp = await call_next(request)
    except Exception as e:
        # solo el tipo de error y la pila: el mensaje puede tener datos de clientes
        log.error(
            "Error 500 en %s %s: %s\n%s",
            request.method,
            _ruta_para_log(request.url.path),
            type(e).__name__,
            "".join(traceback.format_tb(e.__traceback__)),
        )
        resp = JSONResponse({"detail": "Algo salió mal. Probá de nuevo.", "code": "error"}, status_code=500)
    for k, v in HEADERS_SEGURIDAD.items():
        resp.headers.setdefault(k, v)
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    log.info(
        "%s %s %s %dms",
        request.method,
        _ruta_para_log(request.url.path),
        resp.status_code,
        (time.perf_counter() - inicio) * 1000,
    )
    return resp


app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)


# --- Errores ----------------------------------------------------------------------

MENSAJES = {
    "missing": "es obligatorio",
    "string_too_long": "tiene más de {max_length} caracteres",
    "string_too_short": "no puede quedar vacío",
    "greater_than_equal": "tiene que ser {ge} o más",
    "less_than_equal": "tiene que ser {le} o menos",
    "string_pattern_mismatch": "no es una opción válida",
    "date_from_datetime_parsing": "no es una fecha válida",
    "date_parsing": "no es una fecha válida",
    "time_parsing": "no es una hora válida",
    "int_parsing": "tiene que ser un número entero",
    "decimal_parsing": "tiene que ser un número",
    "decimal_max_places": "admite hasta 2 decimales",
    "decimal_max_digits": "es demasiado grande",
    "extra_forbidden": "no se esperaba",
}


def _mensaje(err: dict) -> str:
    if err["type"] == "value_error":
        msg = str(err.get("ctx", {}).get("error", err.get("msg", "")))
        return msg.removeprefix("value is not a valid email address: ").strip() or "no es válido"
    plantilla = MENSAJES.get(err["type"])
    if plantilla:
        try:
            return plantilla.format(**err.get("ctx", {}))
        except (KeyError, IndexError):
            return plantilla
    return "no es válido"


@app.exception_handler(RequestValidationError)
async def validacion(_request: Request, exc: RequestValidationError):
    # nunca se devuelve el valor recibido ("input"): solo el campo y el motivo
    errores = [
        {"campo": ".".join(str(p) for p in e["loc"] if p != "body"), "msg": _mensaje(e)} for e in exc.errors()
    ]
    detalle = "; ".join(f"{e['campo']}: {e['msg']}" if e["campo"] else e["msg"] for e in errores[:3])
    return JSONResponse(
        {"detail": f"Revisá los datos. {detalle}", "code": "validacion", "errores": errores},
        status_code=422,
    )


@app.exception_handler(ApiError)
async def api_error(_request: Request, exc: ApiError):
    return JSONResponse({"detail": exc.detail, "code": exc.code, **exc.extra}, status_code=exc.status_code)


@app.exception_handler(StarletteHTTPException)
async def http_error(_request: Request, exc: StarletteHTTPException):
    return JSONResponse({"detail": exc.detail, "code": "http"}, status_code=exc.status_code)


@app.exception_handler(IntegrityError)
async def conflicto(request: Request, exc: IntegrityError):
    log.warning("Conflicto de integridad en %s %s", request.method, request.url.path)
    return JSONResponse(
        {
            "detail": "Ese dato entra en conflicto con otro ya guardado. Recargá y revisá.",
            "code": "conflicto",
        },
        status_code=409,
    )


# --- Rutas --------------------------------------------------------------------------

app.include_router(acceso.router)
app.include_router(clientes.router)
app.include_router(reservas.router)
app.include_router(encuestas.router)
app.include_router(seguimiento.router)
app.include_router(opinion.router)
app.include_router(admin.router)


@app.get("/healthz")
def healthz():
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception as e:
        log.error("Healthcheck: sin conexión a la base (%s)", type(e).__name__)
        return JSONResponse({"ok": False, "db": False}, status_code=503)
    return {"ok": True, "db": True, "version": VERSION}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/sw.js")
def service_worker():
    return Response(
        SW,
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.api_route("/{_path:path}", methods=["GET", "HEAD"], response_class=HTMLResponse)
def spa(_path: str, request: Request):
    if _path.startswith("api/"):
        return JSONResponse({"detail": "No existe", "code": "http"}, status_code=404)
    with SessionLocal() as db:
        if not dispositivo_de(request, db):
            return RedirectResponse("/acceso", status_code=303)
    return HTMLResponse(INDEX, headers={"Cache-Control": "no-cache"})
