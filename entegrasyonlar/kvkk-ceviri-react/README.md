# KVKK Korumalı Çeviri (React)

Metni Google Gemini ile seçilen dile çeviren küçük bir React uygulaması.
Hassas kişisel veriler Gemini'ye **gönderilmez**.

## Nasıl korunur?

Çeviriden önce şu değerler tarayıcıda `[[KVKK_n]]` etiketleriyle değiştirilir,
çeviri dönünce gerçek değerler geri yerleştirilir:

- TC kimlik no
- IBAN (TR)
- Kart numarası
- Telefon (05xx / +90)
- E-posta

Gemini bir etiketi kaybederse çeviri gösterilmez, hata verilir.
**Not:** Ad-soyad otomatik maskelenmez.

## Kurulum

```bash
npm install
cp .env.example .env   # VITE_GEMINI_API_KEY değerini doldurun
npm run dev
```

Sunucu için derleme:

```bash
npm run build   # çıktı: dist/
```

`dist/` klasörü herhangi bir statik sunucuya (Nginx, Plesk, Netlify vb.) yüklenebilir.

## Güvenlik notu

`VITE_` ile başlayan değişkenler derlenen JavaScript'e gömülür; Gemini anahtarı
tarayıcıda görülebilir. Canlı kullanımda çağrıyı bir sunucu fonksiyonuna taşıyın
ve anahtara Google Cloud'da HTTP referrer kısıtlaması ekleyin.
