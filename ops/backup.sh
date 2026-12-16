#!/usr/bin/env bash
# Copia de seguridad del servidor: base de datos + carpeta de txAdmin (sin cachés).
#
# Uso:   ops/backup.sh            (desde la carpeta del repo en la máquina con Docker)
# Cron:  15 */6 * * * /ruta/al/repo/ops/backup.sh >> /ruta/al/repo/backups/backup.log 2>&1
#
# Retención: 2 días. Si el disco pasa del 85 % o las copias superan 5 GB, solo 1 día.
# Variables opcionales: BACKUP_DIR, KEEP_HOURS, KEEP_HOURS_LOW, MAX_DISK_PCT, MAX_BACKUP_GB.
set -euo pipefail
umask 077                      # las copias tienen cuentas de txAdmin y la base de datos: solo el dueño
export PATH="/snap/bin:/usr/local/bin:/usr/bin:/bin:$PATH"   # cron trae un PATH mínimo

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/backups}"
KEEP_HOURS="${KEEP_HOURS:-48}"
KEEP_HOURS_LOW="${KEEP_HOURS_LOW:-24}"
MAX_DISK_PCT="${MAX_DISK_PCT:-85}"
MAX_BACKUP_GB="${MAX_BACKUP_GB:-5}"
DB_CONTAINER="${DB_CONTAINER:-fivem-db}"
FX_CONTAINER="${FX_CONTAINER:-fivem}"

ts="$(date +%Y-%m-%d_%H%M%S)"
dest="$BACKUP_DIR/$ts"
n=1; while [ -e "$dest" ] || [ -e "$dest.partial" ]; do dest="$BACKUP_DIR/${ts}_$n"; n=$((n+1)); done
tmp="$dest.partial"
log() { echo "[$(date '+%F %T')] $*"; }
trap 'rc=$?; if [ $rc -ne 0 ] && [ -d "$tmp" ]; then rm -rf "$tmp"; log "ERROR: copia fallida (código $rc), se descarta"; fi' EXIT

mkdir -p "$tmp"
log "Inicio de copia $ts"

# 1) Base de datos: volcado coherente sin parar el servidor (--single-transaction).
#    Las credenciales se leen dentro del contenedor; nunca pasan por aquí.
docker exec "$DB_CONTAINER" sh -c \
  'exec mariadb-dump -uroot -p"$MARIADB_ROOT_PASSWORD" --single-transaction --routines --triggers --databases "$MARIADB_DATABASE"' \
  | gzip -9 > "$tmp/db.sql.gz"
gzip -t "$tmp/db.sql.gz"
[ "$(zcat "$tmp/db.sql.gz" | grep -c '^CREATE TABLE')" -gt 0 ] || { log "ERROR: el volcado no tiene tablas"; exit 1; }

# 2) Archivos del servidor (txData) leídos como root dentro del contenedor, sin cachés.
#    tar devuelve 1 si un archivo cambia mientras se lee (servidor en marcha): se acepta como aviso.
set +e
docker exec "$FX_CONTAINER" tar -czf - -C /opt/cfx/txData --exclude='./*/cache' --warning=no-file-changed . \
  > "$tmp/serverdata.tar.gz"
rc=$?
set -e
if [ "$rc" -gt 1 ]; then log "ERROR: tar terminó con código $rc"; exit 1; fi
gzip -t "$tmp/serverdata.tar.gz"
files="db.sql.gz serverdata.tar.gz"

# 2b) Registro del bot de Discord (intentos de examen, tickets), si el bot está en marcha.
#     Copia coherente con la API de copias de SQLite, sin parar el bot.
BOT_CONTAINER="${BOT_CONTAINER:-discord-bot}"
if [ "$(docker inspect -f '{{.State.Running}}' "$BOT_CONTAINER" 2>/dev/null)" = "true" ]; then
  docker exec "$BOT_CONTAINER" python -c 'import sqlite3; d = sqlite3.connect("/tmp/bot-backup.sqlite3"); sqlite3.connect("/data/bot.sqlite3").backup(d); d.close()'
  docker exec "$BOT_CONTAINER" cat /tmp/bot-backup.sqlite3 | gzip -9 > "$tmp/bot.sqlite3.gz"
  docker exec "$BOT_CONTAINER" rm -f /tmp/bot-backup.sqlite3
  gzip -t "$tmp/bot.sqlite3.gz"
  files="$files bot.sqlite3.gz"
fi

# 3) Manifiesto con tamaños y sumas de comprobación.
( cd "$tmp" && sha256sum $files > SHA256SUMS && du -h $files > SIZES )
mv "$tmp" "$dest"
log "Copia lista: $dest ($(du -sh "$dest" | cut -f1))"

# 4) Retención. Solo se borran carpetas con el formato de fecha de este script.
disk_pct="$(df --output=pcent "$BACKUP_DIR" | tail -1 | tr -dc '0-9')"
total_kb="$(du -sk "$BACKUP_DIR" | cut -f1)"
keep="$KEEP_HOURS"
if [ "$disk_pct" -ge "$MAX_DISK_PCT" ] || [ "$total_kb" -ge $((MAX_BACKUP_GB * 1024 * 1024)) ]; then
  keep="$KEEP_HOURS_LOW"
  log "Aviso: disco al ${disk_pct}% y copias $((total_kb / 1024)) MB: se conservan solo ${keep} h"
fi
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]_[0-9][0-9][0-9][0-9]*' \
  -mmin +$((keep * 60)) -print -exec rm -rf {} + | sed 's/^/  borrada por antigüedad: /'
log "Fin. Copias guardadas: $(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' ! -name '*.partial' | wc -l)"
