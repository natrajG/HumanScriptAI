#!/usr/bin/env bash
# Local development without Docker for the app processes: infra in Docker, API + worker on the host.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose up -d postgres redis minio
cd backend
.venv/bin/alembic upgrade head
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://localhost:11434}"
export CELERY_EAGER="${CELERY_EAGER:-true}"   # run background jobs in-process
exec .venv/bin/uvicorn app.main:app --reload --port "${API_PORT:-8010}"
