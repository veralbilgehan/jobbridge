#!/usr/bin/env bash
set -euo pipefail

PROJE="${1:-gen-lang-client-0367124859}"
BOLGE="${2:-europe-west3}"
SERVIS="${3:-jobbridge}"
BUCKET="${4:-${PROJE}-${SERVIS}-veri}"

cd "$(dirname "$0")/.."

if ! command -v gcloud >/dev/null 2>&1; then
  echo "Hata: gcloud CLI bulunamadı." >&2
  echo "Kurulum: https://cloud.google.com/sdk/docs/install" >&2
  exit 1
fi

gcloud config set project "$PROJE" >/dev/null

gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  storage.googleapis.com

if ! gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://$BUCKET" \
    --location="$BOLGE" \
    --uniform-bucket-level-access
fi

PROJECT_NUMBER="$(gcloud projects describe "$PROJE" --format='value(projectNumber)')"
RUNTIME_SERVICE_ACCOUNT="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

gcloud projects add-iam-policy-binding "$PROJE" \
  --member="serviceAccount:$RUNTIME_SERVICE_ACCOUNT" \
  --role="roles/storage.objectAdmin" >/dev/null

gcloud run deploy "$SERVIS" \
  --source=. \
  --region="$BOLGE" \
  --allow-unauthenticated \
  --port=8080 \
  --set-env-vars="JB_VERI=/veri,JB_PORT=8080,JB_TOHUM=bos" \
  --add-volume="name=jobbridge-veri,type=cloud-storage,bucket=$BUCKET" \
  --add-volume-mount="volume=jobbridge-veri,mount-path=/veri"

URL="$(gcloud run services describe "$SERVIS" \
  --region="$BOLGE" \
  --format='value(status.url)')"

echo "Yayınlandı: $URL"
