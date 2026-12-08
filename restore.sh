#!/usr/bin/env bash
# Restaura un backup cifrado sobre la base del docker compose.
#
#   ./restore.sh backups/crm-2026-12-07-0430.dump.age /ruta/a/crm-backup.key
#
# Si el backup está solo en el destino remoto, bajalo primero:
#   rclone copy drive:backups/crm/crm-2026-12-07-0430.dump.age backups/
#
# BORRA los datos actuales y los reemplaza por los del backup. Pide confirmación
# (o pasá CONFIRMAR=si para hacerlo sin preguntar). La app se detiene mientras tanto.
set -euo pipefail
cd "$(dirname "$0")"

falla() { echo "ERROR: $*" >&2; exit 1; }
[ $# -eq 2 ] || falla "uso: ./restore.sh ARCHIVO.dump.age CLAVE_PRIVADA_AGE"
ARCHIVO=$1
CLAVE=$2
read -r -a COMPOSE <<< "${COMPOSE:-docker compose}"

command -v age >/dev/null || falla "falta age (apt install age)"
[ -s "$ARCHIVO" ] || falla "no existe o está vacío: $ARCHIVO"
[ -r "$CLAVE" ] || falla "no se puede leer la clave privada: $CLAVE"

# probar que la clave descifra antes de tocar nada
cabecera=$(age -d -i "$CLAVE" "$ARCHIVO" 2>/dev/null | head -c 5 || true)
[ "$cabecera" = "PGDMP" ] || falla "la clave no descifra este backup o el archivo no es un dump"

if [ "${CONFIRMAR:-}" != "si" ]; then
  printf 'Esto BORRA los datos actuales y restaura %s. Escribí RESTAURAR para seguir: ' "$ARCHIVO"
  read -r respuesta
  [ "$respuesta" = "RESTAURAR" ] || falla "cancelado"
fi

"${COMPOSE[@]}" stop app
trap '"${COMPOSE[@]}" start app' EXIT
age -d -i "$CLAVE" "$ARCHIVO" |
  "${COMPOSE[@]}" exec -T db pg_restore -U crm -d crm --clean --if-exists --no-owner --single-transaction --exit-on-error
echo "Restauración completa. Arrancando la app (aplica migraciones pendientes si las hay)."
