#!/usr/bin/env bash
# Uygulamayı ve sunucuyu bir Docker makinesine kopyalar ve jobbridge kapsayıcısını yeniden başlatır.
# Kayıtlar (~/jobbridge/veri) korunur. sudo gerekmez; kullanıcı docker grubunda olmalı.
# Kullanım: ./deploy/deploy.sh kullanici@sunucu [kapı]
set -euo pipefail
HEDEF="${1:?Kullanım: $0 kullanici@sunucu [kapı]}"
KAPI="${2:-8095}"
cd "$(dirname "$0")/.."
ssh "$HEDEF" 'mkdir -p ~/jobbridge/app/sunucu ~/jobbridge/veri'
scp index.html README.md "$HEDEF:jobbridge/app/"
scp sunucu/server.py sunucu/jb-sunucu.js sunucu/ornek.json "$HEDEF:jobbridge/app/sunucu/"
ssh "$HEDEF" "docker rm -f jobbridge >/dev/null 2>&1 || true
docker run -d --name jobbridge --restart unless-stopped --user \$(id -u):\$(id -g) -p $KAPI:8080 \
  -v \$HOME/jobbridge/app:/app:ro -v \$HOME/jobbridge/veri:/veri -e JB_VERI=/veri -e JB_TOHUM=${JB_TOHUM:-ornek} -e PYTHONUNBUFFERED=1 \
  python:3.12-slim python /app/sunucu/server.py
sleep 2; docker logs --tail 5 jobbridge"
echo "Kuruldu: http://<sunucu>:$KAPI/"
