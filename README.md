# jobbridge · Çalışan transfer dosyası

Türkiye'deki işverenlerin işçi taleplerini, gönderen ülkelerin (Endonezya, Filipinler, Kırgızistan, Özbekistan, Türkmenistan…) aday havuzlarıyla buluşturan tek sayfalık web uygulaması.

Uygulamanın tamamı `index.html` içindedir: HTML, CSS, JavaScript ve örnek veriler. Derleme adımı yoktur.

## Neler var

- **Giriş:** önce ülke, sonra kullanıcı adı ve şifre. Türkiye tüm ülkeleri ayrıntısıyla görür; her ülke yalnız kendini görür.
- **Türkiye:** talep sahipleri, talepler, adaylarla eşleştirme (uygunluk yüzdesi), ülke sayfalarını inceleme.
- **Ülkeler:** aday havuzu, aday dosyası ve belgeler, süreç takibi (sözleşmeden işbaşına 9 adım).
- **Kullanıcılar:** kullanıcı ekleme, şifre belirleme ve değiştirme; yalnız CV dolduran aday hesapları.
- **CV ve istenen iş:** kişinin en geniş CV'si, müşterinin istediği iş, ayrıntılı nitelendirme (seviye) formu; seviyeyi `.json` dosyasına indirme ve dosyadan geri yükleme.
- **Belgeler:** çalışma ve oturma izni için gereken belgelerin kontrol listesi; eksikler kırmızı uyarı verir.
- **CV oluştur:** form doldurarak CV hazırlama ve PDF olarak kişinin dosyasına ekleme.
- **Mesajlaşma:** Türkiye ve kayıtlı ülkeler birebir ya da “Tüm ülkeler” grubunda yazışır; dosya eklenebilir, okundu işareti vardır.
- Aydınlık / koyu tema.

## Örnek hesaplar

`turkiye`, `endonezya`, `filipinler`, `kirgizistan`, `ozbekistan`, `turkmenistan` — hepsinin şifresi `Demo2026!`.
Örnek veriler uydurmadır; fotoğraflar temsilidir. **Bu şifreler herkesçe bilinir: sunucuyu kurar kurmaz her hesabın şifresini değiştirin.**

## Üç çalışma biçimi

| Nerede | Kayıt | Giriş |
|---|---|---|
| claude.ai yayını | claude.ai'nin ortak veritabanı ve dosya deposu | görünüm ayrımı |
| `sunucu/server.py` ile (önerilen) | sunucudaki `veri/` klasörü, tüm kullanıcılar canlı ortak | **sunucuda doğrulanır** |
| yalnız `index.html` (statik) | o tarayıcının `localStorage`'ı; dosyalar yenilenince açılamaz | görünüm ayrımı |

CV'yi yapay zekâyla okuma yalnız claude.ai'de çalışır.

## Sunucu (`sunucu/`)

Yalnız Python standart kütüphanesiyle yazılmış küçük bir arka uç (Python 3.10+):

- **Giriş:** şifre tarayıcıda özetlenir, sunucuda `scrypt` ile saklanır ve doğrulanır. Oturum `HttpOnly` çerezde, 12 saat. Bir IP'den 15 dakikada 10 hatalı denemeden sonra giriş durur.
- **Kim neyi görür sunucuda süzülür:** Türkiye her şeyi görür; bir ülke yalnız kendi adaylarını, kullanıcılarını, kendi adaylarının geçtiği talepleri ve süreçleri, kendi sohbetlerini görür; CV hesabı yalnız kendi CV'sini görür. Şifre alanları hiçbir zaman tarayıcıya gönderilmez.
- **Yazma kuralları:** ülkeler yalnız kendi kayıtlarını değiştirebilir; talepleri, talep sahiplerini ve ülkeleri yalnız Türkiye yönetir; mesajlar değiştirilemez, gönderen sunucuda yazılır.
- **Dosyalar:** PDF, JPEG, PNG, WebP; en çok 20 MB; türü dosyanın içeriğinden denetlenir. Dosyayı yalnız giriş yapmış ve o kaydı görebilen kişi açar.
- **Canlı güncelleme:** Server-Sent Events (`/api/akis`).
- Kayıtlar `JB_VERI` klasöründe: `veri.json` (tüm kayıtlar) ve `dosyalar/`. İlk açılışta `sunucu/ornek.json` örnek verileriyle başlar. `JB_TOHUM=bos` verilirse boş başlar ve yalnız bir Türkiye hesabı (`turkiye`) açar; bu hesabın rastgele şifresi bir kez sunucu günlüğüne yazılır (`docker logs jobbridge`).

