# jobbridge · çalışan yerleştirme

Türkiye'deki işverenlerin işçi taleplerini, gönderen ülkelerin (Endonezya, Filipinler, Kırgızistan, Özbekistan, Türkmenistan…) aday havuzlarıyla buluşturan tek sayfalık web uygulaması.

Uygulamanın tamamı `index.html` içindedir: HTML, CSS, JavaScript ve örnek veriler. Derleme adımı yoktur.

## Neler var

- **Giriş:** önce ülke, sonra kullanıcı adı ve şifre. Türkiye tüm ülkeleri ayrıntısıyla görür; her ülke yalnız kendini görür.
- **Türkiye:** talep sahipleri, talepler, adaylarla eşleştirme (uygunluk yüzdesi), ülke sayfalarını inceleme.
- **Ülkeler:** aday havuzu, aday dosyası ve belgeler, süreç takibi (sözleşmeden işbaşına 9 adım).
- **Kullanıcılar:** kullanıcı ekleme, şifre belirleme ve değiştirme; yalnız CV dolduran aday hesapları. Bir ülkenin hesaplarını yalnız o ülkenin ana hesabı ve Türkiye yönetir.
- **CV ve istenen iş:** kişinin en geniş CV'si, müşterinin istediği iş, ayrıntılı nitelendirme (seviye) formu; seviyeyi `.json` dosyasına indirme ve dosyadan geri yükleme.
- **Belgeler:** çalışma ve oturma izni için gereken belgelerin kontrol listesi; eksikler kırmızı uyarı verir.
- **CV oluştur:** form doldurarak CV hazırlama ve PDF olarak kişinin dosyasına ekleme.
- **Mesajlaşma:** Türkiye ve kayıtlı ülkeler birebir ya da “Tüm ülkeler” grubunda yazışır; dosya eklenebilir, okundu işareti vardır.
- **Bitiş uyarıları:** pasaport (180 gün), vize ve çalışma izni (60 gün) bitişine yaklaşınca Türkiye'nin ve ülkenin ilk sayfasında listelenir.
- **Excel'e aktar:** talepler, adaylar ve süreçler `.xlsx` dosyası olarak iner; her hesap yalnız gördüğü kayıtları aktarır.
- **İşlem kaydı** (yalnız Türkiye, sunucu sürümünde): kim, ne zaman, hangi kaydın hangi bilgisini değiştirdi; girişler ve hatalı denemeler. Değerler yazılmaz, 2 yıl saklanır.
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
- **Kim neyi görür sunucuda süzülür:** Türkiye her şeyi görür; bir ülke yalnız kendi adaylarını, kullanıcılarını, kendi adaylarının geçtiği talepleri ve süreçleri, kendi sohbetlerini görür; CV hesabı yalnız kendi CV alanlarını görür ve değiştirir; ofisin notları, değerlendirmesi, pasaport, sağlık ve sabıka bilgisi ona gönderilmez. Şifre alanları hiçbir zaman tarayıcıya gönderilmez.
- **Yazma kuralları:** ülkeler yalnız kendi kayıtlarını değiştirebilir; talepleri, talep sahiplerini ve ülkeleri yalnız Türkiye yönetir; adayı talebe yalnız Türkiye seçer, süreç bu seçimle başlar (ülke seçimi kaldırabilir, iptal ettiği süreci geri alabilir); adayı olan ülke silinemez; mesajlar değiştirilemez, gönderen sunucuda yazılır.
- **İş kuralları (sunucuda):** seçim talebin kişi sayısını aşamaz; bir aday aynı anda tek talepte seçilir; aynı pasaport numarası iki adayda olamaz (boşluk, tire ve harf büyüklüğü fark etmez). Silinen adayın ya da talebin süreçleri ve seçimleri de silinir.
- **Dosyalar:** PDF, JPEG, PNG, WebP; en çok 20 MB; türü dosyanın içeriğinden denetlenir. Dosyayı yalnız giriş yapmış ve o kaydı görebilen kişi açar.
- **Canlı güncelleme:** Server-Sent Events (`/api/akis`).
- **Eşzamanlı düzenleme:** her kaydın sürüm numarası (`_s`) vardır. İki kişi aynı kaydın ayrı alanlarını değiştirirse birleştirilir; aynı alanı değiştirirse ilk kayıt korunur, ikinci kişi uyarılır.
- **Oturumlar:** `JB_VERI/oturumlar.json` içinde yalnız özet olarak durur; sunucu yeniden başlayınca kullanıcılar girişli kalır. Şifre değişince o hesabın diğer oturumları kapanır.
- Kayıtlar `JB_VERI` klasöründe: `veri.db` (SQLite; tüm kayıtlar), `dosyalar/` (yüklenen belgeler) ve `yedekler/`. Önceki sürümün `veri.json` dosyası ilk açılışta kendiliğinden aktarılır ve `veri.json.aktarildi` adıyla saklanır.
- İlk açılışta `sunucu/ornek.json` örnek verileriyle başlar. `JB_TOHUM=bos` (Docker görüntüsünde hep böyledir) verilirse boş başlar ve yalnız bir Türkiye hesabı (`turkiye`) açar; rastgele şifresi bir kez sunucu günlüğüne yazılır (`docker logs jobbridge`).
- **Geçici şifre:** başkasının belirlediği şifreyle giren kişi, kendi şifresini koymadan hiçbir kaydı göremez. `JB_TOHUM=bos` iken örnek şifreyle (`Demo2026!`) kalmış hesaplar da ilk girişte şifre değiştirmeye zorlanır.
- Hatalı giriş sınırı 15 dakikada adres başına 10, hesap başına 50'dir.

