FROM python:3.12-slim AS base

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ app/
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENV AUDIO_DIR=/audio \
    PUID=1000 \
    PGID=1000

EXPOSE 8000

ENTRYPOINT ["/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# Dev image: adds test tooling. docker-compose.dev.yml builds this target;
# the production image stays at `base`.
FROM base AS dev
RUN pip install --no-cache-dir pytest==8.4.1 httpx==0.28.1
