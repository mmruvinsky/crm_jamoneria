import hmac
import os
from datetime import date, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from . import models, schemas
from .db import Base, engine, get_db
from .util import dias_hasta_aniversario, hoy, normalizar_telefono

STATIC = Path(__file__).parent / "static"
ACCESS_KEY = os.getenv("ACCESS_KEY", "")  # vacío = sin clave
COOKIE = "crm_acceso"

Base.metadata.create_all(engine)

app = FastAPI(title="CRM MM Jamonería")


# --- Acceso: clave compartida opcional, se pone una vez por estación ---------

@app.middleware("http")
async def clave_compartida(request: Request, call_next):
    if not ACCESS_KEY or request.url.path in ("/acceso", "/healthz") or request.url.path.startswith("/static/icons/"):
        return await call_next(request)
    if hmac.compare_digest(request.cookies.get(COOKIE, ""), ACCESS_KEY):
        return await call_next(request)
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Falta la clave de acceso"}, status_code=401)
    return RedirectResponse("/acceso")


_FORM = """<!doctype html><html lang=es><meta name=viewport content="width=device-width,initial-scale=1">
<title>Acceso</title><body style="font-family:system-ui;background:#231f20;color:#efe6d8;display:grid;place-items:center;height:100vh;margin:0">
<form method=post style="display:grid;gap:14px;width:280px"><img src="/static/icons/logo-blanco.svg" alt="Miguel Martín Jamonería" style="width:200px;margin:0 auto 10px">{err}
<input name=clave type=password placeholder="Clave del restaurante" autofocus style="padding:14px;font-size:18px;border-radius:8px;border:0">
<button style="padding:14px;font-size:18px;border-radius:8px;border:0;background:#8e181d;color:#fff">Entrar</button></form>"""


@app.get("/acceso", response_class=HTMLResponse)
def acceso_form():
    return _FORM.format(err="")


@app.post("/acceso")
def acceso(clave: str = Form("")):
    if ACCESS_KEY and hmac.compare_digest(clave, ACCESS_KEY):
        r = RedirectResponse("/", status_code=303)
        r.set_cookie(COOKIE, clave, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax",
                     secure=os.getenv("COOKIE_SECURE", "1") == "1")
        return r
    return HTMLResponse(_FORM.format(err="<p style='color:#f88'>Clave incorrecta</p>"), status_code=401)


@app.get("/healthz")
def healthz():
    return {"ok": True}


# --- Clientes -----------------------------------------------------------------

def _cliente_o_404(db: Session, cid: int) -> models.Cliente:
    c = db.get(models.Cliente, cid)
    if not c:
        raise HTTPException(404, "Cliente no encontrado")
    return c


@app.get("/api/clientes", response_model=list[schemas.ClienteResumen])
def buscar_clientes(q: str = "", db: Session = Depends(get_db)):
    stmt = select(models.Cliente)
    q = q.strip()
    if q:
        conds = [models.Cliente.nombre.ilike(f"%{q}%"), models.Cliente.empresa.ilike(f"%{q}%")]
        digitos = "".join(ch for ch in q if ch.isdigit())
        if len(digitos) >= 3:
            conds.append(models.Cliente.telefono_norm.contains(digitos[-10:]))
        stmt = stmt.where(or_(*conds)).order_by(models.Cliente.nombre)
    else:
        stmt = stmt.order_by(models.Cliente.actualizado.desc())
    return db.scalars(stmt.limit(30)).all()


@app.post("/api/clientes", response_model=schemas.ClienteOut, status_code=201)
def crear_cliente(data: schemas.ClienteIn, db: Session = Depends(get_db)):
    norm = normalizar_telefono(data.telefono)
    if norm:
        existe = db.scalar(select(models.Cliente).where(models.Cliente.telefono_norm == norm))
        if existe:
            raise HTTPException(409, f"Ya existe un cliente con ese teléfono: {existe.nombre} (#{existe.id})")
    c = models.Cliente(**data.model_dump(), telefono_norm=norm)
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


@app.get("/api/clientes/{cid}", response_model=schemas.ClienteOut)
def ver_cliente(cid: int, db: Session = Depends(get_db)):
    stmt = (select(models.Cliente).where(models.Cliente.id == cid)
            .options(selectinload(models.Cliente.notas), selectinload(models.Cliente.visitas),
                     selectinload(models.Cliente.leyendas)))
    c = db.scalar(stmt)
    if not c:
        raise HTTPException(404, "Cliente no encontrado")
    return c


@app.put("/api/clientes/{cid}", response_model=schemas.ClienteOut)
def editar_cliente(cid: int, data: schemas.ClienteIn, db: Session = Depends(get_db)):
    c = _cliente_o_404(db, cid)
    for k, v in data.model_dump().items():
        setattr(c, k, v)
    c.telefono_norm = normalizar_telefono(data.telefono)
    db.commit()
    db.refresh(c)
    return c


