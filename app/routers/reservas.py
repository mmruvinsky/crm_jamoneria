from datetime import date

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from .. import fichas, idempotencia, models, schemas
from ..auth import Actor, get_actor, requiere
from ..db import get_db
from ..errores import ApiError, no_encontrado
from ..util import dias_hasta_aniversario, hoy, normalizar_telefono

router = APIRouter(prefix="/api")


def _reserva_o_404(db: Session, rid: int) -> models.Reserva:
    r = db.get(models.Reserva, rid)
    if not r:
        raise no_encontrado("Reserva")
    return r


def _ficha_nueva(db: Session, actor: Actor, r: models.Reserva) -> None:
    c = fichas.crear(db, actor, {"nombre": r.nombre, "telefono": r.telefono})
    r.cliente_id = c.id


def _vincular(
    db: Session, actor: Actor, r: models.Reserva, cliente_id: int | None, crear_ficha: bool
) -> bool:
    """Vincula la reserva a una ficha. Devuelve False si quedó sin ficha.

    Con teléfono: usa la ficha de ese teléfono o crea una. Sin teléfono: solo crea una ficha
    si la persona lo confirmó (`crear_ficha`), para no duplicar a cada "Juan".
    """
    if cliente_id:
        r.cliente_id = fichas.cliente_o_404(db, cliente_id).id
        return True
    if r.cliente_id:
        return True
    norm = normalizar_telefono(r.telefono)
    if norm:
        existente = fichas.por_telefono(db, norm)
        if existente:
            r.cliente_id = existente.id
        else:
            _ficha_nueva(db, actor, r)
        return True
    if crear_ficha:
        _ficha_nueva(db, actor, r)
        return True
    return False


def _cargar(db: Session, rid: int) -> models.Reserva | None:
    return db.scalar(
        select(models.Reserva)
        .where(models.Reserva.id == rid)
        .options(selectinload(models.Reserva.cliente))
        .execution_options(populate_existing=True)
    )


@router.get("/reservas", response_model=list[schemas.ReservaOut])
def listar_reservas(fecha: date | None = None, db: Session = Depends(get_db), _: Actor = Depends(get_actor)):
    stmt = (
        select(models.Reserva)
        .where(models.Reserva.fecha == (fecha or hoy()))
        .options(selectinload(models.Reserva.cliente))
        .order_by(models.Reserva.hora.is_(None), models.Reserva.hora, models.Reserva.id)
    )
    return db.scalars(stmt).all()


@router.post("/reservas", response_model=schemas.ReservaOut, status_code=201)
def crear_reserva(
    data: schemas.ReservaCrear,
    request: Request,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
):
    def crear() -> int:
        datos = data.model_dump(exclude={"crear_ficha", "cliente_id"})
        r = models.Reserva(**datos)
        _vincular(db, actor, r, data.cliente_id, data.crear_ficha)
        db.add(r)
        db.flush()
        actor.auditar(db, "crear", "reserva", r.id)
        return r.id

    return idempotencia.ejecutar(db, request, actor.id, crear, lambda i: _cargar(db, i))


@router.put("/reservas/{rid}", response_model=schemas.ReservaOut)
def editar_reserva(
    rid: int,
    data: schemas.ReservaIn,
    db: Session = Depends(get_db),
    actor: Actor = Depends(requiere("gerente")),
):
    r = _reserva_o_404(db, rid)
    datos = data.model_dump()
    cliente_id = datos.pop("cliente_id")
    for k, v in datos.items():
        setattr(r, k, v)
    if cliente_id:
        r.cliente_id = fichas.cliente_o_404(db, cliente_id).id
    elif not r.cliente_id and (existente := fichas.por_telefono(db, normalizar_telefono(r.telefono))):
        r.cliente_id = existente.id
    actor.auditar(db, "editar", "reserva", rid)
    db.commit()
    return _cargar(db, rid)


@router.post("/reservas/{rid}/llego", response_model=schemas.ReservaOut)
def marcar_llegada(
    rid: int,
    data: schemas.LlegoIn | None = Body(default=None),
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_actor),
):
    """Marca que llegó y registra la visita en la ficha.

    Si la reserva no tiene ficha ni teléfono, responde 409 `requiere_ficha`: la PWA ofrece elegir
    una ficha parecida, crear una nueva (con confirmación) o marcar la llegada sin ficha.
    """
    data = data or schemas.LlegoIn()
    r = _reserva_o_404(db, rid)
    if r.estado == "llego":
        return _cargar(db, rid)
    if r.estado == "cancelada":
        raise ApiError(409, "La reserva está cancelada", "reserva_cancelada")
    con_ficha = _vincular(db, actor, r, data.cliente_id, data.crear_ficha)
    if not con_ficha and not data.sin_ficha:
        raise ApiError(
            409, "Esta reserva no tiene ficha. Elegí una ficha o creá una nueva.", "requiere_ficha"
        )
    r.estado = "llego"
    if con_ficha:
        ya = db.scalar(select(models.Visita).where(models.Visita.reserva_id == r.id))
        if not ya:
            v = models.Visita(
                cliente_id=r.cliente_id, reserva_id=r.id, fecha=r.fecha, mesa=r.mesa,
                personas=r.personas, ocasion=r.ocasion, autor_id=actor.id,
            )  # fmt: skip
            db.add(v)
            db.flush()
            actor.auditar(db, "crear", "visita", v.id)
    actor.auditar(db, "editar", "reserva", rid, detalle="llegó" + ("" if con_ficha else " (sin ficha)"))
    db.commit()
    return _cargar(db, rid)


