import json

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, selectinload

from .. import fichas, idempotencia, models, schemas
from ..auth import Actor, get_actor, requiere
from ..db import get_db
from ..errores import no_encontrado, sin_permiso
from ..util import hoy, normalizar_telefono, normalizar_texto

router = APIRouter(prefix="/api")


def cargar_ficha(db: Session, cid: int) -> models.Cliente | None:
    stmt = (
        select(models.Cliente)
        .where(models.Cliente.id == cid)
        .options(
            selectinload(models.Cliente.notas),
            selectinload(models.Cliente.visitas).selectinload(models.Visita.encuesta),
            selectinload(models.Cliente.visitas).selectinload(models.Visita.encuesta_whatsapp),
            selectinload(models.Cliente.leyendas),
            selectinload(models.Cliente.consentimiento_datos_por),
        )
        .execution_options(populate_existing=True)
    )
    return db.scalar(stmt)


def condicion_busqueda(q: str):
    """Nombre o empresa sin acentos (todas las palabras) o parte del teléfono."""
    terminos = normalizar_texto(q).split()[:6]
    conds = []
    if terminos:
        conds.append(and_(*[models.Cliente.busqueda.contains(t, autoescape=True) for t in terminos]))
    digitos = "".join(ch for ch in q if ch.isdigit())
    if len(digitos) >= 3:
        conds.append(models.Cliente.telefono_norm.contains(digitos[-10:], autoescape=True))
    return or_(*conds) if conds else None


@router.get("/clientes", response_model=schemas.PaginaClientes)
def buscar_clientes(
    q: str = Query("", max_length=120),
    offset: int = Query(0, ge=0, le=100_000),
    limite: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db),
    _: Actor = Depends(get_actor),
):
    stmt = select(models.Cliente)
    cond = condicion_busqueda(q.strip())
    if cond is not None:
        stmt = stmt.where(cond).order_by(models.Cliente.nombre, models.Cliente.id)
    else:
        stmt = stmt.order_by(models.Cliente.actualizado.desc(), models.Cliente.id.desc())
    filas = db.scalars(stmt.offset(offset).limit(limite + 1)).all()
    return {"items": filas[:limite], "offset": offset, "limite": limite, "hay_mas": len(filas) > limite}


@router.post("/clientes", response_model=schemas.ClienteOut, status_code=201)
def crear_cliente(
    data: schemas.ClienteIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
):
    return idempotencia.ejecutar(
        db, request, actor.id, lambda: fichas.crear(db, actor, data.model_dump()).id,
        lambda i: cargar_ficha(db, i),
    )  # fmt: skip


@router.get("/clientes/{cid}", response_model=schemas.ClienteOut)
def ver_cliente(cid: int, db: Session = Depends(get_db), _: Actor = Depends(get_actor)):
    c = cargar_ficha(db, cid)
    if not c:
        raise no_encontrado("Cliente")
    return c


@router.put("/clientes/{cid}", response_model=schemas.ClienteOut)
def editar_cliente(
    cid: int,
    data: schemas.ClienteIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(requiere("gerente")),
):
    c = fichas.cliente_o_404(db, cid)
    datos = data.model_dump()
    norm = normalizar_telefono(datos["telefono"])
    if existente := fichas.por_telefono(db, norm, excepto=cid):
        raise fichas.error_telefono(existente)
    fichas.registrar_consentimiento(c, datos.pop("consentimiento_datos"), actor)
    for k, v in datos.items():
        setattr(c, k, v)
    c.telefono_norm = norm
    actor.auditar(db, "editar", "cliente", cid)
    db.commit()
    return cargar_ficha(db, cid)


@router.delete("/clientes/{cid}", status_code=204)
def borrar_cliente(cid: int, db: Session = Depends(get_db), actor: Actor = Depends(requiere("gerente"))):
    fichas.borrar(db, actor, fichas.cliente_o_404(db, cid))
    db.commit()


@router.post("/clientes/{cid}/fusionar", response_model=schemas.ClienteOut)
def fusionar_clientes(
    cid: int,
    data: schemas.FusionIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(requiere("gerente")),
):
    """La ficha `cid` queda; la otra pasa sus notas, visitas, leyendas y reservas y se borra."""
    fichas.fusionar(db, actor, cid, data.otro_id)
    db.commit()
    return cargar_ficha(db, cid)


