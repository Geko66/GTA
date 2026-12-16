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

## Decisiones pendientes del propietario

Bloquean tareas de abajo. Basta con responder en el chat.

| # | Decisión | Opciones | Bloquea |
|---|---|---|---|
| D1 | ¿Qué se apaga en la máquina para dejar sitio al servidor? | Túnel playit de Minecraft · escritorio gráfico (GNOME/xrdp) · panel Pterodactyl (panel, redis y db; Wings ya está parado) · nada | GTA-04 |
| D2 | ¿Quién puede entrar? | Whitelist por licencia aprobada en txAdmin · whitelist por rol de Discord · abierto a todos | GTA-06, GTA-10 |
| D3 | ¿Cuántas plazas? | Ahora hay 48 configuradas; con 4 GB para el servidor lo realista es 16-32 | GTA-09 |
| D4 | ¿Dónde se guardan las copias? | Solo en la misma máquina · además en otro equipo de la red · además en la nube | GTA-03 |
| D5 | Nombre, descripción, logo y enlace de Discord del servidor | Textos e imágenes tuyos | GTA-05 |

## Fase 1 — Verificar antes de abrir

| ID | Tarea | Quién | Depende | Tamaño | Hecho cuando |
|---|---|---|---|---|---|
| GTA-03 | Copias de seguridad automáticas: volcado diario de la base de datos y de `serverdata/`, guardando 7 días, y una **restauración de prueba** | C | D4 | M | Restauración probada en una copia aparte |
| GTA-04 | Liberar RAM según D1 y borrar el servidor de prueba antiguo (`FiveMBasicServerCFXDefault`) | C | D1 | S | RAM disponible medida antes y después |
| GTA-05 | Identidad del servidor: nombre, descripción, etiquetas, `locale es-ES`, logo 96×96 y banner | P+C | D5 | S | Se ve correctamente en la lista de servidores |

## Fase 2 — Apertura controlada

| ID | Tarea | Quién | Depende | Tamaño | Hecho cuando |
|---|---|---|---|---|---|
| GTA-06 | Activar la whitelist elegida en D2 en txAdmin | C | D2 | S | Una cuenta no aprobada es rechazada |
| GTA-07 | Redirigir en el router **solo el 30120 TCP y UDP** a la máquina. El 40120 (txAdmin) no se abre nunca | P | Fase 1 (incluida GTA-22) | S | Conexión desde fuera de casa (por ejemplo, con datos móviles) |
| GTA-08 | Dirección estable: enlace `cfx.re/join/…` de la lista de servidores (no hace falta dar la IP) o un DNS dinámico si la IP cambia | C | GTA-07 | S | Se entra con el enlace aunque cambie la IP |
| GTA-09 | Prueba con 2-3 amigos: medir RAM, CPU y tick (`resmon`, rendimiento de txAdmin) y ajustar las plazas según D3. Probar también `sv_protectServerEntities true` y `sv_enableNetworkedScriptEntityStates false` (garajes, llaves, concesionario, grúa) | P+C | GTA-07 | M | Sin tirones con los jugadores de la prueba; límite de plazas fijado con datos; las dos convars activadas o descartadas con motivo |

## Fase 3 — Comunidad y gestión

| ID | Tarea | Quién | Depende | Tamaño | Hecho cuando |
|---|---|---|---|---|---|
| GTA-10 | Bot de Discord de txAdmin: estado del servidor y whitelist por rol. El bot lo creas tú en el portal de Discord y su token lo pegas tú en txAdmin | P+C | D2 | S | El canal muestra el estado y el rol da acceso |
| GTA-11 | Normativa de roleplay y guía para nuevos jugadores | C (redacta), P (aprueba) | — | M | Publicada en Discord |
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