Yerelde:

```bash
JB_VERI=./veri JB_PORT=8096 python sunucu/server.py
# http://localhost:8096
```

### Docker ile kurulum (sudo gerekmez)

Depo kökündeki `Dockerfile` sayfayı ve sunucuyu tek görüntüde toplar; ek paket kurmaz. Görüntü ilk açılışta boş başlar (`JB_TOHUM=bos`) ve yalnız bir Türkiye hesabı açar; şifresi `docker logs jobbridge` ile görülür.

Elle:

```bash
docker build -t jobbridge .
docker run -d --name jobbridge --restart unless-stopped -p 8095:8080 -v "$HOME/jobbridge/veri:/veri" jobbridge
```

`/veri` klasörü kapsayıcı kullanıcısına (uid 1000) yazılabilir olmalı.

Uzaktaki bir makineye tek komutla:

```bash
./deploy/deploy.sh kullanici@sunucu 8095
```

Betik son commit'ten `dist/jobbridge-<sürüm>.tar.gz` paketini çıkarır, sunucuya `~/jobbridge/paketler/` altına kopyalar, `jobbridge:<sürüm>` görüntüsünü kurar ve kapsayıcıyı yeniler; kayıtlar korunur. Önceki sürüme dönmek için o sürümün görüntüsüyle kapsayıcıyı yeniden çalıştırmak yeter.

`bigsafer-server` üzerinde böyle çalışıyor: kayıtlar `~/jobbridge/veri`, kapı 8095.

### Google Cloud Run

