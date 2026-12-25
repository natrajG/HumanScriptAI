#!/usr/bin/env bash
# Executed with sudo on the GCP VM.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

[ -f .env ] || { echo "ERROR: $PWD/.env is missing." >&2; exit 1; }

if ! docker compose version >/dev/null 2>&1; then
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io docker-compose-v2 docker-buildx >/dev/null
fi

# The frontend build needs more than the VM's 4 GB of RAM.
if [ ! -f /swapfile ]; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

mkdir -p /srv/caddy-sites
docker network inspect edge >/dev/null 2>&1 || docker network create edge >/dev/null

COMPOSE="docker compose -f docker-compose.yml -f docker-compose.gcp.yml"
$COMPOSE build
$COMPOSE up -d --no-build --remove-orphans

for _ in $(seq 1 90); do
  if curl -fsS http://127.0.0.1:8580/health/ready; then
    echo
    exit 0
  fi
  sleep 2
done
echo "ERROR: HumanScriptAI failed readiness check." >&2
$COMPOSE logs --tail=50 api
exit 1