@app.delete("/api/clientes/{cid}", status_code=204)
def borrar_cliente(cid: int, db: Session = Depends(get_db)):
    """Derecho a borrar la ficha (Ley 25.326). Borra notas, visitas y leyendas."""
    c = _cliente_o_404(db, cid)
    db.delete(c)
    db.commit()


@app.post("/api/clientes/{cid}/notas", response_model=schemas.NotaOut, status_code=201)
def agregar_nota(cid: int, data: schemas.NotaIn, db: Session = Depends(get_db)):
    _cliente_o_404(db, cid)
    n = models.Nota(cliente_id=cid, **data.model_dump())
    db.add(n)
    db.commit()
    db.refresh(n)
    return n


@app.delete("/api/notas/{nid}", status_code=204)
def borrar_nota(nid: int, db: Session = Depends(get_db)):
    n = db.get(models.Nota, nid)
    if n:
        db.delete(n)
        db.commit()


@app.post("/api/clientes/{cid}/visitas", response_model=schemas.VisitaOut, status_code=201)
def agregar_visita(cid: int, data: schemas.VisitaIn, db: Session = Depends(get_db)):
    _cliente_o_404(db, cid)
    d = data.model_dump()
    d["fecha"] = d["fecha"] or hoy()
    v = models.Visita(cliente_id=cid, **d)
    db.add(v)
    db.commit()
    db.refresh(v)
    return v


@app.post("/api/clientes/{cid}/leyendas", response_model=schemas.LeyendaOut, status_code=201)
def agregar_leyenda(cid: int, data: schemas.LeyendaIn, db: Session = Depends(get_db)):
    _cliente_o_404(db, cid)
    l = models.Leyenda(cliente_id=cid, **data.model_dump())
    db.add(l)
    db.commit()
    db.refresh(l)
    return l


@app.put("/api/leyendas/{lid}", response_model=schemas.LeyendaOut)
def editar_leyenda(lid: int, data: schemas.LeyendaIn, db: Session = Depends(get_db)):
    l = db.get(models.Leyenda, lid)
    if not l:
        raise HTTPException(404, "Leyenda no encontrada")
    for k, v in data.model_dump().items():
        setattr(l, k, v)
    db.commit()
    db.refresh(l)
    return l


# --- Reservas -----------------------------------------------------------------

def _vincular_cliente(db: Session, r: models.Reserva, crear: bool):
    if r.cliente_id:
        _cliente_o_404(db, r.cliente_id)
        return
    norm = normalizar_telefono(r.telefono)
    if norm:
        c = db.scalar(select(models.Cliente).where(models.Cliente.telefono_norm == norm))
        if c:
            r.cliente_id = c.id
            return
    if crear:
        c = models.Cliente(nombre=r.nombre, telefono=r.telefono, telefono_norm=norm)
        db.add(c)
        db.flush()
        r.cliente_id = c.id


@app.get("/api/reservas", response_model=list[schemas.ReservaOut])
def listar_reservas(fecha: date | None = None, db: Session = Depends(get_db)):
    fecha = fecha or hoy()
    stmt = (select(models.Reserva).where(models.Reserva.fecha == fecha)
            .options(selectinload(models.Reserva.cliente))
            .order_by(models.Reserva.hora.is_(None), models.Reserva.hora, models.Reserva.id))
    return db.scalars(stmt).all()


@app.post("/api/reservas", response_model=schemas.ReservaOut, status_code=201)
def crear_reserva(data: schemas.ReservaIn, crear_cliente: bool = True, db: Session = Depends(get_db)):
    r = models.Reserva(**data.model_dump())
    _vincular_cliente(db, r, crear_cliente)
    db.add(r)
    db.commit()
    db.refresh(r)
    return r


@app.put("/api/reservas/{rid}", response_model=schemas.ReservaOut)
def editar_reserva(rid: int, data: schemas.ReservaIn, db: Session = Depends(get_db)):
    r = db.get(models.Reserva, rid)
    if not r:
        raise HTTPException(404, "Reserva no encontrada")
    for k, v in data.model_dump().items():
        setattr(r, k, v)
    _vincular_cliente(db, r, crear=False)
    db.commit()
    db.refresh(r)
    return r


@app.post("/api/reservas/{rid}/llego", response_model=schemas.ReservaOut)
def marcar_llegada(rid: int, db: Session = Depends(get_db)):
    """Marca que la reserva llegó y deja registrada la visita en la ficha."""
    r = db.get(models.Reserva, rid)
    if not r:
        raise HTTPException(404, "Reserva no encontrada")
    if r.estado != "llego":
        r.estado = "llego"
        _vincular_cliente(db, r, crear=True)
        ya = db.scalar(select(models.Visita).where(models.Visita.reserva_id == r.id))
        if not ya:
            db.add(models.Visita(cliente_id=r.cliente_id, reserva_id=r.id, fecha=r.fecha, mesa=r.mesa,
                                 personas=r.personas, ocasion=r.ocasion))
    db.commit()
    db.refresh(r)
    return r