[Google Cloud Shell](https://shell.cloud.google.com)'de depoyu açıp tek komutla kurulur ve güncellenir:

```bash
git clone https://github.com/veralbilgehan/jobbridge && cd jobbridge
./deploy/cloudrun.sh PROJE_KIMLIGI europe-west3
```

Betik şunları yapar:

1. Gerekli API'leri açar.
2. Kayıtlar için `PROJE_KIMLIGI-jobbridge-veri` adlı özel bir Cloud Storage kovası açar ve kapsayıcıya `/veri` olarak bağlar.
3. Görüntüyü Cloud Build ile `Dockerfile`'dan kurar ve `jobbridge` servisini yayınlar.
4. Sonunda yayın adresini ve ilk Türkiye hesabının şifresini yazar.

- **En çok 1 örnek:** Oturumlar ve canlı güncelleme bellekte tutulduğu için servis en çok 1 örnekle çalışır.
- **Hep açık örnek:** Varsayılan olarak bir örnek hep açık kalır, böylece oturumlar düşmez; bunun aylık bir ücreti vardır. Ücreti düşürmek için `JB_MIN=0 ./deploy/cloudrun.sh …` kullanılır; o zaman ziyaretçi yokken örnek kapanır ve açık oturumlar düşer.
- **Eşzamanlı bağlantı:** Her açık sayfa canlı güncelleme için bir bağlantı tuttuğundan örnek başına 1000 bağlantıya izin verilir.
- **`JB_VEKIL=cloudrun`:** Betik bu değişkeni ayarlar. Hatalı giriş sınırı, Cloud Run ön ucunun verdiği istemci IP'sine göre uygulanır ve oturum çerezi `Secure` olur. Bu ayarı Cloud Run dışında kullanmayın, çünkü orada `X-Forwarded-For` uydurulabilir.
- **LibreTranslate:** Cloud Run'da kurulu değildir. Sayfa çevirisi MyMemory'ye düşer.
- **Yedek:** `gcloud storage cp -r gs://PROJE_KIMLIGI-jobbridge-veri ./yedek`

### İnternetten erişim (Cloudflare Tunnel)

Yayın adresi: **https://jobbridge.bigsafer-helpdesk.com**. Sunucuda `~/jobbridge/cloudflared/` altında ayrı bir tünel (`cloudflared-jobbridge` kapsayıcısı) `localhost:8095`'e bağlanır; modemde kapı açılmaz, HTTPS'i Cloudflare sağlar.

```yaml
# ~/jobbridge/cloudflared/config.yml
tunnel: <tünel-kimliği>
credentials-file: /h/.cloudflared/<tünel-kimliği>.json
ingress:
  - hostname: jobbridge.bigsafer-helpdesk.com
    service: http://localhost:8095
  - service: http_status:404
```

Sunucu yalnız aynı makinedeki vekilden gelen `CF-Connecting-IP` / `X-Forwarded-Proto` başlıklarına güvenir: hatalı giriş sınırı ziyaretçi başına uygulanır, HTTPS üzerinden oturum çerezi `Secure` olur. Kişisel veri girilecekse Cloudflare Access ile adresi yalnız izinli e-postalara açmak önerilir.

### Yedek

Tüm veri `~/jobbridge/veri` klasöründedir. Düzenli yedek alın, örneğin:

```bash
tar czf jobbridge-yedek-$(date +%F).tgz -C ~/jobbridge veri
```

### Güvenlik notları

- Sunucunun kendisi HTTP konuşur. İnternete yalnız HTTPS'li bir vekil üzerinden açın: Cloudflare Tunnel (yukarıda) ya da `deploy/nginx-jobbridge.conf`.
- Gerçek kişisel veri (pasaport, kimlik numarası, adres) girmeden önce HTTPS, yedek ve şifre değişikliklerini tamamlayın.

## Sayfa çevirisi (sağ alt köşe)

Sağ alttaki dil seçiciyle sayfa seçilen dile çevrilir; **Orijinal** düğmesi Türkçeye döndürür. Seçilen dil ve açık/kapalı durumu tarayıcıda hatırlanır.

- Yalnız ücretsiz servis kullanılır; ücretli servis yoktur. Asıl motor sunucudaki LibreTranslate'tir (`bash deploy/ceviri-motoru.sh kullanici@sunucu` kurar; diller `tr,en,id,tl,ky,ru,az,ar,de`, `JB_LIBRE_DILLER` ile değişir). Yazılar sunucudan çıkmaz, kota yoktur. Motorun bilmediği dillerde (Özbekçe, Türkmence…) anahtarsız MyMemory denenir. Ücretsiz servisin günlük kotası düşük, kalitesi değişkendir; güvenilir olmayan sonuçlar uygulanmaz, o yazılar Türkçe kalır.
- Sunucu sürümünde çeviri önce `/api/cevir` üzerinden yapılır ve `JB_VERI/ceviri.json` dosyasında önbelleklenir; sunucunun kotası dolarsa tarayıcı ücretsiz servise kendisi sorar.
- Modül: `ceviri/UniversalTranslator.js` (UMD; web, React/Vue, Electron/Tauri, WebView ve eklentilerde kullanılabilir). Değiştirdikten sonra `python ceviri/gom.py` ile `index.html` içine yeniden gömün.
- Gizlilik: yalnız sayfanın kendi kodunda geçen yazılar (düğme, başlık, açıklama) çevrilir. Kayıtlardaki ad, firma, kullanıcı adı ile TC, telefon, IBAN ve e-posta gibi yazılar çeviri servisine gönderilmez.