@router.delete("/reservas/{rid}", status_code=204)
def borrar_reserva(rid: int, db: Session = Depends(get_db), actor: Actor = Depends(requiere("gerente"))):
    db.delete(_reserva_o_404(db, rid))
    actor.auditar(db, "borrar", "reserva", rid)
    db.commit()


# --- Briefing del servicio ----------------------------------------------------


def _alertas(c: models.Cliente, fecha: date, ultima: models.Visita | None) -> list[dict]:
    ultima_visita = ultima.fecha if ultima else None
    a = []
    if c.tiene_alergias:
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
    ew = ultima.encuesta_whatsapp if ultima else None
    if ew and ew.estado == "respondida" and ew.experiencia in ("regular", "mala"):
        a.append(
            {"tipo": "encuesta", "texto": f"La última vez calificó su experiencia como {ew.experiencia}"}
        )
    if ultima and ultima.encuesta and ultima.encuesta.problemas:
        e = ultima.encuesta
        texto = "La última vez falló: " + ", ".join(e.problemas) + (f" ({e.plato})" if e.plato else "")
        a.append({"tipo": "encuesta", "texto": texto})
    if not c.consentimiento_datos:
        a.append({"tipo": "consentimiento", "texto": "Sin consentimiento de datos: pedirlo"})
    return a


def _encuestas_por_reserva(db: Session, ids: list[int]) -> dict[int, models.Encuesta]:
    """La encuesta de cada reserva: en la reserva (llegó sin ficha) o en su visita."""
    if not ids:
        return {}
    filas = db.execute(
        select(models.Encuesta, models.Visita.reserva_id)
        .outerjoin(models.Visita, models.Encuesta.visita_id == models.Visita.id)
        .where(or_(models.Encuesta.reserva_id.in_(ids), models.Visita.reserva_id.in_(ids)))
    ).all()
    return {e.reserva_id or rid: e for e, rid in filas}


@router.get("/briefing")
def briefing(fecha: date | None = None, db: Session = Depends(get_db), _: Actor = Depends(get_actor)):
    fecha = fecha or hoy()
    cli = selectinload(models.Reserva.cliente)
    reservas = db.scalars(
        select(models.Reserva)
        .where(models.Reserva.fecha == fecha, models.Reserva.estado != "cancelada")
        .options(
            cli.selectinload(models.Cliente.notas),
            cli.selectinload(models.Cliente.visitas).selectinload(models.Visita.encuesta),
            cli.selectinload(models.Cliente.visitas).selectinload(models.Visita.encuesta_whatsapp),
            cli.selectinload(models.Cliente.leyendas),
        )
        .order_by(models.Reserva.hora.is_(None), models.Reserva.hora, models.Reserva.id)
    ).all()

    encuestas = _encuestas_por_reserva(db, [r.id for r in reservas])
    items = []
    for r in reservas:
        c = r.cliente
        e = encuestas.get(r.id)
        item = {
            "reserva": schemas.ReservaOut.model_validate(r).model_dump(mode="json"),
            "encuesta": schemas.EncuestaOut.model_validate(e).model_dump(mode="json") if e else None,
            "cliente": None, "alertas": [], "notas": [], "leyendas": [],
        }  # fmt: skip
        if c:
            # las visitas vienen de la más nueva a la más vieja
            previas = [v for v in c.visitas if v.fecha < fecha]
            item["cliente"] = {
                "id": c.id, "nombre": c.nombre, "empresa": c.empresa, "cargo": c.cargo, "nivel": c.nivel,
                "platos_favoritos": c.platos_favoritos, "vinos_favoritos": c.vinos_favoritos,
                "punto_carne": c.punto_carne, "mesa_preferida": c.mesa_preferida,
                "preferencias_servicio": c.preferencias_servicio, "no_le_gusta": c.no_le_gusta,
                "familiares": c.familiares, "idioma": c.idioma, "notas_equipo": c.notas_equipo,
                "consentimiento_datos": c.consentimiento_datos, "visitas": len(previas),
            }  # fmt: skip
            item["alertas"] = _alertas(c, fecha, previas[0] if previas else None)
            # lo que contó por WhatsApp después de su última visita
            ew = previas[0].encuesta_whatsapp if previas else None
            if ew and ew.estado == "respondida":
                item["cliente"]["opinion"] = {"lo_mejor": ew.lo_mejor, "mejorar": ew.mejorar}
            item["notas"] = [
                {"texto": n.texto, "autor": n.autor_nombre, "creado": n.creado.isoformat()}
                for n in c.notas[:3]
            ]
            item["leyendas"] = [
                schemas.LeyendaOut.model_validate(le).model_dump(mode="json")
                for le in c.leyendas
                if le.estado != "hecha"
            ]
        items.append(item)

    # cumpleaños y aniversarios de la semana, vengan o no
    semana = []
    con_fechas = select(models.Cliente).where(
        or_(models.Cliente.cumpleanos.is_not(None), models.Cliente.aniversario.is_not(None))
    )
    for c in db.scalars(con_fechas):
        for campo, nombre in (("cumpleanos", "Cumpleaños"), ("aniversario", "Aniversario")):
            dias = dias_hasta_aniversario(getattr(c, campo), fecha)
            if dias is not None and dias <= 7:
                semana.append({
                    "cliente_id": c.id, "nombre": c.nombre, "tipo": nombre, "dias": dias,
                    "telefono": c.telefono, "consentimiento_whatsapp": c.consentimiento_whatsapp,
                })  # fmt: skip
    semana.sort(key=lambda x: x["dias"])

    return {
        "fecha": fecha.isoformat(),
        "cubiertos": sum(r.personas for r in reservas),
        "reservas": items,
        "fechas_especiales_semana": semana,
    }
