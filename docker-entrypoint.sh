#!/bin/sh
# Aplica las migraciones de Alembic antes de arrancar. Si fallan, el contenedor no arranca.
set -eu
alembic upgrade head
exec "$@"
