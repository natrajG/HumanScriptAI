#!/usr/bin/env bash
# Start HumanScriptAI and optionally run practical validation checks.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

HTTP_PORT="${HTTP_PORT:-8580}"
export JWT_SECRET="${JWT_SECRET:-humanscriptai-local-dev-secret-0123456789abcdef}"
MODE="${1:-all}" # all | start | tunnel

log() { printf "\n[%s] %s\n" "$(date +%H:%M:%S)" "$*"; }
warn() { printf "\n[WARN] %s\n" "$*" >&2; }

if [[ "$MODE" != "all" && "$MODE" != "start" && "$MODE" != "tunnel" ]]; then
  echo "Usage: scripts/start-and-test.sh [start|all|tunnel]"
  echo "  start: start application only"
  echo "  all:   start application and run checks (default)"
  echo "  tunnel: start application and open Cloudflare tunnel"
  exit 1
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
  log "Created .env from .env.example (JWT_SECRET is provided through environment for this run)."
fi

wait_for_url() {
  local url="$1"
  local attempts="${2:-90}"
  local sleep_seconds="${3:-2}"
  local i
  for ((i = 1; i <= attempts; i++)); do
    if curl -fsS "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep "$sleep_seconds"
  done
  return 1
}

log "Starting Docker services..."
docker compose up -d --build

log "Waiting for API readiness..."
wait_for_url "http://localhost:${HTTP_PORT}/health/ready" 120 2 || {
  docker compose ps
  warn "API did not become ready in time."
  exit 1
}

log "Smoke-checking public endpoints..."
curl -fsS "http://localhost:${HTTP_PORT}/health" >/dev/null
curl -fsS "http://localhost:${HTTP_PORT}/api/docs" >/dev/null
curl -fsS "http://localhost:${HTTP_PORT}/login" >/dev/null

log "Application started."
echo "App:      http://localhost:${HTTP_PORT}"
echo "API docs: http://localhost:${HTTP_PORT}/api/docs"

if [[ "$MODE" == "start" ]]; then
  exit 0
fi

if [[ "$MODE" == "tunnel" ]]; then
  if ! command -v cloudflared >/dev/null 2>&1; then
    warn "cloudflared is not installed."
    warn "Install: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
    exit 1
  fi
  log "Starting Cloudflare tunnel to http://localhost:${HTTP_PORT} ..."
  LOG_FILE="$(mktemp -t hsai-cloudflared.XXXXXX.log)"
  cloudflared tunnel --url "http://localhost:${HTTP_PORT}" --logfile "$LOG_FILE" --no-autoupdate &
  TUNNEL_PID=$!
  cleanup() {
    kill "$TUNNEL_PID" 2>/dev/null || true
    rm -f "$LOG_FILE"
  }
  trap cleanup EXIT INT TERM

  PUBLIC_URL=""
  for _ in {1..60}; do
    if [[ -s "$LOG_FILE" ]]; then
      PUBLIC_URL="$(grep -Eo 'https://[a-zA-Z0-9.-]+trycloudflare.com' "$LOG_FILE" | head -n1 || true)"
      if [[ -n "$PUBLIC_URL" ]]; then
        break
      fi
    fi
    if ! kill -0 "$TUNNEL_PID" 2>/dev/null; then
      break
    fi
    sleep 1
  done

  if [[ -n "$PUBLIC_URL" ]]; then
    echo "Public URL: ${PUBLIC_URL}"
  else
    if ! kill -0 "$TUNNEL_PID" 2>/dev/null; then
      warn "Cloudflare tunnel failed to start."
      warn "Recent cloudflared logs:"
      tail -n 40 "$LOG_FILE" || true
      exit 1
    fi
    warn "Tunnel started but no public URL was detected yet."
    warn "Recent cloudflared logs:"
    tail -n 20 "$LOG_FILE" || true
  fi

  log "Tunnel running. Press Ctrl+C to stop."
  wait "$TUNNEL_PID"
  exit $?
fi

if [[ ! -x backend/.venv/bin/python ]]; then
  log "backend/.venv not found; running uv sync..."
  (cd backend && uv sync)
fi

log "Running backend tests (pytest)..."
(cd backend && .venv/bin/python -m pytest tests -q)

log "Running backend lint (ruff)..."
(cd backend && .venv/bin/ruff check app tests evals)

if [[ ! -x frontend/node_modules/.bin/eslint || ! -x frontend/node_modules/.bin/next ]]; then
  warn "frontend/node_modules is missing or incomplete; skipping frontend checks."
  warn "Run 'cd frontend && npm ci' with Node 22+, then re-run this script."
  log "Start + backend checks succeeded."
  exit 0
fi

log "Running frontend lint (eslint)..."
(cd frontend && ./node_modules/.bin/eslint .)

log "Running frontend production build (next build)..."
(cd frontend && ./node_modules/.bin/next build)

NODE_MAJOR="$(node -p "process.versions.node.split('.')[0]" 2>/dev/null || echo 0)"
if [[ "$NODE_MAJOR" -ge 20 ]]; then
  log "Running frontend unit tests (vitest)..."
  (cd frontend && ./node_modules/.bin/vitest run)
else
  warn "Skipping vitest: Node >= 20 is required (detected: $(node -v 2>/dev/null || echo unknown))."
fi

log "All selected checks passed."