Yerelde:

```bash
JB_VERI=./veri JB_PORT=8096 python sunucu/server.py
# http://localhost:8096
```

Testler (gerçek kayıtlara dokunmaz):

```bash
python -m unittest discover -s testler
node --test testler/kopru.test.js testler/ceviri.test.js testler/excel.test.js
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

Betik bu klasördeki dosyaları paketler (git gerekmez; **çalışma klasöründeki hali gider**), sunucuda görüntüyü kurar, çalışan sürümü durdurup `~/jobbridge/veri` klasörünün tam yedeğini `~/jobbridge/yedekler/` altına alır ve yeni sürümü başlatır. Yeni sürüm 30 saniyede sağlıklı yanıt vermezse önceki sürüm, yedekteki kayıtlarla geri gelir. Kurulum sırasında uygulama kısa süre kapalı kalır. `~/jobbridge/yedekler` kendiliğinden temizlenmez; eski yedekleri ara sıra silin.

`bigsafer-server` üzerinde böyle çalışıyor: kayıtlar `~/jobbridge/veri`, kapı 8095.

### Google Cloud Run

[Google Cloud Shell](https://shell.cloud.google.com)'de depoyu açıp tek komutla kurulur ve güncellenir:

```bash
git clone https://github.com/veralbilgehan/jobbridge && cd jobbridge
./deploy/cloudrun.sh PROJE_KIMLIGI europe-west3
```

Betik şunları yapar:

1. Gerekli API'leri açar ve `PROJE_KIMLIGI-jobbridge-veri` adlı özel bir Cloud Storage kovası açar.
2. Görüntüyü Cloud Build ile `cloudrun/Dockerfile`'dan kurar ve `jobbridge` servisini yayınlar.
3. Sonunda yayın adresini ve (ilk kurulumda) Türkiye hesabının şifresini yazar.

Nasıl çalışır:

- **Veritabanı:** SQLite kapsayıcının kendi diskinde (`JB_KAYIT=/yerel/veri.db`) çalışır. Kova bağlantısı dosya kilitlemeyi desteklemediği için veritabanı kovada tutulmaz. [Litestream](https://litestream.io) her değişikliği saniyeler içinde kovadaki `litestream/` klasörüne kopyalar. Kapsayıcı açılırken veritabanı oradan geri yüklenir; kovada kopya varken geri yükleme başarısız olursa kapsayıcı açılmaz, böylece boş kayıtla açılıp eski kaydın üzerine yazmaz.
- **Dosyalar, oturumlar, günlük yedekler:** Kovada durur, kapsayıcıya `/veri` olarak bağlanır. Önceki sürümün `veri.json`'u kovadaysa ilk açılışta veritabanına aktarılır.
- **Tek örnek:** Veritabanına tek kopya yazmalı; servis en çok 1 örnekle çalışır. Varsayılan olarak bu örnek hep açık kalır, bunun aylık bir ücreti vardır. `JB_MIN=0 ./deploy/cloudrun.sh …` ile ziyaretçi yokken kapanır.
- **`JB_VEKIL=cloudrun`:** Hatalı giriş sınırı, Cloud Run ön ucunun `X-Forwarded-For`'a eklediği istemci adresine göre uygulanır ve oturum çerezi `Secure` olur. Bu ayarı Cloud Run dışında kullanmayın.
- **Bilinen sınırlar:** Kapsayıcı aniden çökerse son birkaç saniyelik değişiklik kaybolabilir. Yeni sürüm yayınlanırken eski ve yeni kopya birkaç saniye birlikte çalışır; o arada yapılan bir kayıt kaybolabilir, güncellemeyi az kullanılan saatlerde yapın. LibreTranslate kurulu değildir, sayfa çevirisi MyMemory'ye düşer.
- **Veritabanını indirmek:** `litestream restore -o veri.db gcs://PROJE_KIMLIGI-jobbridge-veri/litestream/veri.db`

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

