#!/usr/bin/env bash
# Sunucudaki kayıtların tam yedeğini (kayıtlar + yüklenen belgeler) bu bilgisayara indirir. Sunucu durmaz.
# Kişisel veri içerir: şifreli bir diskte saklayın.
# Kullanım: ./deploy/yedek-indir.sh kullanici@sunucu [klasör]
set -euo pipefail
HEDEF="${1:?Kullanım: $0 kullanici@sunucu [klasör]}"
KLASOR="${2:-yedek}"
umask 077
mkdir -p "$KLASOR"
DOSYA="$KLASOR/jobbridge-$(date +%Y%m%d-%H%M%S).tar.gz"
# Önce tutarlı bir kopya alınır; canlı veri.db yerine yedekler klasöründeki kopya taşınır.
ssh "$HEDEF" 'docker exec jobbridge python /app/sunucu/server.py --yedekle >&2 && tar czf - -C ~/jobbridge/veri yedekler dosyalar' > "$DOSYA.yarim"
tar tzf "$DOSYA.yarim" | grep '^yedekler/veri-.*\.db$' >/dev/null || { echo "İndirilen yedek eksik: $DOSYA.yarim" >&2; exit 1; }
mv "$DOSYA.yarim" "$DOSYA"
echo "İndirildi: $DOSYA"
