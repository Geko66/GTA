# Hoja de ruta

Del servidor actual (funcionando en red local) a un servidor de roleplay abierto, estable y con contenido propio.
Cada fase empieza cuando la anterior está cerrada; dentro de una fase, el orden de la tabla es el recomendado.

**Quién:** P = propietario · C = Claude (AI Company) · P+C = juntos.
**Tamaño:** S = menos de 1 hora · M = una sesión · L = varias sesiones.

## Hecho

| ID | Tarea |
|---|---|
| GTA-00a | FXServer 38435 + txAdmin en Docker, con datos en volumen y reinicio automático |
| GTA-00b | Qbox desplegado con MariaDB dedicada (sin puertos expuestos) |
| GTA-00c | Traducción al español: idioma, 4 `es.json` y 98 textos del código (`i18n/apply_es.py`) |
| GTA-00d | Repositorio con despliegue reproducible y sin secretos |
| GTA-00e | Pruebas sin entrar al juego (`i18n/check_es.py`, sintaxis Lua/JS, recursos arrancados, base de datos, interfaces en el navegador). Encontraron y se corrigieron: `es.json` del inventario roto, error de Lua de la policía al encarcelar, 40 textos con claves renombradas y el «5 of 48» del marcador |
| GTA-00f | Error del chat al entrar (`reading 'replace'` en `chat.js`), visto en la primera prueba física: reproducido con el chat real en el navegador y corregido en `qbx_chat_theme` |
| GTA-01 | Prueba en el juego: conexión por la red local, creación de personaje y chat sin errores tras la corrección; 0 errores de script en la consola |
| GTA-02 | Admin en el juego: la receta de txAdmin ya da `group.admin` a la cuenta del propietario (identificador `fivem:`), comprobado que coincide. En el juego: `/optin` para ponerse de servicio y `/admin` para el menú |
| GTA-21 | Segundo lote de traducción: 123 textos que faltaban en los `es.json` y ~120 de interfaces web (HUD, carreras, taxímetro, venta de vehículos, policía, pantalla de carga). `check_es.py`: 0 textos en inglés en B y D |
| GTA-22 | Anti-trampas: activados `sv_filterRequestControl 2` y `sv_enableNetworkedSounds false` (ningún recurso los necesita, comprobado en el código). Descartado `sv_stateBagStrictMode` (rompería pma-voice). Los dos sin documentar pasan a GTA-09 |
| GTA-03 | Copias de seguridad automáticas (`ops/backup.sh`, cron cada 6 h, retención 2 días o 1 si falta espacio). Probados: restauración en un MariaDB temporal (41/41 tablas) y de los archivos (`ops/restore-test.sh`), ejecución con el entorno del cron, retención normal y de poco espacio, dos copias en el mismo minuto |

## Decisiones del propietario

| # | Decisión | Respuesta (2026-12-16) | Afecta a |
|---|---|---|---|
| D1 | ¿Qué se apaga en la máquina? | Todo lo que no sea el servidor: túnel playit y arranque automático de Minecraft, Pterodactyl y escritorio gráfico | GTA-04 |
| D2 | ¿Quién puede entrar? | Whitelist con **examen mínimo de conocimientos**, gestionada en el mismo sitio que los **tickets** de soporte. Diseño en GTA-23 | GTA-06, GTA-10, GTA-23 |
| D3 | ¿Cuántas plazas? | Se quedan las 48; se vigila la RAM en GTA-09 | GTA-09 |
| D4 | ¿Dónde se guardan las copias? | De momento en la misma máquina; 2 días de copias (1 día si ocupan mucho). Copias fuera de la máquina más adelante | GTA-03 |
| D5 | Nombre, descripción, logo y Discord | Depende de D2 (si la comunidad vive en Discord) | GTA-05 |

## Fase 1 — Verificar antes de abrir