Sunucu yalnız aynı makinedeki vekilden (yerel adres ya da Docker ağ geçidi) gelen `CF-Connecting-IP` / `X-Forwarded-For` / `X-Forwarded-Proto` başlıklarına güvenir; vekil başka makinedeyse ya da ayrı bir kapsayıcıdan aynı Docker ağıyla bağlanıyorsa adresini `JB_VEKIL` ile verin (`~/jobbridge/ortam` dosyasına `JB_VEKIL=10.0.0.5`): hatalı giriş sınırı ziyaretçi başına uygulanır, HTTPS üzerinden oturum çerezi `Secure` olur. Kişisel veri girilecekse Cloudflare Access ile adresi yalnız izinli e-postalara açmak önerilir.

### Yedek ve geri yükleme

Sunucu açılışta ve günde bir kez `JB_VERI/yedekler/` altına denetlenmiş bir kopya alır; son 30 yedek durur. Silinen belgeler 30 gün `dosyalar/silinen/` altında bekler, yani yedeğe dönünce belgeler de geri gelir.

Bu yedekler **aynı makinededir**; disk bozulursa onlar da gider. Düzenli olarak başka bir makineye indirin (kişisel veri içerir, şifreli diskte saklayın):

```bash
./deploy/yedek-indir.sh kullanici@sunucu yedek/
```

Yedeğe dönmek (şimdiki kayıt silinmez, `yedekler/geri-yuklemeden-once-…` adıyla kenara alınır):

```bash
docker exec jobbridge python /app/sunucu/server.py --yedekler
docker stop jobbridge
docker run --rm -v "$HOME/jobbridge/veri:/veri" jobbridge:latest python /app/sunucu/server.py --geri-yukle veri-20260101-030000.db
docker start jobbridge
```

### Canlıya alacak kişiye not

