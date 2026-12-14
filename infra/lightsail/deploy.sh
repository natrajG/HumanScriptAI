#!/usr/bin/env bash
# Remote deployment script executed on the AWS Lightsail instance.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$APP_DIR"

if [ ! -f "$APP_DIR/.env" ]; then
  echo "ERROR: $APP_DIR/.env is missing. Create it from .env.example before deploying." >&2
  exit 1
fi

COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
HOST_DOMAIN="${HSAI_HOST:-humanscriptai.interviewassistant.in}"
CADDYFILE="${HSAI_CADDYFILE:-/srv/techprep/app/infra/lightsail/Caddyfile}"
CADDY_CONTAINER="${HSAI_CADDY_CONTAINER:-techprep-caddy-1}"

echo "==> Building and starting HumanScriptAI production stack..."
$COMPOSE build
$COMPOSE up -d --no-build --remove-orphans

echo "==> Waiting for API readiness..."
HEALTHY=false
for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8580/health/ready >/dev/null 2>&1; then
    HEALTHY=true
    break
  fi
  sleep 2
done

if [ "$HEALTHY" != true ]; then
  echo "ERROR: HumanScriptAI failed readiness check." >&2
  $COMPOSE logs --tail=50 api
  exit 1
fi

if [ -f "$CADDYFILE" ]; then
  echo "==> Updating shared Caddyfile for ${HOST_DOMAIN}..."
  tmp_file="$(mktemp)"
  awk '
    BEGIN {skip=0}
    /# HUMANSCRIPTAI BEGIN/ {skip=1; next}
    /# HUMANSCRIPTAI END/ {skip=0; next}
    !skip {print}
  ' "$CADDYFILE" > "$tmp_file"
  cat >> "$tmp_file" <<EOF

# HUMANSCRIPTAI BEGIN
${HOST_DOMAIN} {
	encode gzip zstd
	request_body {
		max_size 45MB
	}
	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options "nosniff"
		-Server
	}
	reverse_proxy humanscriptai-nginx:80
}
# HUMANSCRIPTAI END
EOF
  cat "$tmp_file" > "$CADDYFILE"
  chmod 644 "$CADDYFILE"
  rm -f "$tmp_file"
  docker exec "$CADDY_CONTAINER" caddy reload --config /etc/caddy/Caddyfile || docker restart "$CADDY_CONTAINER"
fi

echo "HumanScriptAI healthy and Caddy reloaded for https://${HOST_DOMAIN}"
