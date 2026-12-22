#!/usr/bin/env bash
# jobbridge'i Google Cloud Run'a kurar ya da günceller. Google Cloud Shell'de (gcloud girişli) çalıştırın.
# Kullanım: ./deploy/cloudrun.sh PROJE_KIMLIGI [bölge]
#   ör.   ./deploy/cloudrun.sh jobbridge-123456 europe-west3
# Ortam: JB_MIN=0 → ziyaretçi yokken örnek kapanır (ücret düşer; varsayılan 1, bir örnek hep açık).
#
# Neden böyle:
# - Veritabanı (SQLite) kapsayıcının kendi diskindedir; Litestream her değişikliği saniyeler içinde kovaya
#   (litestream/) kopyalar ve kapsayıcı açılırken oradan geri yükler. SQLite kilitleri kova bağlantısında çalışmaz.
# - Dosyalar, oturumlar ve günlük yedekler Cloud Storage kovasında durur; kapsayıcıya /veri olarak bağlanır.
#   Önceki sürümün veri.json'u kovadaysa ilk açılışta veritabanına aktarılır.
# - Canlı güncelleme (SSE) bellektedir ve veritabanına tek yazan olmalı: en çok 1 örnek çalışır (--max-instances 1).
# - Görüntü cloudrun/Dockerfile'dan kurulur (kök dizindeki Dockerfile sunucuya kurulum içindir).
# - JB_VEKIL=cloudrun: istemci IP'si (hatalı giriş sınırı) ve HTTPS çerezi Cloud Run'ın ön ucuna göre ayarlanır.
set -euo pipefail
PROJE="${1:?Kullanım: $0 PROJE_KIMLIGI [bölge]}"
BOLGE="${2:-europe-west3}"
SERVIS="jobbridge"
KOVA="${PROJE}-jobbridge-veri"
SA="jobbridge-run@${PROJE}.iam.gserviceaccount.com"
cd "$(dirname "$0")/.."

gcloud config set project "$PROJE" >/dev/null
echo "API'ler açılıyor (ilk kurulumda birkaç dakika sürebilir)…"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com storage.googleapis.com

if ! gcloud storage buckets describe "gs://$KOVA" >/dev/null 2>&1; then
  echo "Kayıt kovası oluşturuluyor: gs://$KOVA ($BOLGE)"
  gcloud storage buckets create "gs://$KOVA" --location "$BOLGE" --uniform-bucket-level-access --public-access-prevention
fi

if ! gcloud iam service-accounts describe "$SA" >/dev/null 2>&1; then
  gcloud iam service-accounts create jobbridge-run --display-name "jobbridge Cloud Run"
fi
gcloud storage buckets add-iam-policy-binding "gs://$KOVA" --member "serviceAccount:$SA" \
  --role roles/storage.objectAdmin >/dev/null

DEPO="cloud-run-source-deploy"
if ! gcloud artifacts repositories describe "$DEPO" --location "$BOLGE" >/dev/null 2>&1; then
  gcloud artifacts repositories create "$DEPO" --repository-format docker --location "$BOLGE"
fi
GORUNTU="$BOLGE-docker.pkg.dev/$PROJE/$DEPO/$SERVIS:$(date +%Y%m%d-%H%M%S)"
echo "Görüntü kuruluyor: $GORUNTU"
gcloud builds submit --region "$BOLGE" --config cloudrun/cloudbuild.yaml --substitutions "_GORUNTU=$GORUNTU" .

echo "Kuruluyor: $SERVIS ($BOLGE)…"
gcloud run deploy "$SERVIS" --image "$GORUNTU" --region "$BOLGE" --quiet \
  --service-account "$SA" --allow-unauthenticated --execution-environment gen2 \
  --add-volume "name=veri,type=cloud-storage,bucket=$KOVA,mount-options=uid=1000;gid=1000" \
  --add-volume-mount "volume=veri,mount-path=/veri" \
  --set-env-vars "JB_VEKIL=cloudrun,JB_KOVA=$KOVA" \
  --min-instances "${JB_MIN:-1}" --max-instances 1 --concurrency 1000 \
  --cpu 1 --memory 1Gi --timeout 3600

URL="$(gcloud run services describe "$SERVIS" --region "$BOLGE" --format 'value(status.url)')"
echo
echo "Yayında: $URL"
echo "Sağlık: $URL/saglik"
echo "İlk kurulumda açılan Türkiye hesabının şifresi (yalnız bir kez yazılır):"
gcloud logging read "resource.type=cloud_run_revision AND resource.labels.service_name=$SERVIS AND textPayload:\"İlk hesap\"" \
  --limit 1 --format 'value(textPayload)' || true
