#!/usr/bin/env bash
# Pull the local models HumanScriptAI routes to by default (override with the OLLAMA_MODEL_* env vars).
set -euo pipefail
CONTAINER="${OLLAMA_CONTAINER:-ollama}"
set -a; [ -f "$(dirname "$0")/../.env" ] && . "$(dirname "$0")/../.env"; set +a
for m in "${OLLAMA_MODEL_LIGHT:-qwen2.5:3b}" "${OLLAMA_MODEL_STANDARD:-qwen2.5:7b}" \
         "${OLLAMA_MODEL_HEAVY:-gemma3:12b}" "${OLLAMA_EMBED_MODEL:-nomic-embed-text}"; do
  echo "==> $m"
  docker exec "$CONTAINER" ollama pull "$m"
done
