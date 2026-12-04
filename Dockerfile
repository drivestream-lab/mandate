# Multi-stage build for mandate.
FROM python:3.12-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y build-essential curl && rm -rf /var/lib/apt/lists/*
RUN pip install poetry

COPY pyproject.toml poetry.lock ./
RUN poetry config virtualenvs.create false && \
    poetry install --only=main --no-root --no-interaction --no-ansi

FROM python:3.12-slim AS runtime

# git: the forge prepares and reads the shared desks (W2-T2).
RUN apt-get update && apt-get install -y curl git && rm -rf /var/lib/apt/lists/*
# The service user's uid. A deployment whose agents share a desk with Mandate (W2-T2) builds with
# the agents' uid, so both work in the folder as the same owner; the default is unchanged.
ARG APP_UID=999
RUN groupadd -r -g "${APP_UID}" app && useradd -r -u "${APP_UID}" -g app app

WORKDIR /app

COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin
COPY src/ ./src/
COPY personas/ ./personas/
COPY fleet/ ./fleet/
COPY policy/ ./policy/
COPY postgres_migrations/ ./postgres_migrations/
COPY scripts/ ./scripts/
COPY docker/mandate/entrypoint.sh ./entrypoint.sh
# Code is root-owned and not writable by the app user: the entrypoint runs scripts and
# migrations as root, so the service must not be able to rewrite them.
RUN chmod +x entrypoint.sh && chmod +x scripts/*.sh && chmod -R go-w src personas fleet policy postgres_migrations scripts entrypoint.sh
RUN mkdir -p logs && chown app:app logs

USER app
EXPOSE 8000

HEALTHCHECK --interval=300s --timeout=10s --start-period=60s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

ENTRYPOINT ["./entrypoint.sh"]
