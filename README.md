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
Örnek veriler uydurmadır; fotoğraflar temsilidir.

## Çalıştırma

Herhangi bir statik dosya sunucusu yeter:

```bash
python -m http.server 8765
# http://localhost:8765
```

## Kayıt nereye gider

- **claude.ai'de yayınlandığında:** ortak veritabanı ve dosya deposu kullanılır; tüm kullanıcılar aynı kayıtları canlı görür.
- **Kendi sunucunuzda (bu paket):** kayıtlar yalnızca o tarayıcının `localStorage`'ında tutulur. Her tarayıcı kendi kopyasını görür; mesajlar ve kayıtlar başka cihazlara gitmez, yüklenen dosyalar sayfa yenilenince açılamaz. CV'yi yapay zekâyla okuma özelliği de yalnız claude.ai'de çalışır.

Birden fazla kişinin aynı veriyle çalışması için ortak bir arka uç (veritabanı + dosya deposu + gerçek oturum yönetimi) gerekir.

## Güvenlik

Giriş ekranı yalnız bir görünüm ayrımıdır; veriler şifreyle korunmaz. Gerçek kişisel veri (pasaport, kimlik, adres) girmeyin.

## Sunucuya kurulum (nginx)

`deploy/` klasörüne bakın: `nginx-jobbridge.conf` mevcut bir `server { }` bloğuna eklenecek konumu, `deploy.sh` dosyayı sunucuya kopyalama adımlarını içerir.
