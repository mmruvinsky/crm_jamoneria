"""Encuesta de los 3 minutos.

Una encuesta por mesa, en la visita (mesa con ficha) o en la reserva (llegó sin ficha).

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "encuestas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("visita_id", sa.Integer(), nullable=True),
        sa.Column("reserva_id", sa.Integer(), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("temperatura", sa.String(length=10), nullable=False),
        sa.Column("punto_carne", sa.String(length=10), nullable=False),
        sa.Column("sabor", sa.String(length=10), nullable=False),
        sa.Column("presentacion", sa.String(length=10), nullable=False),
        sa.Column("plato", sa.String(length=120), nullable=True),
        sa.Column("solucion", sa.String(length=20), nullable=True),
        sa.Column("invitado", sa.String(length=200), nullable=True),
        sa.Column("costo_invitado", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("comentario", sa.Text(), nullable=True),
        sa.Column("autor_id", sa.Integer(), nullable=True),
        sa.Column("creado", app.db.UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint("presentacion IN ('bien', 'mal')", name=op.f("ck_encuestas_presentacion")),
        sa.CheckConstraint(
            "punto_carne IN ('bien', 'mal', 'no_aplica')", name=op.f("ck_encuestas_punto_carne")
        ),
        sa.CheckConstraint("sabor IN ('bien', 'mal')", name=op.f("ck_encuestas_sabor")),
        sa.CheckConstraint(
            "solucion IS NULL OR solucion IN ('se_corrigio', 'se_cambio', 'se_invito', 'no_quiso_cambio')",
            name=op.f("ck_encuestas_solucion"),
        ),
        sa.CheckConstraint("temperatura IN ('bien', 'mal')", name=op.f("ck_encuestas_temperatura")),
        sa.CheckConstraint("(visita_id IS NULL) <> (reserva_id IS NULL)", name=op.f("ck_encuestas_mesa")),
        sa.CheckConstraint(
            "costo_invitado IS NULL OR costo_invitado >= 0", name=op.f("ck_encuestas_costo_invitado")
        ),
        sa.ForeignKeyConstraint(
            ["autor_id"], ["usuarios.id"], name=op.f("fk_encuestas_autor_id_usuarios"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["reserva_id"], ["reservas.id"], name=op.f("fk_encuestas_reserva_id_reservas"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["visita_id"], ["visitas.id"], name=op.f("fk_encuestas_visita_id_visitas"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_encuestas")),
        sa.UniqueConstraint("reserva_id", name=op.f("uq_encuestas_reserva_id")),
        sa.UniqueConstraint("visita_id", name=op.f("uq_encuestas_visita_id")),
    )
    with op.batch_alter_table("encuestas", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_encuestas_autor_id"), ["autor_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_encuestas_fecha"), ["fecha"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("encuestas", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_encuestas_fecha"))
        batch_op.drop_index(batch_op.f("ix_encuestas_autor_id"))

    op.drop_table("encuestas")