@app.delete("/api/reservas/{rid}", status_code=204)
def borrar_reserva(rid: int, db: Session = Depends(get_db)):
    r = db.get(models.Reserva, rid)
    if r:
        db.delete(r)
        db.commit()


# --- Briefing del servicio ----------------------------------------------------

def _alertas(c: models.Cliente, fecha: date, ultima_visita: date | None) -> list[dict]:
    a = []
    if c.alergias:
        a.append({"tipo": "alergia", "texto": f"Alergia / restricción: {c.alergias}"})
    if c.nivel == "vip":
        a.append({"tipo": "vip", "texto": "Cliente VIP"})
    elif c.nivel == "frecuente":
        a.append({"tipo": "frecuente", "texto": "Cliente frecuente"})
    for campo, nombre in (("cumpleanos", "Cumpleaños"), ("aniversario", "Aniversario")):
        dias = dias_hasta_aniversario(getattr(c, campo), fecha)
        if dias is not None and dias <= 7:
            cuando = "HOY" if dias == 0 else f"en {dias} día{'s' if dias > 1 else ''}"
            a.append({"tipo": campo, "texto": f"{nombre} {cuando}"})
    if ultima_visita is None:
        a.append({"tipo": "primera", "texto": "Primera visita registrada"})
    elif (fecha - ultima_visita).days > 30:
        a.append({"tipo": "vuelve", "texto": f"Vuelve después de {(fecha - ultima_visita).days} días"})
    return a


@app.get("/api/briefing")
def briefing(fecha: date | None = None, db: Session = Depends(get_db)):
    fecha = fecha or hoy()
    reservas = db.scalars(
        select(models.Reserva).where(models.Reserva.fecha == fecha, models.Reserva.estado != "cancelada")
        .options(selectinload(models.Reserva.cliente).selectinload(models.Cliente.notas),
                 selectinload(models.Reserva.cliente).selectinload(models.Cliente.visitas),
                 selectinload(models.Reserva.cliente).selectinload(models.Cliente.leyendas))
        .order_by(models.Reserva.hora.is_(None), models.Reserva.hora)
    ).all()

    items = []
    for r in reservas:
        c = r.cliente
        item = {"reserva": schemas.ReservaOut.model_validate(r).model_dump(mode="json"), "cliente": None,
                "alertas": [], "notas": [], "leyendas": []}
        if c:
            previas = [v.fecha for v in c.visitas if v.fecha < fecha]
            item["cliente"] = {
                "id": c.id, "nombre": c.nombre, "empresa": c.empresa, "cargo": c.cargo, "nivel": c.nivel,
                "platos_favoritos": c.platos_favoritos, "vinos_favoritos": c.vinos_favoritos,
                "punto_carne": c.punto_carne, "mesa_preferida": c.mesa_preferida,
                "preferencias_servicio": c.preferencias_servicio, "no_le_gusta": c.no_le_gusta,
                "familiares": c.familiares, "idioma": c.idioma, "notas_equipo": c.notas_equipo,
                "visitas": len(previas),
            }
            item["alertas"] = _alertas(c, fecha, max(previas) if previas else None)
            item["notas"] = [{"texto": n.texto, "autor": n.autor, "creado": n.creado.isoformat()} for n in c.notas[:3]]
            item["leyendas"] = [schemas.LeyendaOut.model_validate(l).model_dump(mode="json")
                                for l in c.leyendas if l.estado != "hecha"]
        items.append(item)

    # cumpleaños y aniversarios de la semana, vengan o no
    semana = []
    for c in db.scalars(select(models.Cliente).where(
            or_(models.Cliente.cumpleanos.is_not(None), models.Cliente.aniversario.is_not(None)))):
        for campo, nombre in (("cumpleanos", "Cumpleaños"), ("aniversario", "Aniversario")):
            dias = dias_hasta_aniversario(getattr(c, campo), fecha)
            if dias is not None and dias <= 7:
                semana.append({"cliente_id": c.id, "nombre": c.nombre, "tipo": nombre, "dias": dias,
                               "telefono": c.telefono, "consentimiento_whatsapp": c.consentimiento_whatsapp})
    semana.sort(key=lambda x: x["dias"])

    return {
        "fecha": fecha.isoformat(),
        "cubiertos": sum(r.personas for r in reservas),
        "reservas": items,
        "fechas_especiales_semana": semana,
    }


# --- PWA ----------------------------------------------------------------------

app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/{_path:path}", response_class=HTMLResponse)
def spa(_path: str):
    return FileResponse(STATIC / "index.html")
