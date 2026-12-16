#!/usr/bin/env python3
"""Aplica la traducción al español a un servidor Qbox desplegado con txAdmin.

Hace cuatro cosas:
  1. Pone el idioma en español en ox.cfg y server.cfg (ox:locale, qb_locale,
     illenium-appearance:locale).
  2. Copia los es.json de i18n/locales/ a los recursos que no traen español.
  3. Traduce los textos que algunos recursos tienen escritos en el código
     (carreras, marcador, minijuegos, menú de clima, teléfono NPWD...).
  4. Corrige los es.json que trae Qbox: JSON roto, claves renombradas y
     marcadores %s que no coinciden con el inglés.
  5. Corrige fallos de Qbox encontrados al probar (FIXES), como el error del
     chat al entrar al servidor.
  6. Activa los ajustes anti-trampas que ningún recurso necesita (CFG_FIXES).

Es idempotente: lo ya traducido se deja como está. Si un recurso se actualizó y
alguna cadena ya no existe, ese archivo NO se modifica y se avisa (nada a medias).
Antes de modificar un archivo guarda el original en <servidor>/i18n-backup/.

Uso, desde la raíz del repositorio en la máquina con Docker:
  # Probar sin cambiar nada:
  python3 i18n/apply_es.py serverdata/Qbox_XXXX.base --container fivem --dry-run
  # Aplicar (los archivos los crea el contenedor como root, por eso se escribe con docker cp):
  python3 i18n/apply_es.py serverdata/Qbox_XXXX.base --container fivem
  # Sin Docker (si tienes permiso de escritura sobre los archivos):
  python3 i18n/apply_es.py /ruta/al/servidor
Después, reinicia el servidor desde txAdmin.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCALES_DIR = HERE / "locales"

Q, RAW = "q", "r"  # q = cadena exacta entre comillas (' o "), r = fragmento literal

CONVARS = [
    ("ox.cfg", r'^(\s*setr\s+ox:locale\s+)"[^"]*"', "es"),
    ("server.cfg", r'^(\s*setr\s+qb_locale\s+)"[^"]*"', "es"),
    ("server.cfg", r'^(\s*setr\s+illenium-appearance:locale\s+)"[^"]*"', "es-ES"),
]

# Rutas relativas a resources/. Solo textos que ve el jugador o el admin;
# los mensajes de consola y los códigos internos (p. ej. los de ultra-voltlab) no se tocan.
CODE = {
    "[qbx]/qbx_streetraces/server/main.lua": [
        (Q, "You Have Not Started A Race!", "¡No has iniciado ninguna carrera!"),
        (Q, "The Race Has Already Started", "La carrera ya ha empezado"),
        (Q, "Race Has Stopped, You Got Back $%s", "La carrera se ha detenido, recuperas $%s"),
        (Q, "Race Stopped!", "¡Carrera detenida!"),
        (Q, "You joined the race for $%s", "Te has unido a la carrera por $%s"),
        (Q, "You won the race and received $%s", "Has ganado la carrera y recibes $%s"),
        (Q, "You do not have enough cash", "No tienes suficiente efectivo"),
        (RAW, " joined the race", " se ha unido a la carrera"),
        (Q, "Start A Street Race", "Iniciar una carrera callejera"),
        (Q, "The Stake Amount For The Race.", "La cantidad apostada en la carrera."),
        (Q, "You Are Already In A Race", "Ya estás en una carrera"),
        (Q, "Stop The Race You Created", "Detener la carrera que has creado"),
        (Q, "Get Out Of A Race. (You Will NOT Get Your Money Back!)", "Salir de una carrera. (¡NO recuperarás tu dinero!)"),
        (Q, "You Are Not In A Race", "No estás en ninguna carrera"),
        (RAW, "/stoprace To Stop The Race", "/stoprace para detener la carrera"),
        (Q, "You Have Stepped Out Of The Race! And You Lost Your Money", "¡Has abandonado la carrera y has perdido tu dinero!"),
        (Q, "Start The Race", "Empezar la carrera"),
        (Q, "You Have Not Started A Race", "No has iniciado ninguna carrera"),
    ],
    "[qbx]/qbx_streetraces/client/main.lua": [
        (RAW, "[~g~H~w~] To Join The Race (~g~$", "[~g~H~w~] Para unirte a la carrera (~g~$"),
        (Q, "Race Will Start Soon", "La carrera empezará pronto"),
        (RAW, "Race start in ~g~", "La carrera empieza en ~g~"),
        (RAW, "Race Is Over! The Winner Is ", "¡Carrera terminada! Gana "),
        (RAW, "Race Made For $", "Carrera creada por $"),
        (Q, "End Position Is Too Close", "La meta está demasiado cerca"),
        (Q, "You Need To Drop A Marker", "Tienes que marcar un punto en el mapa"),
    ],
    "[qbx]/qbx_scoreboard/config/server.lua": [
        (Q, "Store Robbery", "Atraco a tienda"),
        (Q, "Bank Robbery", "Atraco a banco"),
        (Q, "Jewelry", "Joyería"),
        (Q, "Pacific Bank", "Banco Pacific"),
        (Q, "Paleto Bay Bank", "Banco de Paleto Bay"),
    ],
    "[qbx]/qbx_scoreboard/client/main.lua": [
        (Q, "Open Scoreboard", "Abrir marcador"),
    ],
    "[qbx]/qbx_scoreboard/html/ui.html": [
        (RAW, "<p>SERVER INFO</p>", "<p>INFO DEL SERVIDOR</p>"),
    ],
    "[qbx]/qbx_scoreboard/html/app.js": [
        (RAW, "<p>Total Players</p>", "<p>Jugadores totales</p>"),
        (RAW, '" of "', '" de "'),  # contador "5 of 48"
    ],
    "[standalone]/safecracker/client.lua": [
        (Q, "Safe opened..", "Caja fuerte abierta."),
        (Q, "Safe opening failed..", "No has conseguido abrir la caja fuerte."),
    ],
    "[standalone]/mhacking/mhacking.lua": [
        (Q, "Navigate with ~y~W,A,S,D~s~ and confirm with ~y~SPACE~s~ for the left code block.",
            "Muévete con ~y~W,A,S,D~s~ y confirma con ~y~ESPACIO~s~ en el bloque de código izquierdo."),
        (Q, "Use the ~y~Arrow Keys~s~ and ~y~ENTER~s~ for the right code block",
            "Usa las ~y~flechas~s~ y ~y~INTRO~s~ en el bloque de código derecho"),
    ],
    # hack.html no declara charset: tildes como entidad HTML o escape \u de JavaScript.
    "[standalone]/mhacking/hack.html": [
        (RAW, '<span class="flash">Starting Hack...</span><br /><span class="small">Find the constant code blocks</span>',
              '<span class="flash">Iniciando hackeo...</span><br /><span class="small">Encuentra los bloques de c&oacute;digo constantes</span>'),
        (RAW, "text('Success')", "text('\\u00c9xito')"),
        (RAW, "setBigMsg('Success')", "setBigMsg('\\u00c9xito')"),
        (RAW, "text('Failure')", "text('Fallo')"),
        (RAW, "setBigMsg('Failure')", "setBigMsg('Fallo')"),
    ],
    "[qbx]/qbx_idcard/main/server.lua": [
        (Q, "You showed your idcard", "Has mostrado tu documento de identidad"),
        (Q, "You are showing your ID Card to the closest player", "Estás mostrando tu documento de identidad al jugador más cercano"),
    ],
    "[qbx]/qbx_binoculars/client/main.lua": [
        (Q, "Close Binoculars", "Cerrar prismáticos"),
    ],
    "[qbx]/qbx_chat_theme/server/join-messages.lua": [
        (Q, "^2%s joined the server", "^2%s se ha unido al servidor"),
        (Q, "^1%s left the server (%s)", "^1%s ha salido del servidor (%s)"),
    ],
    "[standalone]/ultra-voltlab/client.lua": [
        (Q, "Abort Hack", "Abortar hackeo"),
        (Q, "Confirm selection (Irrevertible)", "Confirmar selección (irreversible)"),
    ],
    "[standalone]/Renewed-Weathersync/client/admin.lua": [
        (RAW, "label = 'Blizzard'", "label = 'Ventisca'"),
        (RAW, "label = 'Clear'", "label = 'Despejado'"),
        (RAW, "label = 'Clearing'", "label = 'Despejando'"),
        (RAW, "label = 'Clouds'", "label = 'Nublado'"),
        (RAW, "label = 'Extra Sunny'", "label = 'Muy soleado'"),
        (RAW, "label = 'Foggy'", "label = 'Niebla'"),
        (RAW, "label = 'Neutral'", "label = 'Neutro'"),
        (RAW, "label = 'Overcast'", "label = 'Cubierto'"),
        (RAW, "label = 'Rain'", "label = 'Lluvia'"),
        (RAW, "label = 'Smog'", "label = 'Contaminación'"),
        (RAW, "label = 'Snow'", "label = 'Nieve'"),
        (RAW, "label = 'Snowlight'", "label = 'Nieve ligera'"),
        (RAW, "label = 'Thunder'", "label = 'Tormenta'"),
        (RAW, "label = 'Xmas'", "label = 'Navidad'"),
        (Q, "Weather %s", "Clima: %s"),
        (Q, "Lasting for %s minutes", "Dura %s minutos"),
        (Q, "%s Minutes Remaining", "Quedan %s minutos"),
        (Q, "Change Weather Type", "Cambiar tipo de clima"),
        (Q, "Change Weather", "Cambiar clima"),
        (Q, "Select Weather", "Seleccionar clima"),
        (Q, "Change Duration", "Cambiar duración"),
        (Q, "Duration in minutes", "Duración en minutos"),
        (Q, "Remove Weather Event", "Eliminar evento de clima"),
        (Q, "Starting in %s minutes", "Empieza en %s minutos"),
        (Q, "Upcomming Weather: %s", "Próximo clima: %s"),
        (Q, "Current Weather: %s", "Clima actual: %s"),
        (Q, "Weather Management", "Gestión del clima"),
    ],
    "[standalone]/Renewed-Weathersync/server/time.lua": [
        (Q, "Set the current time", "Establecer la hora actual"),
        (Q, "set the Hour", "establecer la hora"),
        (Q, "set the Minute", "establecer el minuto"),
        (Q, "Set the current time to noon (12:00)", "Poner la hora a mediodía (12:00)"),
        (Q, "Set the current time to morning (9:00)", "Poner la hora por la mañana (9:00)"),
        (Q, "Set the current time to evening (18:00)", "Poner la hora por la tarde (18:00)"),
        (Q, "Set the current time to night (23:00)", "Poner la hora por la noche (23:00)"),
        (Q, "Set milliseconds per game second (default %s)", "Milisegundos por segundo de juego (por defecto %s)"),
        (Q, "Milliseconds per game second", "Milisegundos por segundo de juego"),
        (Q, "Freeze / unfreeze time", "Congelar / descongelar la hora"),
        (Q, "Freeze time? (1 = yes, 0 = no)", "¿Congelar la hora? (1 = sí, 0 = no)"),
    ],
    "[standalone]/Renewed-Weathersync/server/weather.lua": [
        (Q, "View and set the current weather forecast", "Ver y cambiar la previsión del clima"),
        (Q, "Enable or disable the power blackout", "Activar o desactivar el apagón"),
    ],
    "[npwd]/npwd/config.json": [
        (RAW, '"defaultLanguage": "en"', '"defaultLanguage": "es"'),
    ],
    # ---- Segundo lote (GTA-21): interfaces web ----
    # index.html del HUD no declara charset: tildes como entidades HTML.
    # Los valores Optimized/Synced/circle/square se guardan y comparan en el código: no se tocan.
    "[qbx]/qbx_hud/html/index.html": [
        (RAW, "Reset Hud <img", "Reiniciar HUD <img"),
        (RAW, 'style="width: 150px"> Reset Settings', 'style="width: 150px"> Restablecer ajustes'),
        (RAW, 'style="width: 150px"> Reset Hud', 'style="width: 150px"> Reiniciar HUD'),
        (RAW, "> Resetting... <", "> Reiniciando... <"),
        (RAW, "If you want to reset your settings back to default; click this shiny button! <br> "
              "(you will have to relog for your menu to reset changes successfully)",
              "Si quieres volver a los ajustes por defecto, pulsa este bot&oacute;n. <br> "
              "(tendr&aacute;s que volver a entrar al servidor para que se apliquen)"),
        (RAW, "If your hud is acting up, give it a good ol' reset! Or you can do /resethud",
              "Si el HUD da problemas, rein&iacute;cialo aqu&iacute; o con /resethud"),
        (RAW, 'q-mb-md">Options</div>', 'q-mb-md">Opciones</div>'),
        (RAW, 'q-mb-md">Notifications</div>', 'q-mb-md">Notificaciones</div>'),
        (RAW, 'q-mb-md">Status</div>', 'q-mb-md">Estado</div>'),
        (RAW, 'q-mb-md">Vehicle</div>', 'q-mb-md">Veh&iacute;culo</div>'),
        (RAW, 'q-mb-md">Compass</div>', 'q-mb-md">Br&uacute;jula</div>'),
        (RAW, 'q-mb-md">Cinematic Mode</div>', 'q-mb-md">Modo cinem&aacute;tico</div>'),
        (RAW, "<q-item-label>Show Minimap Only in Vehicle</q-item-label>",
              "<q-item-label>Minimapa solo en veh&iacute;culo</q-item-label>"),
        (RAW, "caption>Disabling this will always keep your minimap on your screen<",
              "caption>Si lo desactivas, el minimapa se ver&aacute; siempre<"),
        (RAW, "<q-item-label>Show Compass Only in Vehicle</q-item-label>",
              "<q-item-label>Br&uacute;jula solo en veh&iacute;culo</q-item-label>"),
        (RAW, "caption>Disabling this will always keep your compass on your screen<",
              "caption>Si lo desactivas, la br&uacute;jula se ver&aacute; siempre<"),
        (RAW, "<q-item-label>Show Compass Follow Cam</q-item-label>",
              "<q-item-label>La br&uacute;jula sigue a la c&aacute;mara</q-item-label>"),
        (RAW, "caption>Disabling this will make it so you can no longer use your mouse to rotate the compass around<",
              "caption>Si lo desactivas, no podr&aacute;s girar la br&uacute;jula con el rat&oacute;n<"),
        (RAW, "label='Map Notifications Enabled'", "label='Notificaciones del mapa'"),
        (RAW, "label='Low Fuel Alert Enabled'", "label='Aviso de poco combustible'"),
        (RAW, "label='Cinematic Mode Notifications Enabled'", "label='Notificaciones del modo cinem&aacute;tico'"),
        (RAW, "label='Show Health always'", "label='Mostrar siempre la salud'"),
        (RAW, "label='Show Armor always'", "label='Mostrar siempre el blindaje'"),
        (RAW, "label='Show Hunger always'", "label='Mostrar siempre el hambre'"),
        (RAW, "label='Show Thirst always'", "label='Mostrar siempre la sed'"),
        (RAW, "label='Show Stress always'", "label='Mostrar siempre el estr&eacute;s'"),
        (RAW, "label='Show Oxygen always'", "label='Mostrar siempre el ox&iacute;geno'"),
        (RAW, "label='Show Engine always'", "label='Mostrar siempre el motor'"),
        (RAW, "label='Show Nitro always'", "label='Mostrar siempre el nitro'"),
        (RAW, "label='Minimap Enabled'", "label='Minimapa activado'"),
        (RAW, "label='Minimap Borders Enabled'", "label='Bordes del minimapa'"),
        (RAW, "label='Enabled' v-model=\"isCineamticModeChecked\"", "label='Activado' v-model=\"isCineamticModeChecked\""),
        (RAW, ":label=\"`Speedometer FPS ${", ":label=\"`FPS del veloc&iacute;metro ${"),
        (RAW, ":label=\"`Minimap ${", ":label=\"`Minimapa ${"),
        (RAW, ":label=\"`Compass FPS ${", ":label=\"`FPS de la br&uacute;jula ${"),
        (RAW, "Synced FPS option will result in less optimization, but keep your speedometer in real time, "
              "however, it will also be more demanding on your machine.",
              "Con Synced el veloc&iacute;metro va en tiempo real, pero exige m&aacute;s a tu equipo; "
              "Optimized consume menos."),
        (RAW, "Synced FPS option will result in less optimization, but keep your compass in real time, "
              "however, it will also be more demanding on your machine.",
              "Con Synced la br&uacute;jula va en tiempo real, pero exige m&aacute;s a tu equipo; "
              "Optimized consume menos."),
        (RAW, "Whether it's square or circle you desire, you have the ability to choose!",
              "Elige el minimapa cuadrado (square) o redondo (circle)."),
        (RAW, "<q-item-label>Compass Enabled</q-item-label>", "<q-item-label>Br&uacute;jula activada</q-item-label>"),
        (RAW, "caption>Disabling this will make it so you can't see the compass navigation<",
              "caption>Si lo desactivas, no ver&aacute;s la br&uacute;jula<"),
        (RAW, "<q-item-label>Show Street Names Enabled</q-item-label>",
              "<q-item-label>Mostrar nombres de calles</q-item-label>"),
        (RAW, "caption>Disabling this will make it so you can't see street names / locations<",
              "caption>Si lo desactivas, no ver&aacute;s los nombres de calles ni zonas<"),
        (RAW, "<q-item-label>Show Compass Pointer Enabled</q-item-label>",
              "<q-item-label>Mostrar el indicador de la br&uacute;jula</q-item-label>"),
        (RAW, "caption>Disabling this will make it so you can't see your pointer index to pinpoint your exact cardinal directions<",
              "caption>Si lo desactivas, no ver&aacute;s el indicador de los puntos cardinales<"),
        (RAW, "<q-item-label>Show Compass Degrees Enabled</q-item-label>",
              "<q-item-label>Mostrar los grados de la br&uacute;jula</q-item-label>"),
        (RAW, "caption>Disabling this will make it so you can't see your exact degrees<",
              "caption>Si lo desactivas, no ver&aacute;s los grados exactos<"),
    ],
    "[qbx]/qbx_lapraces/html/index.html": [
        (RAW, "Race: Test Race", "Carrera: Carrera de prueba"),
        (RAW, "Checkpoints: 1 / ?", "Puntos de control: 1 / ?"),
        (RAW, "Checkpoints: 1 / 1", "Puntos de control: 1 / 1"),
        (RAW, "- Add Checkpoint</span>", "- Añadir punto de control</span>"),
        (RAW, "- Cancel Editor</span>", "- Cancelar editor</span>"),
        (RAW, "- Save Race</span>", "- Guardar carrera</span>"),
        (RAW, "Lap: 1 / 1", "Vuelta: 1 / 1"),
        (RAW, "Current Lap: <", "Vuelta actual: <"),
        (RAW, "Best Lap: <", "Mejor vuelta: <"),
        (RAW, "Total Time: <", "Tiempo total: <"),
    ],
    "[qbx]/qbx_lapraces/html/script.js": [
        (RAW, "'Race: '", "'Carrera: '"),
        (RAW, "'Checkpoints: '", "'Puntos de control: '"),
        (RAW, "- Tire Distance [", "- Distancia de ruedas ["),
        (RAW, "- Delete Checkpoint [", "- Borrar punto de control ["),
        (RAW, "'Checkpoint: '", "'Punto de control: '"),
        (RAW, "'Round Time: '", "'Tiempo de vuelta: '"),
        (RAW, "'Best Round: ", "'Mejor vuelta: "),
        (RAW, "'Round: ", "'Vuelta: "),
        (RAW, "'Total Time: '", "'Tiempo total: '"),
    ],
    "[qbx]/qbx_taxijob/html/meter.html": [
        (RAW, "<p>Stopped</p>", "<p>Parado</p>"),
        (RAW, ">Total Price $<", ">Precio total $<"),
        (RAW, ">Price p/ mile<", ">Precio por milla<"),
        (RAW, ">Total Distance<", ">Distancia total<"),
    ],
    "[qbx]/qbx_taxijob/html/meter.js": [
        (RAW, '"<p>Started</p>"', '"<p>En marcha</p>"'),
        (RAW, '"<p>Stopped</p>"', '"<p>Parado</p>"'),
    ],
    "[qbx]/qbx_vehiclesales/html/ui.html": [
        (RAW, "(Name of Seller)", "(Nombre del vendedor)"),
        (RAW, "(Bank Account Number)", "(Número de cuenta bancaria)"),
        (RAW, "(Telephone Number)", "(Número de teléfono)"),
        (RAW, "(Vehicle License Plate)", "(Matrícula del vehículo)"),
        (RAW, '"Enter Your Vehicle Description Here, Maximum 500 Characters"',
              '"Escribe aquí la descripción del vehículo, máximo 500 caracteres"'),
        (RAW, "(Vehicle Description. max 500)", "(Descripción del vehículo, máx. 500)"),
        (RAW, ">Selling Price:<", ">Precio de venta:<"),
        (RAW, '"Enter Vehicle Price Here"', '"Escribe aquí el precio"'),
        (RAW, ">Tax:<", ">Impuestos:<"),
        (RAW, ">Mosely's Cut:<", ">Comisión de Mosley:<"),
        (RAW, ">Total Yield:<", ">Total a recibir:<"),
        (RAW, ">Vehicle Price:<", ">Precio del vehículo:<"),
        (RAW, "<p>Sell</p>", "<p>Vender</p>"),
        (RAW, "<p>Buy</p>", "<p>Comprar</p>"),
        (RAW, "<p>Take Back</p>", "<p>Retirar</p>"),
    ],
    "[qbx]/qbx_vehiclesales/html/ui.js": [
        (Q, "Price must be a numeric value only", "El precio solo puede ser un número"),
        (Q, "Sale price required", "Indica un precio de venta"),
    ],
    # script.js de la policía: escapes \u de JavaScript para no depender del charset.
    "[qbx]/qbx_police/html/script.js": [
        (Q, "ERROR #400: BAD REQUEST", "ERROR #400: SOLICITUD INCORRECTA"),
        (Q, "CONNECTION FAILED", "CONEXI\\u00d3N FALLIDA"),
        (Q, "MODEL: ", "MODELO: "),
        (Q, "PLATE: ", "MATR\\u00cdCULA: "),
        (Q, " KM/U", " KM/H"),
        (Q, "Fingerprint ID<p>No result</p>", "ID de huella<p>Sin resultados</p>"),
        (Q, "Fingerprint ID<p>", "ID de huella<p>"),
    ],
    "[qbx]/qbx_police/html/index.html": [
        (RAW, "<p>No result</p>", "<p>Sin resultados</p>"),
        (RAW, "Fingerprint ID\n", "ID de huella\n"),
    ],
    # Pantalla de carga: textos por defecto (se pueden cambiar con las convars loadscreen:*).
    "[standalone]/loadscreen/server/handover.js": [
        (RAW, "welcome to ${serverName}!", "te damos la bienvenida a ${serverName}"),
        (Q, "Finishing up...", "Terminando..."),
        (Q, "Done!", "Listo"),
        (Q, "You will be loaded in any moment now...", "Entrando en el juego en unos instantes..."),
    ],
    "[standalone]/loadscreen/html/js/util/handover.js": [
        (RAW, "welcome to ${serverName}!", "te damos la bienvenida a ${serverName}"),
        (Q, "Finishing up...", "Terminando..."),
        (Q, "Done!", "Listo"),
        (Q, "You will be loaded in any moment now...", "Entrando en el juego en unos instantes..."),
    ],
}


# Correcciones a los es.json que trae Qbox (detectadas con i18n/check_es.py):
# claves renombradas en el código que el es.json no tenía, y textos que rompían el formato.
# Un {} vacío solo repara el JSON (comas sobrantes).
LOCALE_KEYS: dict[str, dict[str, str]] = {
    "[ox]/ox_inventory": {"component_slot_occupied": "La ranura de %s de esta arma ya está ocupada"},
    # ---- Segundo lote (GTA-21): claves que el es.json de Qbox no tenía y salían en inglés ----
    "[ox]/ox_doorlock": {
        "add_door_textui": "**Crear puerta nueva**  \nInteractuar con [clic izquierdo]  \nCancelar con [clic derecho]",
        "command_closest": "Abrir la interfaz de la cerradura más cercana",
    },
    "[ox]/ox_fuel": {
        "petrolcan_not_enough_fuel": "Tu bidón no tiene suficiente combustible",
        "petrolcan_not_equipped": "Tienes que equiparte el bidón",
    },
    "[ox]/ox_lib": {
        "session.verification_failed": "No se ha podido verificar tu cuenta. Inténtalo de nuevo.",
        "session.verification_error": "No se ha podido comprobar la conexión de %s [%d].",
        "ban.notice": "Has sido baneado.",
        "ban.issued_on": "Baneo emitido el %s UTC.",
        "ban.issued": "${ban.notice}\n${ban.issued_on}",
        "ban.multiple": "Tienes %d baneos activos.\n${ban.issued_on}",
        "ban.permanent": "Tu baneo es permanente.",
        "ban.expires": "Tu baneo termina el %s UTC.",
        "security.unsafe_convars": "Se han encontrado %d convars con valores inseguros.^0\n%s\n^0Consulta "
                                   "^4https://docs.fivem.net/docs/server-manual/server-commands/^0 para más detalles.",
        "security.recommended_value": "^3• %s %s ^2(recomendado %s)",
        "security.recommended_minimum": "^3• %s %s ^2(mínimo recomendado %s)",
        "security.invalid_state": "Se ha intentado establecer un estado no válido.",
        "security.invalid_state_log": "Expulsando a %d del servidor - ${security.invalid_state}\n  - %s.%s = %s",
        "dependencies.invalid_range": "El recurso '%s' depende de una sintaxis semver no válida (recibido %s).",
        "dependencies.invalid_version": "La versión del recurso '%s' no tiene una sintaxis semver válida (recibido %s).",
        "dependencies.incompatible_version": "El recurso '%s' v%s no cumple la versión requerida por '%s' (espera %s).",
    },
    "[ox]/ox_target": {"debug_global": "(Depuración) Global", "go_back": "Volver"},
    "[qbx]/qbx_adminmenu": {
        "title.reports_menu": "Reportes",
        "main_options.label6": "Reportes pendientes",
        "main_options.desc6": "Gestionar los reportes pendientes",
        "report_options.label1": "Reporte: %s | Enviado por: %s",
        "report_options.desc1": "Haz clic para ver las opciones del reporte",
        "success.report_sent": "Reporte enviado",
        "success.new_report": "Has recibido un reporte nuevo",
        "success.sent_report_reply": "Tu respuesta se ha enviado",
        "success.report_load": "%s reporte(s) cargado(s)",
        "success.report_claimed_by": "El reporte #%s lo ha reclamado %s",
        "error.no_report_reply": "No se ha enviado la respuesta porque está vacía",
        "error.no_reports": "No hay reportes pendientes",
        "error.not_optin": "No estás de servicio como administrador. (/optin para activarlo)",
    },
    "[qbx]/qbx_ambulancejob": {"info.dr_alert": "Ya se ha avisado a un médico"},
    "[qbx]/qbx_cityhall": {"error.invalid_job": "Ese trabajo no es válido..."},
    "[qbx]/qbx_core": {
        "error.character_delete_failed": "No se ha podido borrar el personaje. Inténtalo de nuevo.",
        "error.not_optin": "No estás de servicio como administrador. (/optin para activarlo)",
        "success.optin_set": "Servicio de administrador: %s",
        "info.fetching_user": "Buscando usuario...",
        "info.creating_user": "Creando usuario...",
        # nombres de parámetros de comandos: el código los busca con locale(), van sin tildes
        "command.car.params.keepCurrentVehicle.name": "keepCurrentVehicle",
        "command.car.params.keepCurrentVehicle.help": "Conservar el vehículo en el que estás (déjalo vacío para borrarlo)",
        "command.dv.params.radius.name": "radio",
        "command.dv.params.radius.help": "Radio en el que borrar vehículos (metros)",
        "command.optin.help": "Activar o desactivar el servicio de administrador (solo admins)",
    },
    "[qbx]/qbx_diving": {
        "logs.tried_sell": "El jugador intentó vender coral pero no tenía",
        "logs.sell_coral": "El jugador vendió coral por %s en efectivo",
        "logs.collect_coral": "El jugador cogió coral en el punto %s",
        "logs.new_location": "Nueva ubicación de coral: punto %s",
    },
    "[qbx]/qbx_garages": {
        "error.no_space": "Otro vehículo ocupa el sitio.",
        "error.spawn_failed": "Algo ha fallado al sacar el vehículo",
        "error.spawn_in_progress": "Espera a que te entreguen el vehículo...",
        "info.car_radial": "Garaje",
        "info.park_radial": "Aparcar",
        "info.impound_radial": "Depósito",
    },
    "[qbx]/qbx_management": {
        "menu.manage_job_grades": "Gestionar puestos",
        "menu.manage_gang_grades": "Gestionar rangos de la banda",
        "menu.manage_job_grades_desc": "Ajustar puestos y sueldos",
        "menu.manage_gang_grades_desc": "Ajustar rangos de la banda",
        "menu.manage_job_grade": "Modificar puesto",
        "menu.manage_gang_grade": "Modificar rango",
        "menu.confirm_hire_header": "Confirmar contratación",
        "menu.confirm_hire_content": "%s quiere que te unas a %s",
        "grade.label": "Título",
        "grade.pay": "Sueldo",
        "grade.boss": "Jefe",
        "grade.bank": "Acceso a la cuenta",
        "grade.success": "Actualizado correctamente",
        "error.too_far": "Esta persona está demasiado lejos...",
        "error.hire_declined": "La persona ha rechazado tu oferta.",
        "logs.retrieved_employees": "Empleados obtenidos del grupo %s de tipo %s",
        "logs.updated_grade": "Rango actualizado para el citizenId %s de %d a %d en el grupo %s de tipo %s",
        "logs.hired_employee": "%s | %s ha contratado a %s en %s con el rango %s",
        "logs.retrieved_players": "Lista de jugadores obtenida para posibles contrataciones",
        "logs.fired_employee": "Empleado %s despedido del grupo %s de tipo %s",
        "logs.fired_employee_success": "%s | %s ha despedido a %s de %s",
        "logs.retrieved_boss_menus": "Menús de jefe obtenidos",
        "logs.registered_boss_menu": "Menú de jefe registrado para el grupo %s",
        "logs.player_checkin": "El jugador %s ha fichado en el trabajo %s",
        "logs.player_unload": "Jugador %d descargado",
    },
    "[qbx]/qbx_newsjob": {"info.blip_name": "Weazel News"},
    "[qbx]/qbx_pawnshop": {
        "error.not_ready": "Tus objetos aún no se han terminado de fundir",
        "error.no_space": "Ahora mismo no puedes llevar los objetos fundidos",
        "error.pickup_failed": "No se han podido entregar tus objetos fundidos, contacta con el staff",
    },
    "[qbx]/qbx_properties": {
        "alert.add_garage": "Añadir garaje",
        "keyMappings.gizmo_translation": "Cambiar a modo mover",
        "keyMappings.gizmo_rotation": "Cambiar a modo rotar",
        "keyMappings.gizmo_select": "Seleccionar lo resaltado",
        "keyMappings.gizmo_local": "Usar los ejes locales de la entidad",
        "logs.create_property": "Intentando crear una propiedad.",
        "logs.property_created": "Propiedad %s creada correctamente.",
        "logs.enter_property": "El jugador %s ha entrado en la propiedad %s.",
        "logs.exit_property": "El jugador %s ha salido de la propiedad %s.",
        "logs.apartment_selected": "El jugador %s ha elegido el apartamento %s %s.",
        "logs.added_keyholder": "%s añadido como titular de llaves de la propiedad %s.",
        "logs.removed_keyholder": "%s quitado como titular de llaves de la propiedad %s.",
        "logs.rent_property": "El jugador %s ha alquilado la propiedad %s.",
        "logs.buy_property": "El jugador %s ha comprado la propiedad %s.",
        "logs.stop_renting": "El jugador %s ha dejado de alquilar la propiedad %s.",
        "logs.add_decoration": "El jugador %s ha añadido la decoración %s a la propiedad %s.",
        "logs.remove_decoration": "El jugador %s ha quitado la decoración %s de la propiedad %s.",
    },
    "[qbx]/qbx_radialmenu": {
        "error.no_vehicle_nearby": "No hay ningún vehículo cerca que voltear.",
        "error.cancel_task": "Cancelado",
        "success.flipped_car": "¡Vehículo volteado!",
        "general.gang_radial": "Banda",
        "general.job_radial": "Trabajo",
        "options.flip": "Voltear el vehículo",
        "options.vehicle": "Vehículo",
    },
    "[qbx]/qbx_vehiclesales": {
        "error.not_in_veh": "¡No estás en un vehículo!",
        "error.not_for_sale": "¡Este vehículo NO está a la venta!",
        "menu.view_contract": "Ver contrato",
        "menu.view_contract_int": "[E] Ver contrato",
        "menu.sell_vehicle": "Vender vehículo",
        "menu.sell_vehicle_help": "¡Vende tu vehículo a otros ciudadanos!",
        "menu.sell_back": "¡Vender el coche al concesionario!",
        "menu.sell_back_help": "¡Vende tu coche directamente por un precio reducido!",
        "menu.interaction": "[E] Vender vehículo",
    },
    "[standalone]/xt-prison": {"notify.wait_before_check": "¡Tienes que esperar antes de volver a consultar tu condena!"},
    "[voice]/mm_radio": {"failed_mute": "No se ha podido silenciar al jugador", "ui.enableClicks": "Sonido de la radio"},
    "[qbx]/qbx_bankrobbery": {"general.break_safe_open_option_target": "Forzar la caja fuerte"},
    "[qbx]/qbx_garbagejob": {"error.cancel": "Cancelado"},
    "[qbx]/qbx_police": {
        # el original en español tenía tres %s y el código pasa uno: error de Lua al encarcelar
        "info.sent_jail_for": "Has enviado a la persona a prisión durante %s meses",
        "commands.fine": "Multar a un jugador cercano (solo policía)",
        "error.fine_payment_failed": "El pago de la multa ha fallado; se ha devuelto el dinero al ciudadano",
        "error.in_vehicle": "No puedes hacerlo dentro de un vehículo",
        "error.insufficient_funds": "El jugador no tiene fondos suficientes",
        "error.invalid_fine": "Los datos de la multa no son válidos",
        "error.no_rob": "Esta persona no está esposada, muerta ni con las manos en alto",
        "error.player_not_found": "Jugador no encontrado",
        "error.target_too_far": "El objetivo está demasiado lejos",
        "error.vehicle_flag": "El vehículo ya está marcado",
        "info.evidence": "[E] - Pruebas",
        "info.fine_amount": "Importe de la multa ($)",
        "info.fine_title": "Poner multa",
        "info.grab_veh": "[E] - Garaje de vehículos",
        "info.law_placeholder": "p. ej., exceso de velocidad, saltarse un semáforo en rojo",
        "info.law_violated": "Ley o infracción cometida",
        "info.notes_placeholder": "Detalles adicionales de la infracción...",
        "info.officer_notes": "Notas del agente (opcional)",
        "info.plate_triggered": "Un vehículo con matrícula %s ha sido detectado en %s por el radar n.º %s",
        "info.plate_triggered_blip": "Vehículo detectado por el radar n.º %s",
        "info.searched_success": "Has terminado de registrar a esta persona",
        "info.select_citizen": "Seleccionar ciudadano",
        "success.escapedcuff": "¡Te has soltado de las esposas!",
        "success.fine_issued": "Te han multado con $%d por: %s, agente %s (%s)",
        "success.fine_sent": "Has multado a %s con $%d",
    },
    "[qbx]/qbx_scrapyard": {
        "error.scrap_owned": "No puedes desguazar vehículos que pertenecen a jugadores.",
        "error.scrap_vehicle": "Ahora mismo no puedes desguazar vehículos",
        "text.scrap_vehicle": "Desguazando vehículo",
    },
    "[qbx]/qbx_taxijob": {"info.request_taxi_target": "Pedir un taxi"},
    "[qbx]/qbx_vehiclekeys": {
        "addcom.removekeys_id": "id",
        "addcom.removekeys_id_help": "ID del jugador",
        "addcom.removekeys_plate": "matricula",  # nombre de parámetro: sin tildes
        "addcom.removekeys_plate_help": "Matrícula",
        "info.search_keys": "Buscar las llaves del vehículo",
        "notify.keys_removed": "¡Has perdido las llaves del vehículo!",
        "notify.not_optin": "No estás de servicio como administrador. (/optin para activarlo)",
        "notify.require_on_duty": "Este vehículo es solo para personal de servicio.",
    },
    "[standalone]/scully_emotemenu": {"hold_to_group_emote": " - Mantén G y selecciona para un emote en grupo"},
    "[standalone]/Renewed-Banking": {"existing_account": "${renewed_banking} La cuenta %s ya existe"},
}


# Fallos de los recursos de Qbox que no son de idioma, con el mismo formato que CODE.
# check_es.py los aplica también al original antes de comparar (prueba A).
JOIN_TPL = '<p class="message-wrapper"><span class="join"><span>{0}</span></span></p>'
QUIT_TPL = '<p class="message-wrapper"><span class="quit"><span>{0}</span></span></p>'
FIXES = {
    # El mensaje de entrada se envía también al jugador que entra, a veces antes de que su chat
    # cargue el tema que define las plantillas "join"/"quit": chat.js falla con
    # "TypeError: Cannot read properties of undefined (reading 'replace')".
    # Enviando la plantilla en sí (template) en vez de su nombre (templateId) no depende del tema.
    "[qbx]/qbx_chat_theme/server/join-messages.lua": [
        (RAW, "templateId = 'join',", f"template = '{JOIN_TPL}',"),
        (RAW, "templateId = 'quit',", f"template = '{QUIT_TPL}',"),
    ],
}


# Endurecimiento anti-trampas (GTA-22), sobre los .cfg de la carpeta del servidor.
# Solo los ajustes que ningún recurso necesita (comprobado buscando en resources/):
#  - sv_filterRequestControl 2: ningún recurso pide control de entidades (NetworkRequestControlOf*).
#  - sv_enableNetworkedSounds false: todos los PlaySoundFrom* usan isNetwork = false.
# No se tocan: sv_stateBagStrictMode (pma-voice y otros escriben state bags desde el cliente),
# sv_protectServerEntities y sv_enableNetworkedScriptEntityStates (sin documentar; probar con jugadores).
CFG_FIXES = {
    "misc.cfg": [
        (RAW, "# set sv_filterRequestControl 0", "set sv_filterRequestControl 2"),
        (RAW, "# set sv_enableNetworkedSounds true", "set sv_enableNetworkedSounds false"),
    ],
}


def set_key(d: dict, flat_key: str, value: str) -> bool:
    """Pone una clave con puntos (a.b.c) en el JSON anidado. Devuelve True si cambia algo."""
    if flat_key in d and not isinstance(d[flat_key], dict):
        node, last = d, flat_key
    else:
        *path, last = flat_key.split(".")
        node = d
        for p in path:
            node = node.setdefault(p, {})
    if node.get(last) == value:
        return False
    node[last] = value
    return True


def count(text: str, mode: str, s: str) -> int:
    if mode == Q:
        return text.count("'" + s + "'") + text.count('"' + s + '"')
    return text.count(s)


def replace(text: str, mode: str, en: str, es: str) -> str:
    if mode == Q:
        return text.replace("'" + en + "'", "'" + es + "'").replace('"' + en + '"', '"' + es + '"')
    return text.replace(en, es)


class Writer:
    def __init__(self, server: Path, container: str | None, cdir: str | None, dry: bool):
        self.server, self.container, self.cdir, self.dry = server, container, cdir, dry

    def _backup(self, rel: str) -> None:
        if self.container:
            sh = 'b="$1"; s="$2"; [ -e "$s" ] || exit 0; [ -e "$b" ] || { mkdir -p "$(dirname "$b")" && cp "$s" "$b"; }'
            subprocess.run(["docker", "exec", self.container, "sh", "-c", sh, "sh",
                            f"{self.cdir}/i18n-backup/{rel}", f"{self.cdir}/{rel}"], check=True)
        else:
            src, dst = self.server / rel, self.server / "i18n-backup" / rel
            if src.exists() and not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

    def write(self, rel: str, content: str) -> None:
        if self.dry:
            return
        self._backup(rel)
        data = content.encode("utf-8")
        if self.container:
            fd, tmp = tempfile.mkstemp()
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                os.chmod(tmp, 0o644)
                subprocess.run(["docker", "cp", tmp, f"{self.container}:{self.cdir}/{rel}"], check=True)
            finally:
                os.unlink(tmp)
        else:
            (self.server / rel).write_bytes(data)


def main() -> int:
    ap = argparse.ArgumentParser(description="Traduce al español un servidor Qbox (txAdmin).")
    ap.add_argument("server", type=Path, help="carpeta del servidor de txAdmin (la que contiene server.cfg y resources/)")
    ap.add_argument("--container", help="nombre del contenedor Docker (escribe con docker cp)")
    ap.add_argument("--container-dir", help="ruta de esa carpeta dentro del contenedor (por defecto /opt/cfx/txData/<nombre>)")
    ap.add_argument("--dry-run", action="store_true", help="solo informa, no cambia nada")
    ap.add_argument("--force-locales", action="store_true", help="sobrescribe es.json existentes que sean distintos")
    a = ap.parse_args()

    server = a.server.resolve()
    if not (server / "server.cfg").exists() or not (server / "resources").is_dir():
        print(f"ERROR: {server} no parece una carpeta de servidor (falta server.cfg o resources/)")
        return 2
    cdir = a.container_dir or (f"/opt/cfx/txData/{server.name}" if a.container else None)
    w = Writer(server, a.container, cdir, a.dry_run)
    problems = 0
    print(("SIMULACIÓN (--dry-run): no se cambia nada\n" if a.dry_run else ""))

    print("== 1. Idioma (convars) ==")
    by_file: dict[str, list[tuple[str, str]]] = {}
    for f, pat, val in CONVARS:
        by_file.setdefault(f, []).append((pat, val))
    for f, rules in by_file.items():
        p = server / f
        if not p.exists():
            print(f"  AVISO  {f} no existe"); problems += 1; continue
        text = orig = p.read_text(encoding="utf-8")
        for pat, val in rules:
            rx = re.compile(pat, re.M)
            if not rx.search(text):
                print(f"  AVISO  {f}: no encuentro la línea {pat}"); problems += 1; continue
            text = rx.sub(lambda m: f'{m.group(1)}"{val}"', text)
        if text != orig:
            w.write(f, text); print(f"  cambiado     {f}")
        else:
            print(f"  ya estaba    {f}")

    print("\n== 2. Archivos es.json ==")
    for src in sorted(LOCALES_DIR.rglob("es.json")):
        rel_res = src.relative_to(LOCALES_DIR).as_posix()
        rel = f"resources/{rel_res}"
        content = src.read_text(encoding="utf-8")
        json.loads(content)
        target = server / rel
        if not target.parent.is_dir():
            print(f"  no instalado {rel_res}"); continue
        if target.exists():
            if target.read_text(encoding="utf-8") == content:
                print(f"  ya está      {rel_res}"); continue
            if not a.force_locales:
                print(f"  AVISO  {rel_res}: ya existe un es.json distinto (usa --force-locales para sobrescribirlo)")
                continue
        w.write(rel, content); print(f"  copiado      {rel_res}")

    def apply_table(table: dict, done: str, already: str, prefix: str = "resources/") -> int:
        """Aplica una tabla de sustituciones (CODE, FIXES o CFG_FIXES). Devuelve cuántas hizo."""
        nonlocal problems
        applied = 0
        for rel_res, pairs in table.items():
            rel = f"{prefix}{rel_res}"
            p = server / rel
            if not p.exists():
                print(f"  no instalado {rel_res}"); continue
            text = p.read_text(encoding="utf-8")
            pending, missing = [], []
            for mode, en, es in pairs:
                if count(text, mode, en):
                    pending.append((mode, en, es))
                elif not count(text, mode, es):
                    missing.append(en)
            if missing:
                print(f"  NO APLICADO  {rel_res}: no encuentro {missing} (¿recurso actualizado?)"); problems += 1; continue
            if not pending:
                print(f"  {already:<12} {rel_res}"); continue
            n = 0
            for mode, en, es in pending:
                n += count(text, mode, en)
                text = replace(text, mode, en, es)
            if rel.endswith(".json"):
                json.loads(text)
            w.write(rel, text); applied += n
            print(f"  {done:<12} {rel_res} ({n})")
        return applied

    print("\n== 3. Textos en el código ==")
    total = apply_table(CODE, "traducido", "ya traducido")

    print("\n== 4. Correcciones en los es.json de Qbox ==")
    for rel_res, keys in LOCALE_KEYS.items():
        rel = f"resources/{rel_res}/locales/es.json"
        p = server / rel
        if not p.exists():
            print(f"  no instalado {rel_res}"); continue
        orig = p.read_text(encoding="utf-8")
        text, repaired = orig, False
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            text = re.sub(r",(\s*[}\]])", r"\1", text)  # comas sobrantes antes de } o ]
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                print(f"  AVISO  {rel_res}: es.json no válido y no se puede reparar ({exc})"); problems += 1; continue
            repaired = True
        changed = sum(set_key(data, k, v) for k, v in keys.items())
        if changed:
            indent = 4 if re.search(r'^ {4}"', orig, re.M) else 2
            text = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"
        if not changed and not repaired:
            print(f"  ya corregido {rel_res}"); continue
        w.write(rel, text); total += changed
        print(f"  corregido    {rel_res} ({'JSON reparado, ' if repaired else ''}{changed} textos)")

    print("\n== 5. Fallos de Qbox corregidos ==")
    total += apply_table(FIXES, "corregido", "ya corregido")

    print("\n== 6. Ajustes anti-trampas (convars) ==")
    total += apply_table(CFG_FIXES, "ajustado", "ya ajustado", prefix="")

    print(f"\nHecho. Cambios hechos ahora: {total}. Avisos: {problems}.")
    if not a.dry_run:
        print("Reinicia el servidor desde txAdmin para que se apliquen los cambios.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
