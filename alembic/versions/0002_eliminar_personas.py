"""Eliminar personas del equipo conservando su nombre en el historial.

Agrega usuarios.eliminado y cambia la unicidad del nombre para que valga solo entre
las personas no eliminadas (así un nombre se puede volver a usar).

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("usuarios", schema=None) as batch_op:
        batch_op.add_column(sa.Column("eliminado", app.db.UTCDateTime(timezone=True), nullable=True))
        batch_op.drop_constraint("uq_usuarios_nombre", type_="unique")
        batch_op.create_index(
            "uq_usuarios_nombre_vigente",
            ["nombre"],
            unique=True,
            postgresql_where=sa.text("eliminado IS NULL"),
            sqlite_where=sa.text("eliminado IS NULL"),
        )


def downgrade() -> None:
    with op.batch_alter_table("usuarios", schema=None) as batch_op:
        batch_op.drop_index("uq_usuarios_nombre_vigente")
        batch_op.create_unique_constraint("uq_usuarios_nombre", ["nombre"])
        batch_op.drop_column("eliminado")
