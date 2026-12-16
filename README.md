# GTA — Servidor FiveM de roleplay (Qbox) en Docker

Servidor de roleplay para GTA V con **FiveM**, framework **Qbox** (compatible con recursos de QBCore),
base de datos **MariaDB** dedicada y traducción completa al **español**. Todo corre en Docker.

## Arquitectura

```
                    ┌─────────────── máquina Linux con Docker ───────────────┐
 jugadores ──30120──►  contenedor "fivem"                                     │
 (TCP+UDP)          │   FXServer (build 38435) + txAdmin ──── panel :40120 ◄──┼── administración
                    │   datos: ./serverdata  → /opt/cfx/txData               │
                    │          │ oxmysql (host "mariadb", red interna)        │
                    │          ▼                                              │
                    │  contenedor "fivem-db"  MariaDB 11                      │
                    │   datos: ./dbstore  → /var/lib/mysql (sin puerto)       │
                    └─────────────────────────────────────────────────────────┘
```

| Archivo | Para qué |
|---|---|
| `Dockerfile` | Imagen de FXServer (Linux) con txAdmin |
| `docker-compose.yml` | Servicios `fivem` y `mariadb`, volúmenes y puertos |
| `.env.example` | Plantilla de contraseñas de la base de datos (copiar a `.env`) |
| `i18n/apply_es.py` | Script que aplica toda la traducción al español |
| `i18n/locales/` | Archivos `es.json` para los recursos que no traen español |

## Requisitos

- Linux con Docker y Docker Compose (probado con Docker 29 en Ubuntu 24.04).
- Unos **8 GB de RAM** libres recomendados (FXServer con Qbox ~1-3 GB, MariaDB ~0,3 GB).
- Una **Server Registration Key** (antes "license key") de <https://portal.cfx.re/> (Keymaster).
- Python 3 en la máquina, solo para el script de traducción.

## Puesta en marcha

1. Clona el repositorio en la máquina y entra en la carpeta.
2. Crea el archivo de contraseñas y cambia los valores:
   ```bash
   cp .env.example .env
   # edita .env (por ejemplo, con claves generadas con: openssl rand -hex 18)
   ```
3. Construye y arranca:
   ```bash
   docker compose up -d --build
   docker logs fivem --tail 40     # aquí aparece el PIN de txAdmin
   ```
4. Abre `http://<IP-de-la-máquina>:40120`, regístrate con el PIN (o con tu cuenta de Cfx.re)
   y en el asistente elige **Popular Template → Qbox**.
5. En el paso *Input Parameters* pega tu Server Registration Key y pulsa
   **Show/Hide Database options (advanced)**. Introduce la base de datos:

   | Campo | Valor |
   |---|---|
   | Host | `mariadb` (no `localhost`) |
   | Puerto | `3306` |
   | Usuario | el `DB_USER` de tu `.env` (por defecto `qbcore`) |
   | Contraseña | el `DB_PASSWORD` de tu `.env` |
   | Base de datos | el `DB_NAME` de tu `.env` (por defecto `qbcore`) |

6. **Run Recipe** (descarga unos 120 elementos e importa el SQL; tarda unos minutos), guarda el `server.cfg` y arranca.
7. Conéctate desde FiveM: tecla `F8` → `connect <IP-de-la-máquina>`.

## Traducción al español

Qbox trae español en casi todos sus recursos, pero viene configurado en inglés y algunos recursos tienen
textos escritos directamente en el código. `i18n/apply_es.py` lo deja todo en español:

1. Pone el idioma: `ox:locale "es"`, `qb_locale "es"` e `illenium-appearance:locale "es-ES"`.
2. Añade `es.json` a `qbx_customs`, `qbx_spawn`, `npwd_qbx_garages` y `npwd_qbx_mail`.
3. Traduce los textos del código (98): carreras callejeras, marcador, caja fuerte, hackeo,
   ultra-voltlab, DNI, prismáticos, mensajes del chat, menú de clima y hora, y el idioma del teléfono NPWD.
4. Corrige y completa los `es.json` que trae Qbox (164 textos en 27 recursos): el del inventario no era
   JSON válido, el de la policía tenía un `%s` de más que daba error al encarcelar, varios tenían claves
   renombradas y a otros les faltaban textos que salían en inglés.
   Además traduce las interfaces web del HUD, carreras por vueltas, taxímetro, venta de vehículos,
   policía y pantalla de carga (los valores internos del HUD, como `Optimized`/`Synced`, no se tocan).
5. Corrige fallos de Qbox encontrados al probar (`FIXES`). Por ejemplo, el error de chat al entrar
   (`TypeError: Cannot read properties of undefined (reading 'replace')` en `chat.js`): el mensaje
   «X se ha unido» llegaba antes de que se cargara el tema del chat que define su plantilla.
6. Activa en `misc.cfg` los ajustes anti-trampas que ningún recurso necesita (`sv_filterRequestControl 2`,
   `sv_enableNetworkedSounds false`). `sv_stateBagStrictMode` **no** se activa: pma-voice y otros recursos
   escriben estados desde el cliente y dejarían de funcionar.

La carpeta del servidor la crea txAdmin dentro de `serverdata/` (por ejemplo `serverdata/Qbox_XXXX.base`):

```bash
# 1) Simulación: no cambia nada, solo informa
python3 i18n/apply_es.py serverdata/Qbox_XXXX.base --container fivem --dry-run
# 2) Aplicar
python3 i18n/apply_es.py serverdata/Qbox_XXXX.base --container fivem
# 3) Reiniciar el servidor desde txAdmin (botón Restart)
```

