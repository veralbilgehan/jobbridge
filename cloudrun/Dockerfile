# jobbridge, Google Cloud Run için: veritabanı kapsayıcının kendi diskinde, Litestream ile Cloud Storage'a kopyalanır.
# Sunucuya kurulan sürüm (kök dizindeki Dockerfile) bundan etkilenmez. Kurulum: deploy/cloudrun.sh
FROM python:3.12-slim

ARG LITESTREAM=v0.3.13
ARG LITESTREAM_SHA256=eb75a3de5cab03875cdae9f5f539e6aedadd66607003d9b1e7a9077948818ba0
# Klasik Docker kurucusunda da çalışsın diye tek satır (heredoc ve ADD --checksum BuildKit ister).
RUN python -c "import hashlib,io,tarfile,urllib.request as u; v='${LITESTREAM}'; \
d=u.urlopen(f'https://github.com/benbjohnson/litestream/releases/download/{v}/litestream-{v}-linux-amd64.tar.gz',timeout=60).read(); \
assert hashlib.sha256(d).hexdigest()=='${LITESTREAM_SHA256}','litestream checksum'; \
tarfile.open(fileobj=io.BytesIO(d)).extract('litestream','/usr/local/bin')"
RUN mkdir -p /yerel && chown 1000:1000 /yerel

WORKDIR /app
COPY index.html ./
COPY sunucu/ ./sunucu/
COPY ceviri/UniversalTranslator.js ./ceviri/
COPY cloudrun/litestream.yml cloudrun/baslat.sh ./cloudrun/

# /veri: Cloud Storage kovası (dosyalar, oturumlar, günlük yedekler). /yerel: veritabanı (SQLite kilitleri kovada çalışmaz).
ENV JB_VERI=/veri \
    JB_KAYIT=/yerel/veri.db \
    JB_PORT=8080 \
    JB_TOHUM=bos \
    JB_VEKIL=cloudrun \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER 1000:1000
EXPOSE 8080
CMD ["/bin/sh", "/app/cloudrun/baslat.sh"]
