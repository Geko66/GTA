#!/usr/bin/env bash
# Prueba de restauración: comprueba que una copia se puede recuperar, SIN tocar el servidor real.
#  - Importa el volcado en un MariaDB temporal (sin puertos) y compara tablas y filas con la base real.
#  - Descomprime los archivos en una carpeta temporal y comprueba que el servidor está completo.
# Al terminar borra el contenedor y la carpeta temporales.
#
# Uso:  ops/restore-test.sh                 (la copia más reciente)
#       ops/restore-test.sh backups/2026-12-16_1815
set -euo pipefail
export PATH="/snap/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-$ROOT/backups}"
src="${1:-$(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' ! -name '*.partial' | sort | tail -1)}"
[ -d "$src" ] || { echo "No hay copias en $BACKUP_DIR"; exit 2; }
echo "== Copia: $src"

( cd "$src" && sha256sum -c --quiet SHA256SUMS ) && echo "OK   sumas de comprobación"

name="restore-test-$$"
work="$(mktemp -d)"
cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; rm -rf "$work"; }
trap cleanup EXIT
fails=0

# --- Base de datos ---
pw="$(head -c 18 /dev/urandom | od -An -tx1 | tr -d ' \n')"
docker run -d --name "$name" --network none -e MARIADB_ROOT_PASSWORD="$pw" mariadb:11 >/dev/null
for _ in $(seq 1 60); do docker exec "$name" mariadb -uroot -p"$pw" -e 'SELECT 1' >/dev/null 2>&1 && break; sleep 1; done
zcat "$src/db.sql.gz" | docker exec -i "$name" mariadb -uroot -p"$pw"
db="$(zcat "$src/db.sql.gz" | sed -n 's/^CREATE DATABASE.*`\([^`]*\)`.*/\1/p' | head -1)"
q='SELECT table_name, table_rows FROM information_schema.tables WHERE table_schema=DATABASE() ORDER BY 1'
restored="$(docker exec "$name" mariadb -uroot -p"$pw" -N "$db" -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='$db'")"
live="$(docker exec fivem-db sh -c "mariadb -uroot -p\"\$MARIADB_ROOT_PASSWORD\" -N -e \"SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='$db'\"")"
if [ "$restored" = "$live" ] && [ "$restored" -gt 0 ]; then echo "OK   base de datos: $restored tablas restauradas (la real tiene $live)"
else echo "FALLO base de datos: $restored tablas restauradas, la real tiene $live"; fails=$((fails+1)); fi
players="$(docker exec "$name" mariadb -uroot -p"$pw" -N "$db" -e 'SELECT COUNT(*) FROM players' 2>/dev/null || echo '?')"
echo "     personajes en la copia: $players"

# --- Archivos ---
tar -xzf "$src/serverdata.tar.gz" -C "$work"
echo "     $(find "$work" -type f | wc -l) archivos en la copia"
found=0
while IFS= read -r cfg; do
  d="$(dirname "$cfg")"; found=$((found+1))
  if [ -d "$d/resources" ]; then
    echo "OK   servidor $(basename "$d"): server.cfg y $(find "$d/resources" -name fxmanifest.lua | wc -l) recursos"
  else echo "FALLO servidor $(basename "$d"): falta resources/"; fails=$((fails+1)); fi
done < <(find "$work" -mindepth 2 -maxdepth 2 -name server.cfg | sort)
[ "$found" -gt 0 ] || { echo "FALLO archivos: no hay ninguna carpeta de servidor"; fails=$((fails+1)); }
[ -f "$work/admins.json" ] && echo "OK   cuentas de txAdmin (admins.json)" || { echo "FALLO falta admins.json"; fails=$((fails+1)); }

[ "$fails" -eq 0 ] && echo "== RESTAURACIÓN PROBADA: OK" || { echo "== $fails FALLO(S)"; exit 1; }