- Los archivos del servidor los crea el contenedor como `root`; con `--container fivem` el script escribe
  mediante `docker cp`, así que no necesita `sudo`.
- Es **idempotente**: lo ya traducido se deja igual, y puedes ejecutarlo tras cada actualización.
- Si una actualización cambió un recurso y falta alguna cadena, **ese archivo no se toca** y se avisa.
- Antes de modificar un archivo guarda el original en `<servidor>/i18n-backup/`.
- No traduce mensajes de consola ni los códigos internos que intercambian los recursos
  (por ejemplo, los resultados de ultra-voltlab que lee `qbx_jewelery`), para no romper nada.

### Pruebas sin entrar al juego

El cliente de FiveM necesita GTA V y una cuenta de Rockstar, así que no se puede automatizar una partida.
Lo demás se prueba con `i18n/check_es.py` (ejecútalo después de `apply_es.py` y tras cada actualización):

```bash
python3 i18n/check_es.py serverdata/Qbox_XXXX.base
```

| Prueba | Qué comprueba |
|---|---|
| A | Los archivos traducidos solo cambian texto, no código (comparando con `i18n-backup/`) |
| B | Cada `es.json` es JSON válido y tiene los mismos `%s` que su `en.json`; cuenta los textos que faltan (salen en inglés) |
| C | Ningún recurso con traducciones se queda sin español |
| D | Lista orientativa de interfaces web (HTML/JS) con textos en inglés |

La sintaxis Lua y JS se comprueba con `luac5.4 -p` y `node --check` dentro de un contenedor desechable:
los archivos con sintaxis propia de FiveM (no estándar) se validan con la prueba A.

## Operación

| Tarea | Cómo |
|---|---|
| Ver logs | `docker logs -f fivem` |
| Reiniciar solo el juego | txAdmin → **Restart** |
| Parar / arrancar todo | `docker compose stop` / `docker compose start` |
| Copia de seguridad | Automática con `ops/backup.sh` (ver abajo) |
| Cambiar de build de FXServer | Ver la cabecera del `Dockerfile` |

Los contenedores tienen `restart: unless-stopped`: vuelven solos si se reinicia la máquina.

### Copias de seguridad

`ops/backup.sh` guarda en `backups/<fecha_hora>/` el volcado de la base de datos (`db.sql.gz`, sin parar el
servidor) y la carpeta de txAdmin sin cachés (`serverdata.tar.gz`, unos 95 MB), con sumas SHA-256.
Conserva **2 días**; si el disco pasa del 85 % o las copias superan 5 GB, solo **1 día**. Las copias solo
las puede leer el usuario que las crea (contienen las cuentas de txAdmin).

```bash
# Programarla cada 6 horas (crontab -e del usuario que usa Docker):
15 */6 * * * /ruta/al/repo/ops/backup.sh >> /ruta/al/repo/backups/backup.log 2>&1
# Probar que la última copia se puede restaurar (no toca el servidor real):
ops/restore-test.sh
```

Restaurar de verdad (sustituye el estado actual; haz antes una copia):

```bash
docker compose stop fivem
zcat backups/<copia>/db.sql.gz | docker exec -i fivem-db sh -c 'mariadb -uroot -p"$MARIADB_ROOT_PASSWORD"'
docker run --rm -v "$PWD/serverdata:/t" -v "$PWD/backups/<copia>:/b:ro" debian:bookworm-slim \
  tar -xzf /b/serverdata.tar.gz -C /t
docker compose start fivem
```

Las copias están en la misma máquina: protegen de errores y fallos de software, no de que se rompa el disco.

> Si cambias `DB_PASSWORD` en `.env` cuando la base de datos ya existe, MariaDB **no** la cambia:
> la contraseña se fija al crear `dbstore/` la primera vez.

## Seguridad

- **Nunca subas `.env`** (está en `.gitignore`), ni la Server Registration Key, ni `serverdata/`
  (contiene la configuración del servidor y las cuentas de txAdmin).
- MariaDB no publica puertos: solo la ve el contenedor `fivem`.
- Para abrir el servidor a Internet, redirige en el router **solo el puerto 30120 (TCP y UDP)**.
  No expongas el **40120** (txAdmin): adminístralo desde la red local o por VPN.

## Problemas frecuentes

| Síntoma | Solución |
|---|---|
| txAdmin: *Database connection failed* | Abre *Database options (advanced)* y usa host `mariadb`, no `localhost` |
| Keymaster: *Something went wrong* al crear la clave | Pon nombre, tagline y descripción distintos entre sí; reintenta o usa incógnito |
| El `docker build` falla por permisos/ptrace | Revisa que el servicio tenga `seccomp:unconfined` y `SYS_PTRACE` |
| *Server list query returned an error* | Normal si el 30120 no está abierto a Internet |
| Algo sigue en inglés tras la traducción | Comprueba que reiniciaste el servidor; ejecuta el script con `--dry-run` y revisa los avisos |

## Estado

- [x] FXServer 38435 + txAdmin en Docker
- [x] Qbox desplegado con MariaDB dedicada
- [x] Traducción al español completa (idioma, 4 `es.json`, textos del código e interfaces, 164 textos de Qbox completados)
- [x] Ajustes anti-trampas seguros activados
- [x] Pruebas automáticas de la traducción (`i18n/check_es.py`), en verde

Lo siguiente (prueba en el juego, copias de seguridad, apertura a Internet, whitelist, Discord y contenido propio)
está ordenado por fases en la [hoja de ruta](ROADMAP.md).
