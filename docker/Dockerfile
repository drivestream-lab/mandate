# Mandate's one image; the API (src.main) and the worker (src.worker_main) run from it (ADR-001).
FROM python:3.12-slim AS builder
WORKDIR /app
RUN pip install --no-cache-dir poetry
COPY pyproject.toml poetry.lock ./
RUN poetry config virtualenvs.create false \
    && poetry install --only=main --no-root --no-interaction --no-ansi

FROM python:3.12-slim AS runtime
# git: the desks are git worktrees (DeskService).
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN groupadd -r -g 999 app && useradd -r -u 999 -g app -m app
WORKDIR /app
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin
COPY src/ ./src/
COPY postgres_migrations/ ./postgres_migrations/
COPY config/ ./config/
RUN chmod -R go-w src postgres_migrations config
# The desks volume takes this folder's owner when Docker first creates it.
RUN mkdir /desk && chown app:app /desk
USER app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8000
