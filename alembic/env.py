from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401  registra las tablas en Base.metadata
from app.db import Base, engine

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_online() -> None:
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=connection.dialect.name == "sqlite",  # SQLite no soporta ALTER completo
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Las migraciones se aplican conectadas a la base: alembic upgrade head")
run_migrations_online()
