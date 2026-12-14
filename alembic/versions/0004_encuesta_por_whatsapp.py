"""Encuesta por WhatsApp del día siguiente.

Una por visita: estado del envío, respuestas del cliente y si el gerente ya lo llamó.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "encuestas_whatsapp",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("visita_id", sa.Integer(), nullable=False),
        sa.Column("estado", sa.String(length=12), nullable=False),
        sa.Column("canal", sa.String(length=10), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=True),
        sa.Column("enviada", app.db.UTCDateTime(timezone=True), nullable=True),
        sa.Column("enviada_por_id", sa.Integer(), nullable=True),
        sa.Column("vence", app.db.UTCDateTime(timezone=True), nullable=True),
        sa.Column("respondida", app.db.UTCDateTime(timezone=True), nullable=True),
        sa.Column("experiencia", sa.String(length=10), nullable=True),
        sa.Column("vinos", sa.String(length=10), nullable=True),
        sa.Column("ambiente", sa.String(length=10), nullable=True),
        sa.Column("volveria", sa.String(length=10), nullable=True),
        sa.Column("lo_mejor", sa.String(length=300), nullable=True),
        sa.Column("mejorar", sa.Text(), nullable=True),
        sa.Column("llamado", app.db.UTCDateTime(timezone=True), nullable=True),
        sa.Column("llamado_por_id", sa.Integer(), nullable=True),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "ambiente IS NULL OR ambiente IN ('excelente', 'buena', 'regular', 'mala')",
            name=op.f("ck_encuestas_whatsapp_ambiente"),
        ),
        sa.CheckConstraint(
            "canal IS NULL OR canal IN ('manual', 'api')", name=op.f("ck_encuestas_whatsapp_canal")
        ),
        sa.CheckConstraint(
            "estado IN ('enviada', 'respondida', 'omitida')", name=op.f("ck_encuestas_whatsapp_estado")
        ),
        sa.CheckConstraint(
            "experiencia IS NULL OR experiencia IN ('excelente', 'buena', 'regular', 'mala')",
            name=op.f("ck_encuestas_whatsapp_experiencia"),
        ),
        sa.CheckConstraint(
            "vinos IS NULL OR vinos IN ('excelente', 'buena', 'regular', 'mala', 'no_tomo')",
            name=op.f("ck_encuestas_whatsapp_vinos"),
        ),
        sa.CheckConstraint(
            "volveria IS NULL OR volveria IN ('si', 'tal_vez', 'no')",
            name=op.f("ck_encuestas_whatsapp_volveria"),
        ),
        sa.ForeignKeyConstraint(
            ["enviada_por_id"],
            ["usuarios.id"],
            name=op.f("fk_encuestas_whatsapp_enviada_por_id_usuarios"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["llamado_por_id"],
            ["usuarios.id"],
            name=op.f("fk_encuestas_whatsapp_llamado_por_id_usuarios"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["visita_id"],
            ["visitas.id"],
            name=op.f("fk_encuestas_whatsapp_visita_id_visitas"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_encuestas_whatsapp")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_encuestas_whatsapp_token_hash")),
        sa.UniqueConstraint("visita_id", name=op.f("uq_encuestas_whatsapp_visita_id")),
    )
    with op.batch_alter_table("encuestas_whatsapp", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_encuestas_whatsapp_enviada_por_id"), ["enviada_por_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_encuestas_whatsapp_llamado_por_id"), ["llamado_por_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_encuestas_whatsapp_respondida"), ["respondida"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("encuestas_whatsapp", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_encuestas_whatsapp_respondida"))
        batch_op.drop_index(batch_op.f("ix_encuestas_whatsapp_llamado_por_id"))
        batch_op.drop_index(batch_op.f("ix_encuestas_whatsapp_enviada_por_id"))

    op.drop_table("encuestas_whatsapp")
