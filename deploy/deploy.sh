#!/usr/bin/env bash
# jobbridge'i paketler, bir Docker makinesinde görüntü olarak kurar ve kapsayıcıyı yeniler.
# Paket: son commit'in git arşivi (kaydedilmemiş değişiklikler pakete girmez).
# Kayıtlar (~/jobbridge/veri) korunur. sudo gerekmez; kullanıcı docker grubunda olmalı.
# Kullanım: ./deploy/deploy.sh kullanici@sunucu [kapı]
set -euo pipefail
HEDEF="${1:?Kullanım: $0 kullanici@sunucu [kapı]}"
KAPI="${2:-8095}"
cd "$(dirname "$0")/.."
SURUM="$(git rev-parse --short HEAD)"
PAKET="jobbridge-$SURUM.tar.gz"
mkdir -p dist
git archive --format=tar.gz -o "dist/$PAKET" HEAD
echo "Paket: dist/$PAKET"

ssh "$HEDEF" 'mkdir -p ~/jobbridge/paketler ~/jobbridge/veri'
scp "dist/$PAKET" "$HEDEF:jobbridge/paketler/"
ssh "$HEDEF" "set -e
docker build -q -t jobbridge:$SURUM -t jobbridge:latest - < ~/jobbridge/paketler/$PAKET
docker rm -f jobbridge >/dev/null 2>&1 || true
ORTAM=''; [ -f \$HOME/jobbridge/ortam ] && ORTAM=\"--env-file \$HOME/jobbridge/ortam\"
AG=''; docker network inspect jobbridge-ag >/dev/null 2>&1 && AG=\"--network jobbridge-ag -e JB_LIBRE_URL=http://jobbridge-ceviri:5000\"
docker run -d --name jobbridge --restart unless-stopped -p $KAPI:8080 \$ORTAM \$AG \
  -v \$HOME/jobbridge/veri:/veri jobbridge:$SURUM >/dev/null
sleep 3; docker ps --filter name=jobbridge --format '{{.Image}} {{.Status}}'"
echo "Kuruldu: jobbridge:$SURUM → http://<sunucu>:$KAPI/"
