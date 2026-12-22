#!/usr/bin/env bash
# Sunucuda çalışır; deploy.sh çağırır. Kullanım: kur.sh <sürüm> <kapı>
set -euo pipefail
SURUM="$1"; KAPI="$2"
KOK="${JB_KOK:-$HOME/jobbridge}"
AD="${JB_AD:-jobbridge}"
YEDEK="$KOK/yedekler/veri-$SURUM.tar.gz"

baslat() {  # baslat <görüntü>
  local ek=()
  if [ -f "$KOK/ortam" ]; then ek+=(--env-file "$KOK/ortam"); fi
  if docker network inspect jobbridge-ag >/dev/null 2>&1; then ek+=(--network jobbridge-ag -e JB_LIBRE_URL=http://jobbridge-ceviri:5000); fi
  docker run -d --name "$AD" --restart unless-stopped -p "$KAPI:8080" --log-opt max-size=10m --log-opt max-file=5 \
    ${ek[@]+"${ek[@]}"} -v "$KOK/veri:/veri" "$1" >/dev/null
}
saglikli() {
  for _ in $(seq 30); do
    if docker exec "$AD" python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/saglik', timeout=3)" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  return 1
}

docker build -q -t "jobbridge:$SURUM" - < "$KOK/paketler/jobbridge-$SURUM.tar.gz" >/dev/null
ONCEKI="$(docker inspect --format '{{.Image}}' "$AD" 2>/dev/null || true)"

# Durdurulup yedeklenir: yedek yarım bir kayda denk gelmesin.
docker stop -t 20 "$AD" >/dev/null 2>&1 || true
if ! tar czf "$YEDEK" -C "$KOK" veri; then
  rm -f "$YEDEK"
  if [ -n "$ONCEKI" ]; then docker start "$AD" >/dev/null; fi
  echo "Yedek alınamadı; kurulum yapılmadı, çalışan sürüm yeniden başlatıldı." >&2; exit 1
fi
chmod 600 "$YEDEK"
echo "Yedek: $YEDEK"

docker rm -f "$AD" >/dev/null 2>&1 || true
if baslat "jobbridge:$SURUM" && saglikli; then
  docker tag "jobbridge:$SURUM" jobbridge:latest
  echo "Kuruldu: jobbridge:$SURUM, kapı $KAPI"
  exit 0
fi

echo "Yeni sürüm açılmadı. Son günlük satırları:" >&2
docker logs --tail 30 "$AD" >&2 || true
docker rm -f "$AD" >/dev/null 2>&1 || true
if [ -n "$ONCEKI" ]; then
  # Yeni sürüm kayıtları dönüştürmüş olabilir: klasör silinmez, kenara alınır; yedekteki geri konur.
  mv "$KOK/veri" "$KOK/veri-basarisiz-$SURUM"
  tar xzf "$YEDEK" -C "$KOK"
  baslat "$ONCEKI"
  if saglikli; then echo "Önceki sürüm geri getirildi." >&2; else echo "DİKKAT: önceki sürüm de açılmadı; 'docker logs $AD' ile bakın." >&2; fi
fi
exit 1
