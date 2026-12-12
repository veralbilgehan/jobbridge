#!/usr/bin/env bash
# jobbridge için ücretsiz, kendi sunucumuzda çalışan çeviri motoru (LibreTranslate) kurar.
# Yazılar sunucudan dışarı çıkmaz, kota yoktur. Dışarıya kapı açılmaz; yalnız jobbridge kapsayıcısı erişir.
# Kullanım: bash deploy/ceviri-motoru.sh kullanici@sunucu
# Kurulumdan sonra deploy/deploy.sh jobbridge'i aynı ağa bağlar ve JB_LIBRE_URL'i verir.
set -euo pipefail
HEDEF="${1:?kullanım: bash deploy/ceviri-motoru.sh kullanici@sunucu}"
DILLER="${JB_LIBRE_DILLER:-tr,en,id,tl,ky,ru,az,ar,de}"
ssh "$HEDEF" "set -e
docker network inspect jobbridge-ag >/dev/null 2>&1 || docker network create jobbridge-ag >/dev/null
docker volume inspect jobbridge-lt >/dev/null 2>&1 || docker volume create jobbridge-lt >/dev/null
docker rm -f jobbridge-ceviri >/dev/null 2>&1 || true
docker run -d --name jobbridge-ceviri --restart unless-stopped --network jobbridge-ag \
  --memory 3g --cpus 2 \
  -e LT_LOAD_ONLY=$DILLER -e LT_DISABLE_WEB_UI=true -e LT_UPDATE_MODELS=false -e LT_THREADS=2 \
  -v jobbridge-lt:/home/libretranslate/.local \
  libretranslate/libretranslate:latest >/dev/null
echo 'Çeviri motoru başlatıldı (ilk açılışta dil modelleri indirilir, birkaç dakika sürebilir).'"
