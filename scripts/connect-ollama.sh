#!/usr/bin/env bash
# Attach an existing Ollama container to the HumanScriptAI compose network under the alias "ollama",
# so the api/worker reach it at http://ollama:11434 (no paid API needed).
set -euo pipefail
CONTAINER="${1:-ollama}"
NETWORK="${2:-humanscriptai_default}"
if ! docker inspect "$CONTAINER" >/dev/null 2>&1; then
  echo "Container '$CONTAINER' not found. Start the bundled one instead: docker compose --profile ollama up -d" >&2
  exit 1
fi
if docker inspect -f '{{json .NetworkSettings.Networks}}' "$CONTAINER" | grep -q "\"$NETWORK\""; then
  echo "'$CONTAINER' is already attached to $NETWORK"
else
  docker network connect --alias ollama "$NETWORK" "$CONTAINER"
  echo "Attached '$CONTAINER' to $NETWORK as 'ollama'"
fi
