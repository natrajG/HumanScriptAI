#!/usr/bin/env bash
# Push HumanScriptAI changes to live production server (AWS Lightsail).
# Usage: ./scripts/push-to-live.sh [--skip-git]
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SSH_KEY="${HSAI_SSH_KEY:-$HOME/.ssh/techprep-lightsail}"
INSTANCE_NAME="${HSAI_INSTANCE:-techprep-prod-small}"
INSTANCE_IP="${HSAI_IP:-13.201.213.33}"
REMOTE_USER="${HSAI_REMOTE_USER:-ubuntu}"
REMOTE_APP_DIR="${HSAI_REMOTE_DIR:-/srv/humanscriptai}"

export PATH="$HOME/.nvm/versions/node/v22.23.3/bin:$HOME/.local/bin:$PATH"

SKIP_GIT=false
for arg in "$@"; do
  case "$arg" in
    --skip-git) SKIP_GIT=true ;;
  esac
done

echo "==> [1/4] Ensuring SSH access to Lightsail (${INSTANCE_NAME})..."
MY_IP="$(curl -fsS https://ifconfig.me 2>/dev/null || curl -fsS https://api.ipify.org 2>/dev/null || true)"
if [ -n "$MY_IP" ] && command -v aws >/dev/null 2>&1; then
  aws lightsail open-instance-public-ports \
    --instance-name "$INSTANCE_NAME" \
    --port-info fromPort=22,toPort=22,protocol=tcp,cidrs="${MY_IP}/32" \
    >/dev/null 2>&1 || true
fi

echo "==> [2/4] Syncing code to ${REMOTE_USER}@${INSTANCE_IP}:${REMOTE_APP_DIR}..."
rsync -az --delete \
  -e "ssh -o StrictHostKeyChecking=accept-new -o BatchMode=yes -i $SSH_KEY" \
  --exclude "/.env" \
  --exclude ".env.*" \
  --exclude ".git" \
  --exclude ".idea" \
  --exclude "node_modules" \
  --exclude "*/node_modules" \
  --exclude "*/*/node_modules" \
  --exclude ".next" \
  --exclude "*/.next" \
  --exclude "__pycache__" \
  --exclude "*.pyc" \
  --exclude ".venv" \
  --exclude "frontend/test-results" \
  --exclude "frontend/playwright-report" \
  "$REPO_DIR/" \
  "${REMOTE_USER}@${INSTANCE_IP}:${REMOTE_APP_DIR}/"

echo "==> [3/4] Running deployment on server..."
ssh -o BatchMode=yes -i "$SSH_KEY" "${REMOTE_USER}@${INSTANCE_IP}" \
  "bash ${REMOTE_APP_DIR}/infra/lightsail/deploy.sh"

echo "==> [4/4] Checking Git remote push..."
if [ "$SKIP_GIT" = false ] && git -C "$REPO_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if git -C "$REPO_DIR" push origin main 2>&1; then
    echo "Pushed commits to origin main."
  else
    echo "Notice: Git remote push skipped (configure remote or pass --skip-git)."
  fi
fi

echo "==> Done! HumanScriptAI is live at https://humanscriptai.interviewassistant.in/"
