"""Esquema inicial: fichas, reservas, visitas, notas y leyendas, más usuarios, dispositivos,
sesiones, auditoría, idempotencia y límite de intentos.

En PostgreSQL activa pg_trgm para que las búsquedas con LIKE '%...%' usen índices.

Revision ID: 0001
Revises:
Create Date: 2026-12-07 20:50:59.297670
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "dispositivos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=60), nullable=False),
        sa.Column("tipo", sa.String(length=12), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column("ultimo_uso", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column("revocado", app.db.UTCDateTime(timezone=True), nullable=True),
        sa.CheckConstraint("tipo IN ('compartido', 'personal')", name=op.f("ck_dispositivos_tipo")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dispositivos")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_dispositivos_token_hash")),
    )
    op.create_table(
        "intentos_login",
        sa.Column("clave", sa.String(length=80), nullable=False),
        sa.Column("fallos", sa.Integer(), nullable=False),
        sa.Column("primer_fallo", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column("bloqueado_hasta", app.db.UTCDateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("clave", name=op.f("pk_intentos_login")),
    )
    op.create_table(
        "usuarios",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=80), nullable=False),
        sa.Column("rol", sa.String(length=10), nullable=False),
        sa.Column("pin_hash", sa.String(length=200), nullable=False),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint("rol IN ('mozo', 'gerente', 'dueno')", name=op.f("ck_usuarios_rol")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usuarios")),
        sa.UniqueConstraint("nombre", name=op.f("uq_usuarios_nombre")),
    )
    op.create_table(
        "auditoria",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=True),
        sa.Column("dispositivo_id", sa.Integer(), nullable=True),
        sa.Column("accion", sa.String(length=20), nullable=False),
        sa.Column("entidad", sa.String(length=20), nullable=False),
        sa.Column("entidad_id", sa.Integer(), nullable=True),
        sa.Column("detalle", sa.String(length=200), nullable=True),
        sa.CheckConstraint(
            "accion IN ('crear', 'editar', 'borrar', 'fusionar', 'exportar', 'login', 'login_fallido', 'revocar')",
            name=op.f("ck_auditoria_accion"),
        ),
        sa.ForeignKeyConstraint(
            ["dispositivo_id"],
            ["dispositivos.id"],
            name=op.f("fk_auditoria_dispositivo_id_dispositivos"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"],
            ["usuarios.id"],
            name=op.f("fk_auditoria_usuario_id_usuarios"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auditoria")),
    )
    with op.batch_alter_table("auditoria", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_auditoria_creado"), ["creado"], unique=False)
        batch_op.create_index(batch_op.f("ix_auditoria_dispositivo_id"), ["dispositivo_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_auditoria_entidad_entidad_id"), ["entidad", "entidad_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_auditoria_usuario_id"), ["usuario_id"], unique=False)

    op.create_table(
        "clientes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("telefono", sa.String(length=40), nullable=True),
        sa.Column("telefono_norm", sa.String(length=20), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("cumpleanos", sa.Date(), nullable=True),
        sa.Column("aniversario", sa.Date(), nullable=True),
        sa.Column("familiares", sa.Text(), nullable=True),
        sa.Column("empresa", sa.String(length=120), nullable=True),
        sa.Column("cargo", sa.String(length=120), nullable=True),
        sa.Column("idioma", sa.String(length=40), nullable=True),
        sa.Column("como_nos_conocio", sa.String(length=120), nullable=True),
        sa.Column("platos_favoritos", sa.Text(), nullable=True),
        sa.Column("vinos_favoritos", sa.Text(), nullable=True),
        sa.Column("punto_carne", sa.String(length=40), nullable=True),
        sa.Column("mesa_preferida", sa.String(length=40), nullable=True),
        sa.Column("preferencias_servicio", sa.Text(), nullable=True),
        sa.Column("no_le_gusta", sa.Text(), nullable=True),
        sa.Column("alergias", sa.Text(), nullable=True),
        sa.Column("nivel", sa.String(length=20), nullable=False),
        sa.Column("consentimiento_whatsapp", sa.Boolean(), nullable=False),
        sa.Column("consentimiento_datos", sa.Boolean(), nullable=False),
        sa.Column("consentimiento_datos_fecha", app.db.UTCDateTime(timezone=True), nullable=True),
        sa.Column("consentimiento_datos_por_id", sa.Integer(), nullable=True),
        sa.Column("notas_equipo", sa.Text(), nullable=True),
        sa.Column("busqueda", sa.String(length=250), nullable=False),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column("actualizado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint("nivel IN ('normal', 'frecuente', 'vip')", name=op.f("ck_clientes_nivel")),
        sa.ForeignKeyConstraint(
            ["consentimiento_datos_por_id"],
            ["usuarios.id"],
            name=op.f("fk_clientes_consentimiento_datos_por_id_usuarios"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clientes")),
    )
    with op.batch_alter_table("clientes", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_clientes_actualizado"), ["actualizado"], unique=False)
        batch_op.create_index(batch_op.f("ix_clientes_aniversario"), ["aniversario"], unique=False)
        batch_op.create_index(
            "ix_clientes_busqueda_trgm",
            ["busqueda"],
            unique=False,
            postgresql_using="gin",
            postgresql_ops={"busqueda": "gin_trgm_ops"},
        )
        batch_op.create_index(
            batch_op.f("ix_clientes_consentimiento_datos_por_id"),
            ["consentimiento_datos_por_id"],
            unique=False,
        )
        batch_op.create_index(batch_op.f("ix_clientes_cumpleanos"), ["cumpleanos"], unique=False)
        batch_op.create_index(batch_op.f("ix_clientes_nombre_id"), ["nombre", "id"], unique=False)
        batch_op.create_index(
            "ix_clientes_telefono_norm_trgm",
            ["telefono_norm"],
            unique=False,
            postgresql_using="gin",
            postgresql_ops={"telefono_norm": "gin_trgm_ops"},
        )
        batch_op.create_index(
            "uq_clientes_telefono_norm",
            ["telefono_norm"],
            unique=True,
            postgresql_where=sa.text("telefono_norm IS NOT NULL"),
            sqlite_where=sa.text("telefono_norm IS NOT NULL"),
        )

    op.create_table(
        "idempotencia",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=False),
        sa.Column("clave", sa.String(length=64), nullable=False),
        sa.Column("ruta", sa.String(length=120), nullable=False),
        sa.Column("recurso_id", sa.Integer(), nullable=False),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["usuario_id"],
            ["usuarios.id"],
            name=op.f("fk_idempotencia_usuario_id_usuarios"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_idempotencia")),
        sa.UniqueConstraint("usuario_id", "clave", name=op.f("uq_idempotencia_usuario_id_clave")),
    )
    with op.batch_alter_table("idempotencia", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_idempotencia_creado"), ["creado"], unique=False)

    op.create_table(
        "sesiones",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=False),
        sa.Column("dispositivo_id", sa.Integer(), nullable=False),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column("ultima_actividad", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column("expira", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["dispositivo_id"],
            ["dispositivos.id"],
            name=op.f("fk_sesiones_dispositivo_id_dispositivos"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"], ["usuarios.id"], name=op.f("fk_sesiones_usuario_id_usuarios"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sesiones")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sesiones_token_hash")),
    )
    with op.batch_alter_table("sesiones", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_sesiones_dispositivo_id"), ["dispositivo_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_sesiones_usuario_id"), ["usuario_id"], unique=False)

    op.create_table(
        "leyendas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=False),
        sa.Column("disparador", sa.Text(), nullable=False),
        sa.Column("gesto", sa.Text(), nullable=False),
        sa.Column("costo", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("responsable", sa.String(length=80), nullable=True),
        sa.Column("fecha_objetivo", sa.Date(), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("reaccion", sa.Text(), nullable=True),
        sa.Column("autor_id", sa.Integer(), nullable=True),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint("estado IN ('idea', 'preparada', 'hecha')", name=op.f("ck_leyendas_estado")),
        sa.CheckConstraint("costo IS NULL OR costo >= 0", name=op.f("ck_leyendas_costo")),
        sa.ForeignKeyConstraint(
            ["autor_id"], ["usuarios.id"], name=op.f("fk_leyendas_autor_id_usuarios"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["cliente_id"], ["clientes.id"], name=op.f("fk_leyendas_cliente_id_clientes"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leyendas")),
    )
    with op.batch_alter_table("leyendas", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_leyendas_autor_id"), ["autor_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_leyendas_cliente_id"), ["cliente_id"], unique=False)

    op.create_table(
        "notas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("autor_id", sa.Integer(), nullable=True),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["autor_id"], ["usuarios.id"], name=op.f("fk_notas_autor_id_usuarios"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["cliente_id"], ["clientes.id"], name=op.f("fk_notas_cliente_id_clientes"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notas")),
    )
    with op.batch_alter_table("notas", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_notas_autor_id"), ["autor_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_notas_cliente_id_creado"), ["cliente_id", "creado"], unique=False
        )

    op.create_table(
        "reservas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=True),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("telefono", sa.String(length=40), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("hora", sa.Time(), nullable=True),
        sa.Column("personas", sa.Integer(), nullable=False),
        sa.Column("mesa", sa.String(length=40), nullable=True),
        sa.Column("ocasion", sa.String(length=120), nullable=True),
        sa.Column("notas", sa.Text(), nullable=True),
        sa.Column("origen", sa.String(length=20), nullable=True),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "estado IN ('confirmada', 'llego', 'no_vino', 'cancelada')", name=op.f("ck_reservas_estado")
        ),
        sa.CheckConstraint(
            "origen IS NULL OR origen IN ('whatsapp', 'telefono', 'presencial')",
            name=op.f("ck_reservas_origen"),
        ),
        sa.CheckConstraint("personas BETWEEN 1 AND 100", name=op.f("ck_reservas_personas")),
        sa.ForeignKeyConstraint(
            ["cliente_id"], ["clientes.id"], name=op.f("fk_reservas_cliente_id_clientes"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reservas")),
    )
    with op.batch_alter_table("reservas", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_reservas_cliente_id"), ["cliente_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_reservas_fecha_hora"), ["fecha", "hora"], unique=False)

    op.create_table(
        "visitas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=False),
        sa.Column("reserva_id", sa.Integer(), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("mesa", sa.String(length=40), nullable=True),
        sa.Column("personas", sa.Integer(), nullable=True),
        sa.Column("ocasion", sa.String(length=120), nullable=True),
        sa.Column("total", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("satisfaccion", sa.Integer(), nullable=True),
        sa.Column("notas", sa.Text(), nullable=True),
        sa.Column("autor_id", sa.Integer(), nullable=True),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "personas IS NULL OR personas BETWEEN 1 AND 100", name=op.f("ck_visitas_personas")
        ),
        sa.CheckConstraint(
            "satisfaccion IS NULL OR satisfaccion BETWEEN 1 AND 5", name=op.f("ck_visitas_satisfaccion")
        ),
        sa.CheckConstraint("total IS NULL OR total >= 0", name=op.f("ck_visitas_total")),
        sa.ForeignKeyConstraint(
            ["autor_id"], ["usuarios.id"], name=op.f("fk_visitas_autor_id_usuarios"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["cliente_id"], ["clientes.id"], name=op.f("fk_visitas_cliente_id_clientes"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["reserva_id"], ["reservas.id"], name=op.f("fk_visitas_reserva_id_reservas"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visitas")),
        sa.UniqueConstraint("reserva_id", name=op.f("uq_visitas_reserva_id")),
    )
    with op.batch_alter_table("visitas", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_visitas_autor_id"), ["autor_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_visitas_cliente_id_fecha"), ["cliente_id", "fecha"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_visitas_fecha"), ["fecha"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("visitas", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_visitas_fecha"))
        batch_op.drop_index(batch_op.f("ix_visitas_cliente_id_fecha"))
        batch_op.drop_index(batch_op.f("ix_visitas_autor_id"))

    op.drop_table("visitas")
    with op.batch_alter_table("reservas", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_reservas_fecha_hora"))
        batch_op.drop_index(batch_op.f("ix_reservas_cliente_id"))

    op.drop_table("reservas")
    with op.batch_alter_table("notas", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_notas_cliente_id_creado"))
        batch_op.drop_index(batch_op.f("ix_notas_autor_id"))

    op.drop_table("notas")
    with op.batch_alter_table("leyendas", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_leyendas_cliente_id"))
        batch_op.drop_index(batch_op.f("ix_leyendas_autor_id"))

    op.drop_table("leyendas")
    with op.batch_alter_table("sesiones", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_sesiones_usuario_id"))
        batch_op.drop_index(batch_op.f("ix_sesiones_dispositivo_id"))

    op.drop_table("sesiones")
    with op.batch_alter_table("idempotencia", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_idempotencia_creado"))

    op.drop_table("idempotencia")
    with op.batch_alter_table("clientes", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_clientes_telefono_norm",
            postgresql_where=sa.text("telefono_norm IS NOT NULL"),
            sqlite_where=sa.text("telefono_norm IS NOT NULL"),
        )
        batch_op.drop_index(
            "ix_clientes_telefono_norm_trgm",
            postgresql_using="gin",
            postgresql_ops={"telefono_norm": "gin_trgm_ops"},
        )
        batch_op.drop_index(batch_op.f("ix_clientes_nombre_id"))
        batch_op.drop_index(batch_op.f("ix_clientes_cumpleanos"))
        batch_op.drop_index(batch_op.f("ix_clientes_consentimiento_datos_por_id"))
        batch_op.drop_index(
            "ix_clientes_busqueda_trgm", postgresql_using="gin", postgresql_ops={"busqueda": "gin_trgm_ops"}
        )
        batch_op.drop_index(batch_op.f("ix_clientes_aniversario"))
        batch_op.drop_index(batch_op.f("ix_clientes_actualizado"))

    op.drop_table("clientes")
    with op.batch_alter_table("auditoria", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_auditoria_usuario_id"))
        batch_op.drop_index(batch_op.f("ix_auditoria_entidad_entidad_id"))
        batch_op.drop_index(batch_op.f("ix_auditoria_dispositivo_id"))
        batch_op.drop_index(batch_op.f("ix_auditoria_creado"))

    op.drop_table("auditoria")
    op.drop_table("usuarios")
    op.drop_table("intentos_login")
    op.drop_table("dispositivos")