| ID | Tarea | Quién | Depende | Tamaño | Hecho cuando |
|---|---|---|---|---|---|
| GTA-04 | Liberar RAM según D1. Hecho: túnel playit parado, arranque automático de Minecraft desactivado en el cron (comentado, reversible), Pterodactyl parado. **Falta**: escritorio gráfico (necesita `sudo` del propietario) y, si se aprueba, borrar el servidor de prueba antiguo (`FiveMBasicServerCFXDefault`, 14 MB; está en las copias) | P+C | D1 | S | RAM disponible medida antes y después |
| GTA-24 | Copias fuera de la máquina (otro equipo de la red o nube gratuita) con más días de retención | P+C | GTA-03 | M | Una copia restaurada desde fuera de la máquina |
| GTA-05 | Identidad del servidor: nombre, descripción, etiquetas, `locale es-ES`, logo 96×96 y banner | P+C | D5 | S | Se ve correctamente en la lista de servidores |

## Fase 2a — Discord: whitelist con examen y tickets (D2)

Todo se gestiona desde un servidor de Discord nuevo, con **un bot propio** (tickets + examen + rol de whitelist)
y el bot de txAdmin, que solo deja entrar a quien tiene el rol `Whitelist`. Coste 0.

```
jugador ──► #whitelist: botón «Hacer el examen» ──► 10 preguntas al azar del banco (normativa)
               ├─ aprueba (≥ 8/10) ──► rol Whitelist ──► txAdmin le deja entrar al servidor
               └─ suspende ──► puede repetir a las 24 h            (todo queda en #registro-whitelist)
jugador ──► #soporte: botón «Abrir ticket» (soporte · reporte · apelación) ──► canal privado con el staff
               └─ «Cerrar» ──► transcripción en #registro-tickets
```

| ID | Tarea | Quién | Depende | Tamaño | Hecho cuando |
|---|---|---|---|---|---|
| GTA-23a | Crear el servidor de Discord (guiado). Canales y roles los crea el bot con `/setup`. **Hecho** 2026-12-16 (el ID se guarda en la configuración de la máquina, no en el repo) | P (+C guía) | — | S | Servidor creado y el propietario es administrador |
| GTA-23b | Crear dos aplicaciones de bot en el portal de desarrolladores de Discord: la de txAdmin y la propia. Los **tokens** los pega el propietario (txAdmin y archivo de entorno), nunca en el chat ni en el repo. **Hecho** 2026-12-16: aplicaciones privadas, permisos mínimos sin Administrador; tokens aún sin generar | P (+C guía) | GTA-23a | S | Los dos bots aparecen en el servidor |
| GTA-11 | Normativa de roleplay, guía para nuevos jugadores y **banco de 30+ preguntas** tipo test para el examen. **Borrador hecho** en `comunidad/` (normativa en 10 apartados, guía con teclas y comandos comprobados en el servidor, 39 preguntas que cubren todos los apartados, `examen/validar.py` en OK). **Falta** la aprobación del propietario | C (redacta), P (aprueba) | — | M | Normativa y banco aprobados |
| GTA-23c | Desarrollar el bot (Python, discord.py, Docker): tickets con categorías y transcripción, examen con preguntas al azar, nota mínima y espera de 24 h, rol `Whitelist`, comandos de staff (`/whitelist quitar`, `/examen reiniciar`), `/setup` de canales y roles, registro en SQLite. Pruebas automáticas | C | GTA-11 | L | Pruebas en verde y revisión de seguridad |
| GTA-23d | Desplegarlo en `docker-compose` y prueba completa en Discord con una cuenta de prueba: suspender, esperar, aprobar, abrir y cerrar ticket | P+C | GTA-23b, GTA-23c | M | Recorrido completo sin errores |
| GTA-10 | Bot de txAdmin: estado del servidor en un canal y **whitelist por rol de Discord** (`Whitelist`) | P+C | GTA-23b | S | El canal muestra el estado del servidor |
| GTA-06 | Activar la whitelist en txAdmin (modo *Discord Guild Role*). Los jugadores deben tener Discord abierto al iniciar FiveM | C | GTA-10, GTA-23d | S | Una cuenta sin el rol es rechazada y una con el rol entra |

