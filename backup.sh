#!/usr/bin/env bash
# Backup cifrado de la base, con copia fuera del VPS.
#
#   ./backup.sh
#
# Programar en el VPS (crontab -e):
#   30 4 * * * cd /opt/crm_jamoneria && ./backup.sh >> backups/backup.log 2>&1
#
# Necesita: age (cifrado) y rclone (copia afuera), y en .env BACKUP_AGE_RECIPIENT y BACKUP_RCLONE_DEST.
# El dump se cifra antes de tocar el disco: en el VPS nunca queda una copia en claro.
set -euo pipefail
cd "$(dirname "$0")"
umask 077

valor() { grep -E "^$1=" .env 2>/dev/null | tail -n 1 | cut -d= -f2- || true; }
falla() { echo "ERROR: $*" >&2; exit 1; }

RECIPIENT=${BACKUP_AGE_RECIPIENT:-$(valor BACKUP_AGE_RECIPIENT)}
DESTINO=${BACKUP_RCLONE_DEST:-$(valor BACKUP_RCLONE_DEST)}
DIAS=${BACKUP_DIAS:-$(valor BACKUP_DIAS)}
DIAS=${DIAS:-30}
read -r -a COMPOSE <<< "${COMPOSE:-docker compose}"

command -v age >/dev/null || falla "falta age (apt install age)"
[ -n "$RECIPIENT" ] || falla "falta BACKUP_AGE_RECIPIENT en .env (clave pública age1...)"
case "$RECIPIENT" in age1*) ;; *) falla "BACKUP_AGE_RECIPIENT tiene que ser una clave pública age1..." ;; esac
[ -n "$DESTINO" ] || falla "falta BACKUP_RCLONE_DEST en .env: el backup tiene que salir del VPS"
command -v rclone >/dev/null || falla "falta rclone (https://rclone.org/install/)"

mkdir -p backups
ARCHIVO="backups/crm-$(date +%Y-%m-%d-%H%M).dump.age"

# formato custom de pg_dump: comprimido y restaurable con pg_restore
"${COMPOSE[@]}" exec -T db pg_dump -U crm -d crm --format=custom --no-owner | age -r "$RECIPIENT" > "$ARCHIVO.tmp"
[ -s "$ARCHIVO.tmp" ] || falla "el backup quedó vacío"
mv "$ARCHIVO.tmp" "$ARCHIVO"
echo "$(date '+%F %T') backup local: $ARCHIVO ($(wc -c < "$ARCHIVO") bytes)"

rclone copy "$ARCHIVO" "$DESTINO"
echo "$(date '+%F %T') copiado a $DESTINO"

# retención: local y remota
find backups -name 'crm-*.dump.age' -mtime +"$DIAS" -delete
rclone delete --min-age "${DIAS}d" --include 'crm-*.dump.age' "$DESTINO"
