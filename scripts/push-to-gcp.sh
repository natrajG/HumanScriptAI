#!/usr/bin/env bash
# Deploy the working tree (without docs or ignored files) to the GCP VM.
# Usage: ./scripts/push-to-gcp.sh
# First deployment only: HSAI_GOOGLE_SECRET=/path/to/client_secret.json ./scripts/push-to-gcp.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

PROJECT="${GCP_PROJECT:-humanscriptai}"
ZONE="${GCP_ZONE:-asia-south1-a}"
VM="${GCP_VM:-hsai-prod}"
APP_DIR=/srv/humanscriptai
GCLOUD="$(command -v gcloud || echo "$HOME/google-cloud-sdk/bin/gcloud")"
vm() {
  "$GCLOUD" compute ssh "$VM" --project="$PROJECT" --zone="$ZONE" --tunnel-through-iap --quiet --command="$1"
}

# The server .env holds the database password, so it is created once and never overwritten.
if ! vm "sudo test -f $APP_DIR/.env"; then
  : "${HSAI_GOOGLE_SECRET:?set HSAI_GOOGLE_SECRET for the first deployment}"
  python3 infra/gcp/make-env.py .env "$HSAI_GOOGLE_SECRET" |
    vm "sudo mkdir -p $APP_DIR && sudo sh -c 'umask 077; cat > $APP_DIR/.env.new && mv $APP_DIR/.env.new $APP_DIR/.env'"
fi

git ls-files -z --cached --others --exclude-standard -- . ':!docs' ':!*.md' |
  tar --null -T - -czf - |
  vm "sudo tar -xzf - -C $APP_DIR"
vm "sudo bash $APP_DIR/infra/gcp/deploy.sh"
