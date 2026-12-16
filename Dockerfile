# Servidor FiveM (FXServer + txAdmin) para Linux.
# Build de FXServer: 38435 (la "recommended" en diciembre de 2026).
# Para cambiar de build, consulta la URL "recommended_download" en
#   https://changelogs-live.fivem.net/api/changelog/versions/linux/server
# y pásala al construir:  docker compose build --build-arg FX_URL=<url>
FROM debian:bookworm-slim
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates xz-utils curl
ARG FX_URL=https://cfx-downloads.akamaized.net/prod/01a23105-a67f-78e3-9b08-b9484342f464/fx.tar.xz
RUN mkdir -p /opt/cfx && curl -fSL "$FX_URL" | tar -xJf - -C /opt/cfx
# 30120 = servidor de juego (TCP+UDP), 40120 = panel txAdmin
EXPOSE 30120 30120/udp 40120
# txAdmin guarda sus datos en /opt/cfx/txData (montado como volumen en docker-compose.yml)
WORKDIR /srv/fivem
ENTRYPOINT ["/opt/cfx/run.sh"]
