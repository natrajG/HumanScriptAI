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
SITES_DIR="${HSAI_CADDY_SITES_DIR:-/srv/caddy-sites}"
SITE_FILE="${SITES_DIR}/humanscriptai.caddy"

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

# The shared Caddy (TechPrep stack) imports one file per app from /srv/caddy-sites.
# Never edit the main Caddyfile or reload from /etc/caddy/Caddyfile: that bind mount goes stale
# and reloading it has dropped other apps' sites before.
echo "==> Publishing Caddy site for ${HOST_DOMAIN}..."
if ! grep -q '^import /etc/caddy/sites/' "$CADDYFILE" || ! docker exec "$CADDY_CONTAINER" test -d /etc/caddy/sites; then
  echo "ERROR: shared Caddy does not import ${SITES_DIR} yet; deploy TechPrep first." >&2
  exit 1
fi
if grep -q '# HUMANSCRIPTAI BEGIN' "$CADDYFILE"; then
  tmp_file="$(mktemp)"
  awk '/# HUMANSCRIPTAI BEGIN/ {skip=1; next} /# HUMANSCRIPTAI END/ {skip=0; next} !skip {print}' "$CADDYFILE" > "$tmp_file"
  cat "$tmp_file" > "$CADDYFILE"
  rm -f "$tmp_file"
fi

backup_file=""
if [ -f "$SITE_FILE" ]; then backup_file="$(mktemp)"; cp "$SITE_FILE" "$backup_file"; fi
tmp_file="$(mktemp)"
cat > "$tmp_file" <<EOF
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
EOF
install -m 644 "$tmp_file" "$SITE_FILE"
rm -f "$tmp_file"

reload_caddy() {
  docker exec -i "$CADDY_CONTAINER" sh -c 'cat > /config/Caddyfile.current' < "$CADDYFILE" &&
    docker exec "$CADDY_CONTAINER" caddy reload --config /config/Caddyfile.current --adapter caddyfile
}
if ! reload_caddy; then
  if [ -n "$backup_file" ]; then cp "$backup_file" "$SITE_FILE"; else rm -f "$SITE_FILE"; fi
  reload_caddy || true
  echo "ERROR: Caddy rejected the HumanScriptAI site; previous config restored." >&2
  exit 1
fi
rm -f "$backup_file"

echo "HumanScriptAI healthy and Caddy reloaded for https://${HOST_DOMAIN}"