@router.get("/clientes/{cid}/exportar")
def exportar_cliente(cid: int, db: Session = Depends(get_db), actor: Actor = Depends(requiere("dueno"))):
    """Todos los datos de una persona (derecho de acceso, Ley 25.326)."""
    c = cargar_ficha(db, cid)
    if not c:
        raise no_encontrado("Cliente")
    reservas = db.scalars(
        select(models.Reserva).where(models.Reserva.cliente_id == cid).order_by(models.Reserva.fecha)
    ).all()
    # encuestas de reservas que llegaron sin ficha y después se vincularon (las demás van en cada visita)
    encuestas = db.scalars(
        select(models.Encuesta).where(models.Encuesta.reserva_id.in_([r.id for r in reservas]))
    ).all()
    datos = {
        "exportado": hoy().isoformat(),
        "ficha": schemas.ClienteOut.model_validate(c).model_dump(mode="json"),
        "reservas": [schemas.ReservaOut.model_validate(r).model_dump(mode="json", exclude={"cliente"})
                     for r in reservas],
        "encuestas_de_reservas": [schemas.EncuestaOut.model_validate(e).model_dump(mode="json")
                                  for e in encuestas],
    }  # fmt: skip
    actor.auditar(db, "exportar", "cliente", cid)
    db.commit()
    return Response(
        json.dumps(datos, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="cliente-{cid}.json"',
            "Cache-Control": "no-store",
        },
    )


# --- Notas, visitas y leyendas --------------------------------------------------


@router.post("/clientes/{cid}/notas", response_model=schemas.NotaOut, status_code=201)
def agregar_nota(
    cid: int,
    data: schemas.NotaIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
):
    fichas.cliente_o_404(db, cid)

    def crear() -> int:
        n = models.Nota(cliente_id=cid, texto=data.texto, autor_id=actor.id)
        db.add(n)
        db.flush()
        actor.auditar(db, "crear", "nota", n.id)
        return n.id

    return idempotencia.ejecutar(db, request, actor.id, crear, lambda i: db.get(models.Nota, i))


@router.delete("/notas/{nid}", status_code=204)
def borrar_nota(nid: int, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    n = db.get(models.Nota, nid)
    if not n:
        raise no_encontrado("Nota")
    if n.autor_id != actor.id and not actor.puede("gerente"):
        raise sin_permiso()
    db.delete(n)
    actor.auditar(db, "borrar", "nota", nid)
    db.commit()


@router.post("/clientes/{cid}/visitas", response_model=schemas.VisitaOut, status_code=201)
def agregar_visita(
    cid: int,
    data: schemas.VisitaIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
):
    fichas.cliente_o_404(db, cid)

    def crear() -> int:
        d = data.model_dump()
        d["fecha"] = d["fecha"] or hoy()
        v = models.Visita(cliente_id=cid, autor_id=actor.id, **d)
        db.add(v)
        db.flush()
        actor.auditar(db, "crear", "visita", v.id)
        return v.id

    return idempotencia.ejecutar(db, request, actor.id, crear, lambda i: db.get(models.Visita, i))


@router.post("/clientes/{cid}/leyendas", response_model=schemas.LeyendaOut, status_code=201)
def agregar_leyenda(
    cid: int,
    data: schemas.LeyendaIn,
    request: Request,
    db: Session = Depends(get_db),
    actor: Actor = Depends(requiere("gerente")),
):
    fichas.cliente_o_404(db, cid)

    def crear() -> int:
        le = models.Leyenda(cliente_id=cid, autor_id=actor.id, **data.model_dump())
        db.add(le)
        db.flush()
        actor.auditar(db, "crear", "leyenda", le.id)
        return le.id

    return idempotencia.ejecutar(db, request, actor.id, crear, lambda i: db.get(models.Leyenda, i))


@router.put("/leyendas/{lid}", response_model=schemas.LeyendaOut)
def editar_leyenda(
    lid: int,
    data: schemas.LeyendaIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(requiere("gerente")),
):
    le = db.get(models.Leyenda, lid)
    if not le:
        raise no_encontrado("Leyenda")
    for k, v in data.model_dump().items():
        setattr(le, k, v)
    actor.auditar(db, "editar", "leyenda", lid)
    db.commit()
    return le
