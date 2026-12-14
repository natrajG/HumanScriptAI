#!/usr/bin/env bash
# Stop HumanScriptAI Docker services.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

MODE="${1:-stop}" # stop | clean

if [[ "$MODE" != "stop" && "$MODE" != "clean" ]]; then
  echo "Usage: scripts/stop.sh [stop|clean]"
  echo "  stop:  stop and remove containers/networks"
  echo "  clean: stop and also remove named volumes (data reset)"
  exit 1
fi

if [[ "$MODE" == "clean" ]]; then
  docker compose down -v --remove-orphans
else
  docker compose down --remove-orphans
fi

docker compose ps
