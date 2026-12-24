#!/usr/bin/env bash
# Create the HumanScriptAI production VM and its network. Safe to re-run.
set -euo pipefail

PROJECT="${GCP_PROJECT:-humanscriptai}"
REGION="${GCP_REGION:-asia-south1}"
ZONE="${GCP_ZONE:-asia-south1-a}"
VM="${GCP_VM:-hsai-prod}"
NET=hsai-net
GCLOUD="$(command -v gcloud || echo "$HOME/google-cloud-sdk/bin/gcloud")"
gc() { "$GCLOUD" --project="$PROJECT" --quiet "$@"; }
exists() { gc "$@" >/dev/null 2>&1; }

exists compute networks describe "$NET" || gc compute networks create "$NET" --subnet-mode=auto
exists compute firewall-rules describe hsai-web ||
  gc compute firewall-rules create hsai-web --network="$NET" --allow=tcp:80,tcp:443 --target-tags=hsai
# SSH is reachable only through Identity-Aware Proxy.
exists compute firewall-rules describe hsai-iap-ssh ||
  gc compute firewall-rules create hsai-iap-ssh --network="$NET" --allow=tcp:22 \
    --source-ranges=35.235.240.0/20 --target-tags=hsai
exists compute addresses describe hsai-ip --region="$REGION" ||
  gc compute addresses create hsai-ip --region="$REGION"

exists compute instances describe "$VM" --zone="$ZONE" ||
  gc compute instances create "$VM" --zone="$ZONE" --machine-type=e2-medium \
    --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud \
    --boot-disk-size=50GB --boot-disk-type=pd-balanced \
    --network="$NET" --address=hsai-ip --tags=hsai \
    --no-service-account --no-scopes --shielded-secure-boot --deletion-protection

exists compute resource-policies describe hsai-daily --region="$REGION" ||
  gc compute resource-policies create snapshot-schedule hsai-daily --region="$REGION" \
    --daily-schedule --start-time=20:00 --max-retention-days=7
gc compute disks describe "$VM" --zone="$ZONE" --format='value(resourcePolicies)' | grep -q hsai-daily ||
  gc compute disks add-resource-policies "$VM" --zone="$ZONE" --resource-policies=hsai-daily

gc compute addresses describe hsai-ip --region="$REGION" --format='value(address)'
