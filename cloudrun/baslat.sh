#!/bin/sh
# Cloud Run'da kapsayıcı açılışı: önce veritabanı Cloud Storage'dan geri yüklenir, sonra sunucu Litestream altında çalışır.
# Kovada kopya varken geri yükleme başarısız olursa kapsayıcı açılmaz: boş kayıtla açılıp eskisinin üzerine yazmasın.
set -eu
: "${JB_KOVA:?JB_KOVA (Cloud Storage kovası) verilmeli}"
AYAR=/app/cloudrun/litestream.yml
litestream restore -config "$AYAR" -if-db-not-exists -if-replica-exists "$JB_KAYIT"
exec litestream replicate -config "$AYAR" -exec "python /app/sunucu/server.py"
