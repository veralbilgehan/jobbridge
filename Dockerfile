# jobbridge: sayfa + sunucu tek görüntüde. Yalnız Python standart kütüphanesi; ek paket kurulmaz.
FROM python:3.12-slim

WORKDIR /app
COPY index.html ./
COPY sunucu/ ./sunucu/
COPY ceviri/UniversalTranslator.js ./ceviri/

# Kayıtlar /veri birimine yazılır; kapsayıcı yenilense de korunur.
# JB_TOHUM=bos: ilk açılışta örnek veri yüklenmez, yalnız bir Türkiye hesabı açılır (şifresi günlüğe yazılır).
ENV JB_VERI=/veri \
    JB_PORT=8080 \
    JB_TOHUM=bos \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER 1000:1000
EXPOSE 8080
VOLUME ["/veri"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/saglik', timeout=4).status==200 else 1)"

CMD ["python", "/app/sunucu/server.py"]
