# Entegrasyonlar

Başka projeler için yazılmış, buraya arşivlenen hazır modüller. jobbridge uygulamasının
kendisine (`index.html`, `sunucu/`, `ceviri/`) bağlı değildir. Docker imajına girmez.

| Klasör | Ne yapar | Nereden geldi |
|---|---|---|
| `kvkk-ceviri-react/` | KVKK korumalı Gemini çeviri paneli. TR/EN/DE/FR butonları, "Seçilen dil" başlığı ve diğer diller için açılır menü içerir. Bağımsız bir Vite + React + Tailwind uygulamasıdır. | `humaniusnew` KVKK sayfası |
| `kvkk-ceviri-flask/` | Aynı çevirinin sunucu tarafı (Flask Blueprint, `POST /api/ceviri`). Gemini anahtarı sunucuda kalır. | `biglo` sunucusu |
| `apify-icerik-cek/` | Apify `website-content-crawler` ile URL'den sayfa metni çeker. Supabase Edge Function ve React sayfasından oluşur. | `humaniusnew` |

## KVKK koruması nasıl çalışır?

Metin Gemini'ye gitmeden önce şu değerler `[[KVKK_n]]` etiketleriyle değiştirilir:
TC kimlik no, IBAN (TR), kart numarası, telefon (05xx / +90) ve e-posta.
Çeviri döndüğünde gerçek değerler geri konur. Gemini bir etiketi kaybeder ya da
değiştirirse çeviri verilmez.

**Ad-soyad gibi serbest metin kişisel veriler kalıpla yakalanamaz ve Gemini'ye gider.**
Canlıya almadan önce aydınlatma metnine Google'a (yurt dışına) aktarımı ekleyin.

## kvkk-ceviri-react

```bash
cd entegrasyonlar/kvkk-ceviri-react
npm install
cp .env.example .env   # VITE_GEMINI_API_KEY
npm run dev
```

`VITE_` değişkenleri tarayıcıya gömülür. Canlıda çeviriyi sunucu tarafına
(ör. `kvkk-ceviri-flask`) taşıyın ya da anahtara alan adı kısıtlaması ekleyin.

## kvkk-ceviri-flask

- `ceviri/__init__.py`: `ceviri_api` Blueprint'i. `GET /api/ceviri` durum ve dil listesini döndürür. `POST /api/ceviri` çevirir; gövdesi `{"metin": "...", "dil": "EN"}` biçimindedir.
- `GEMINI_API_KEY` ortam değişkeni yoksa özellik kapalıdır (404). Model `BIGLO_CEVIRI_MODEL` ile değiştirilebilir.
- biglo'da `POST` uç noktası `yasal.kabul_gerekli` ile korunur (giriş ve sözleşme onayı). Başka bir projede bu dekoratörü kendi giriş denetiminizle değiştirin.
- `tests/test_ceviri.py`: biglo test düzenine göre yazılmış 7 test. Gemini'ye gidilmez; istek taklit edilir.
- `biglo-entegrasyon.patch`: biglo reposuna uygulanacak tam değişiklik. Modülü, testleri, `biglo_app.py` kaydını, editördeki çeviri penceresini ve `cloud/deploy.ps1 -Ceviri` seçeneğini içerir. biglo'da `git am biglo-entegrasyon.patch` ile uygulanır.

## apify-icerik-cek

- `supabase/functions/apify-crawl/index.ts`: Yalnızca giriş yapmış kullanıcılar çağırabilir. Bir çağrıda en çok 20 sayfa taranır. Token `APIFY_API_TOKEN` gizlisinde kalır:
  ```bash
  npx supabase secrets set APIFY_API_TOKEN=...
  npx supabase functions deploy apify-crawl
  ```
- `src/services/apifyCrawlService.ts` ve `src/components/IcerikCek.tsx`: Supabase istemcisi (`../lib/supabase`) olan bir React projesine eklenir.
