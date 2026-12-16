# Bot de gestión de DefinitiveRP (examen de whitelist + tickets).
# Se construye desde la raíz del repo (necesita comunidad/):  docker compose --profile bot build discord-bot
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN useradd --create-home --uid 10001 bot && mkdir /data && chown bot:bot /data
WORKDIR /app
COPY discord-bot/requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY discord-bot/bot ./bot
COPY comunidad/NORMATIVA.md comunidad/GUIA_NUEVOS.md /comunidad/
COPY comunidad/examen/preguntas.json /comunidad/examen/
ENV BOT_COMMUNITY_DIR=/comunidad BOT_DATA_DIR=/data
USER bot
# Falla el build si la normativa o el banco de preguntas no son válidos
RUN python -m bot --check
VOLUME ["/data"]
CMD ["python", "-m", "bot"]