- Bu sürüm kayıt düzenini değiştirir: ilk açılışta `veri.json`, `veri.db` dosyasına aktarılır. **Kurmadan önce sunucuyu durdurup `/veri` klasörünün tamamını yedekleyin.** `deploy/deploy.sh` bunu kendisi yapar; başka bir yolla kuruyorsanız elle yapın.
- Önceki sürüme dönmek için yalnız görüntüyü değiştirmek yetmez; eski sürüm `veri.db` dosyasını okumaz. `/veri` klasörünü kurulumdan önceki yedekten geri koyun. Kurulumdan sonra girilen kayıtlar bu yedekte yoktur.
- Aynı `/veri` klasörüyle aynı anda tek kapsayıcı çalışmalıdır.
- Kurulumdan sonra bakılacaklar: `/saglik` adresi `{"durum": "ok"}` döner; `docker logs jobbridge` içinde `veri.json aktarıldı: … kayıt` ve `yedek alındı` satırları görünür.

### Canlıya alma listesi

1. Elinizdeki kaydın bir kopyasını indirin: `ssh kullanici@sunucu 'tar czf - -C ~/jobbridge veri' > jobbridge-ilk-yedek.tar.gz`
2. `./deploy/deploy.sh kullanici@sunucu 8095`
3. `turkiye` hesabıyla girin; örnek ya da ilk şifre kullanılıyorsa yenisi istenir.
4. Örnek kayıtları silin ve ülke hesaplarına yeni şifre verin.
5. `yedek-indir.sh` için bir takvim belirleyin ve bir kez geri yüklemeyi deneyin.
6. Aday verisi girmeden önce KVKK aydınlatma ve açık rıza metinlerini hukukçunuza onaylatın; adayın onay tarihi formdaki **KVKK onay tarihi** alanına yazılır.

### Güvenlik notları

- Sunucunun kendisi HTTP konuşur. İnternete yalnız HTTPS'li bir vekil üzerinden açın: Cloudflare Tunnel (yukarıda) ya da `deploy/nginx-jobbridge.conf`.
- Gerçek kişisel veri (pasaport, kimlik numarası, adres) girmeden önce HTTPS, yedek ve şifre değişikliklerini tamamlayın.

## Sayfa çevirisi (sağ alt köşe)

Sağ alttaki dil seçiciyle sayfa seçilen dile çevrilir; **Orijinal** düğmesi Türkçeye döndürür. Seçilen dil ve açık/kapalı durumu tarayıcıda hatırlanır.

- Yalnız ücretsiz servis kullanılır; ücretli servis yoktur. Asıl motor sunucudaki LibreTranslate'tir (`bash deploy/ceviri-motoru.sh kullanici@sunucu` kurar; diller `tr,en,id,tl,ky,ru,az,ar,de`, `JB_LIBRE_DILLER` ile değişir). Yazılar sunucudan çıkmaz, kota yoktur. Motorun bilmediği dillerde (Özbekçe, Türkmence…) anahtarsız MyMemory denenir. Ücretsiz servisin günlük kotası düşük, kalitesi değişkendir; güvenilir olmayan sonuçlar uygulanmaz, o yazılar Türkçe kalır.
- Sunucu sürümünde çeviri önce `/api/cevir` üzerinden yapılır ve `JB_VERI/ceviri.json` dosyasında önbelleklenir; sunucunun kotası dolarsa tarayıcı ücretsiz servise kendisi sorar.
- Modül: `ceviri/UniversalTranslator.js` (UMD; web, React/Vue, Electron/Tauri, WebView ve eklentilerde kullanılabilir). Değiştirdikten sonra `python ceviri/gom.py` ile `index.html` içine yeniden gömün.
- Süreç, vize, belge ve düğme terimleri `ceviri/sozluk.tsv` dosyasındaki çevirilerle gösterilir (`#` = sayı); makine çevirisi yalnız kalan yazılarda kullanılır. Dosyayı değiştirince de `gom.py` çalıştırın.
- Gizlilik: yalnız sayfanın kendi kodunda geçen yazılar (düğme, başlık, açıklama) çevrilir. Kayıtlardaki ad, firma, kullanıcı adı ile TC, telefon, IBAN ve e-posta gibi yazılar çeviri servisine gönderilmez.
