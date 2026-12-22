#!/usr/bin/env bash
# jobbridge'i paketler, bir Docker makinesinde görüntü olarak kurar ve kapsayıcıyı yeniler.
#   1. Paket bu klasördeki dosyalardan hazırlanır (git gerekmez).
#   2. Çalışan sürüm durdurulur, ~/jobbridge/veri klasörünün tam yedeği alınır (~/jobbridge/yedekler).
#   3. Yeni sürüm başlatılır ve sağlık denetimi beklenir. Açılmazsa önceki sürüm, yedekteki kayıtlarla geri gelir.
# sudo gerekmez; kullanıcı docker grubunda olmalı.
# Kullanım: ./deploy/deploy.sh kullanici@sunucu [kapı]
set -euo pipefail
HEDEF="${1:?Kullanım: $0 kullanici@sunucu [kapı]}"
KAPI="${2:-8095}"
[[ "$KAPI" =~ ^[0-9]+$ ]] || { echo "Kapı sayı olmalı: $KAPI" >&2; exit 1; }
cd "$(dirname "$0")/.."
SURUM="$(date +%Y%m%d-%H%M%S)"
PAKET="jobbridge-$SURUM.tar.gz"
mkdir -p dist
tar --exclude='__pycache__' -czf "dist/$PAKET" Dockerfile .dockerignore index.html sunucu ceviri
echo "Paket: dist/$PAKET"

ssh "$HEDEF" 'mkdir -p ~/jobbridge/paketler ~/jobbridge/veri ~/jobbridge/yedekler'
scp "dist/$PAKET" "$HEDEF:jobbridge/paketler/"
ssh "$HEDEF" bash -s -- "$SURUM" "$KAPI" < deploy/kur.sh
