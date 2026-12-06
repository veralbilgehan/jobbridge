#!/usr/bin/env bash
# index.html dosyasını sunucuya kopyalar ve /var/www/jobbridge altına yerleştirir.
# Kullanım: ./deploy/deploy.sh kullanici@sunucu
set -euo pipefail
HEDEF="${1:?Kullanım: $0 kullanici@sunucu}"
cd "$(dirname "$0")/.."
scp index.html "$HEDEF:/tmp/jobbridge-index.html"
ssh "$HEDEF" 'sudo install -d -m 755 /var/www/jobbridge && sudo install -m 644 /tmp/jobbridge-index.html /var/www/jobbridge/index.html && rm /tmp/jobbridge-index.html'
echo "Yüklendi. nginx'te /jobbridge/ konumu yoksa deploy/nginx-jobbridge.conf içeriğini ekleyip 'sudo nginx -t && sudo systemctl reload nginx' çalıştırın."
