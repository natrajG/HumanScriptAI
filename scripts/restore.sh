#!/usr/bin/env bash
# Restore a backup produced by backup.sh:  ./scripts/restore.sh backups/humanscriptai-YYYYmmdd-HHMMSS.dump
set -euo pipefail
cd "$(dirname "$0")/.."
DUMP="${1:?usage: restore.sh <file.dump>}"
read -r -p "This replaces the current database contents. Continue? [y/N] " ok
[ "$ok" = "y" ] || exit 1
docker compose exec -T postgres pg_restore -U hsai -d humanscriptai --clean --if-exists --no-owner < "$DUMP"
echo "Restored $DUMP"
