#!/usr/bin/env bash
# Logical PostgreSQL backup (custom format, 14-day retention) into ./backups. Schedule via cron, e.g.
#   15 2 * * * cd /path/to/HumanScriptAI && ./scripts/backup.sh >> backups/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups
docker compose --profile backup run --rm backup
ls -1t backups/*.dump | head -n 3
