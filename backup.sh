#!/bin/sh
# Backup diario de la base. Programar en el VPS con: crontab -e
#   30 4 * * * cd /opt/crm_jamoneria && ./backup.sh
set -e
mkdir -p backups
docker compose exec -T db pg_dump -U crm crm | gzip > "backups/crm-$(date +%F).sql.gz"
find backups -name 'crm-*.sql.gz' -mtime +30 -delete