## Fase 2 — Apertura controlada

| ID | Tarea | Quién | Depende | Tamaño | Hecho cuando |
|---|---|---|---|---|---|
| GTA-07 | Redirigir en el router **solo el 30120 TCP y UDP** a la máquina. El 40120 (txAdmin) no se abre nunca | P | Fase 1 y GTA-06 (whitelist activa) | S | Conexión desde fuera de casa (por ejemplo, con datos móviles) |
| GTA-08 | Dirección estable: enlace `cfx.re/join/…` de la lista de servidores (no hace falta dar la IP) o un DNS dinámico si la IP cambia | C | GTA-07 | S | Se entra con el enlace aunque cambie la IP |
| GTA-09 | Prueba con 2-3 amigos: medir RAM, CPU y tick (`resmon`, rendimiento de txAdmin) y ajustar las plazas según D3. Probar también `sv_protectServerEntities true` y `sv_enableNetworkedScriptEntityStates false` (garajes, llaves, concesionario, grúa) | P+C | GTA-07 | M | Sin tirones con los jugadores de la prueba; límite de plazas fijado con datos; las dos convars activadas o descartadas con motivo |

## Fase 3 — Comunidad y gestión

| ID | Tarea | Quién | Depende | Tamaño | Hecho cuando |
|---|---|---|---|---|---|
| GTA-12 | Equipo de staff: grupos `mod` y `support` en el juego y cuentas de txAdmin con permisos limitados | P+C | GTA-02 | S | Un moderador puede expulsar pero no tocar la configuración |
| GTA-13 | Reinicios programados (por ejemplo, a las 06:00, con aviso previo) y aviso en Discord si el servidor se cae | C | GTA-10 | S | Un reinicio programado avisa y vuelve solo |

## Fase 4 — Contenido propio

| ID | Tarea | Quién | Depende | Tamaño | Hecho cuando |
|---|---|---|---|---|---|
| GTA-14 | Economía: revisar sueldos, precios y dinero inicial de los trabajos incluidos | P+C | GTA-09 | M | Tabla de economía acordada y aplicada |
| GTA-15 | Elegir 1-2 trabajos o sistemas propios y desarrollarlos (diseño original) | P+C | GTA-14 | L | Funcionan y pasan las pruebas en el juego |
| GTA-16 | Vehículos, ropa e interiores añadidos: solo contenido con licencia que permita usarlo en servidores, vigilando el tamaño de la descarga | P+C | GTA-09 | M | Cada recurso tiene su licencia anotada |
| GTA-17 | Extender `i18n/apply_es.py` a cada recurso nuevo que no venga en español | C | GTA-15/16 | S | `--dry-run` sin avisos |

## Mantenimiento (continuo)

| ID | Tarea | Cuándo | Cómo |
|---|---|---|---|
| GTA-18 | Actualizar FXServer | Cuando salga un build *recommended* nuevo | Copia de seguridad → cambiar `FX_URL` en el `Dockerfile` → `docker compose up -d --build` → probar |
| GTA-19 | Actualizar recursos de Qbox | Cada 1-2 meses o por seguridad | Copia de seguridad → actualizar → `apply_es.py --dry-run` → aplicar → `check_es.py` → probar en el juego |
| GTA-20 | Revisar copias y espacio en disco | Mensual | Comprobar que la última copia restaura |

## Fuera de alcance por ahora

- **Ingresos (tienda, VIP, donaciones):** solo se podría hacer dentro de las normas de Cfx.re (su plataforma de pagos oficial). Es decisión del propietario y no está planificado.
- **Mover el servidor a un VPS:** solo si la conexión de casa o la máquina se quedan cortas tras GTA-09.
