#!/usr/bin/env python3
"""jobbridge sunucusu.

Ortak kayıt, sunucuda doğrulanan giriş, hesaba göre süzülen veri, canlı güncelleme (SSE)
ve dosya deposu. Yalnız Python standart kütüphanesi kullanır.

Ortam değişkenleri:
  JB_VERI  kayıtların ve dosyaların klasörü (varsayılan /veri)
  JB_PORT  dinlenecek kapı (varsayılan 8080)
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlencode, urlparse
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

KOK = os.path.dirname(os.path.abspath(__file__))
SAYFA = os.path.join(KOK, '..', 'index.html')
SHIM = os.path.join(KOK, 'jb-sunucu.js')
CEVIRI_MODUL = os.path.join(KOK, '..', 'ceviri', 'UniversalTranslator.js')
# Çeviri ucunu (/api/cevir) ve modülü (/ceviri.js) kullanabilecek başka siteler (virgülle).
CEVIRI_KOKENLER = {k.strip().rstrip('/') for k in os.environ.get('JB_CEVIRI_KOKENLER', 'https://skillbridge.com.tr,https://www.skillbridge.com.tr').split(',') if k.strip()}
VERI = os.environ.get('JB_VERI', '/veri')
PORT = int(os.environ.get('JB_PORT', '8080'))
# Önündeki vekil: 'yerel' (aynı makinede cloudflared / nginx) ya da 'cloudrun' (Google Cloud Run'ın ön ucu).
# Cloud Run'da istekler Google'ın iç adresinden gelir; istemci IP'si X-Forwarded-For'un son öğesidir.
VEKIL = os.environ.get('JB_VEKIL', 'yerel').strip().lower()
DOSYA_KLASOR = os.path.join(VERI, 'dosyalar')
KAYIT = os.path.join(VERI, 'veri.json')

OTURUM_SURE = 12 * 3600
EN_COK_HATALI = 10           # bir IP için 15 dakikada
HATALI_PENCERE = 15 * 60
GOVDE_SINIR = 3 * 1024 * 1024
DOSYA_SINIR = 20 * 1024 * 1024
COOKIE = 'jb_oturum'

KOLEKSIYON = ['ulkeler', 'adaylar', 'talepler', 'surecler', 'sahipler', 'kullanicilar', 'mesajlar', 'okunma']
ID_RE = re.compile(r'^[A-Za-z0-9_.~-]{1,120}$')
DOSYA_ID_RE = re.compile(r'^[A-Za-z0-9_-]{20,80}$')
KUL_RE = re.compile(r'^[a-z0-9._-]{3,32}$')
OZET_RE = re.compile(r'^[0-9a-f]{64}$')
TURLER = {'application/pdf', 'image/jpeg', 'image/png', 'image/webp'}
GIZLI = ('sifre', 'sifreHash', 'sifreEski')

kilit = threading.RLock()
degisim = threading.Condition(kilit)
surum = 0
S = {k: {} for k in KOLEKSIYON}
DOSYALAR = {}
OTURUMLAR = {}
HATALI = {}

CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
       "font-src 'self' data: https://fonts.gstatic.com https://cdnjs.cloudflare.com; img-src 'self' data: blob:; "
       "connect-src 'self' https://api.mymemory.translated.net; worker-src 'self' blob: https://cdnjs.cloudflare.com; frame-src 'self' blob:; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def simdi_iso():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


# ---------- Şifre ----------
def hashle(ozet):
    tuz = secrets.token_bytes(16)
    h = hashlib.scrypt(ozet.encode(), salt=tuz, n=2 ** 14, r=8, p=1, dklen=32)
    return 'scrypt$' + base64.b64encode(tuz).decode() + '$' + base64.b64encode(h).decode()


def dogrula(ozet, kayit):
    try:
        _, t, h = kayit.split('$')
        bek = hashlib.scrypt(ozet.encode(), salt=base64.b64decode(t), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(bek, base64.b64decode(h))
    except Exception:
        return False


# ---------- Kayıt ----------
def kaydet():
    tmp = KAYIT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({**S, '_dosyalar': DOSYALAR}, f, ensure_ascii=False)
    os.replace(tmp, KAYIT)


def tohumla():
    yol = os.path.join(KOK, 'ornek.json')
    if os.environ.get('JB_TOHUM', 'ornek') != 'bos' and os.path.exists(yol):
        with open(yol, encoding='utf-8') as f:
            d = json.load(f)
        for k in KOLEKSIYON:
            for o in d.get(k, []):
                o = dict(o)
                if k == 'kullanicilar':
                    o['sifreHash'] = hashle(o.pop('sifre'))
                S[k][o['id']] = o
        print('Örnek verilerle başlatıldı. Örnek hesapların şifresi herkesçe biliniyor: hemen değiştirin.', flush=True)
    else:
        sifre = secrets.token_urlsafe(9)
        ozet = hashlib.sha256(f'ctd:turkiye:{sifre}'.encode()).hexdigest()
        S['kullanicilar']['k-turkiye'] = {'id': 'k-turkiye', 'ulke': 'tr', 'kullanici': 'turkiye', 'ad': 'Türkiye ofisi', 'ana': True, 'sifreHash': hashle(ozet)}
        print(f'Boş kayıtla başlatıldı. İlk hesap: ülke Türkiye, kullanıcı adı turkiye, şifre {sifre} (girişten sonra hemen değiştirin)', flush=True)


def yukle():
    os.makedirs(DOSYA_KLASOR, exist_ok=True)
    if os.path.exists(KAYIT):
        with open(KAYIT, encoding='utf-8') as f:
            d = json.load(f)
        for k in KOLEKSIYON:
            S[k] = d.get(k, {})
        DOSYALAR.update(d.get('_dosyalar', {}))
    else:
        tohumla()
        kaydet()


def degisti():
    global surum
    surum += 1
    kaydet()
    degisim.notify_all()


# ---------- Kim, neyi görür ----------
def ana_mi(k):
    return bool(k.get('ana') or k.get('ornek') or k.get('id') == 'k-' + str(k.get('ulke')))


def kendi_adaylar(ben):
    if ben.get('rol') == 'cv':
        return {ben.get('aday')}
    return {a['id'] for a in S['adaylar'].values() if a.get('ulke') == ben['ulke']}


def sohbet_gorur(s, ulke):
    return isinstance(s, str) and (s == 'hepsi' or ulke in s.split('~'))


def temiz(o):
    return {k: v for k, v in o.items() if k not in GIZLI}


def gorunur(col, ben):
    if ben is None:
        if col == 'ulkeler':
            return [{'id': u['id'], 'ad': u.get('ad', ''), 'kod': u.get('kod', '')} for u in S['ulkeler'].values()]
        return []
    tr, cv, ul = ben['ulke'] == 'tr', ben.get('rol') == 'cv', ben['ulke']
    D = S[col].values()
    if col == 'ulkeler':
        return list(D)
    if col == 'kullanicilar':
        if tr:
            L = D
        elif cv:
            L = [ben]
        else:
            L = [k for k in D if k.get('ulke') == ul]
        return [temiz(k) for k in L]
    if col == 'sahipler':
        return list(D) if tr else []
    if tr:
        return list(D)
    if col == 'adaylar':
        A = kendi_adaylar(ben)
        return [a for a in D if a['id'] in A]
    if cv:
        return []
    if col == 'talepler':
        A = kendi_adaylar(ben)
        return [t for t in D if A & set(t.get('secilenler') or [])]
    if col == 'surecler':
        A = kendi_adaylar(ben)
        return [s for s in D if s.get('aday') in A]
    if col == 'mesajlar':
        return [m for m in D if sohbet_gorur(m.get('sohbet'), ul)]
    if col == 'okunma':
        return [o for o in D if sohbet_gorur(o.get('sohbet'), ul)]
    return []


def taraf_var(x):
    return x == 'tr' or x in S['ulkeler']


# ---------- Yazma kuralları ----------
def kullanici_yaz(ben, id_, yeni, eski):
    tr = ben['ulke'] == 'tr'
    sifre = yeni.pop('sifre', None)
    eski_sifre = yeni.pop('sifreEski', None)
    yeni.pop('sifreHash', None)
    if sifre is not None and not (isinstance(sifre, str) and OZET_RE.match(sifre)):
        return 'gecersiz'
    if id_ == ben['id']:
        if sifre:
            if not (isinstance(eski_sifre, str) and dogrula(eski_sifre, ben.get('sifreHash', ''))):
                return 'eski_sifre'
        kayit = dict(eski)
        if isinstance(yeni.get('ad'), str):
            kayit['ad'] = yeni['ad'][:120]
        if sifre:
            kayit['sifreHash'] = hashle(sifre)
        S['kullanicilar'][id_] = kayit
        return None
    if ben.get('rol') == 'cv':
        return 'yetki'
    ul = yeni.get('ulke')
    kul = yeni.get('kullanici')
    if not (isinstance(ul, str) and taraf_var(ul)) or not (isinstance(kul, str) and KUL_RE.match(kul)):
        return 'gecersiz'
    if not tr:
        if ul != ben['ulke'] or (eski and (eski.get('ulke') != ben['ulke'] or ana_mi(eski))):
            return 'yetki'
        yeni.pop('ana', None)
        yeni.pop('ornek', None)
        if yeni.get('id') == 'k-' + ul:
            return 'yetki'
    if any(k['id'] != id_ and k.get('ulke') == ul and k.get('kullanici') == kul for k in S['kullanicilar'].values()):
        return 'ayni'
    if yeni.get('rol') not in (None, 'cv'):
        return 'gecersiz'
    if yeni.get('rol') == 'cv':
        a = S['adaylar'].get(yeni.get('aday'))
        if ul == 'tr' or not a or a.get('ulke') != ul:
            return 'gecersiz'
    if eski and eski.get('kullanici') != kul and not sifre:
        return 'gecersiz'
    if not eski and not sifre:
        return 'gecersiz'
    yeni['sifreHash'] = hashle(sifre) if sifre else eski.get('sifreHash')
    S['kullanicilar'][id_] = yeni
    if sifre and eski:
        for t, o in list(OTURUMLAR.items()):
            if o['kid'] == id_:
                del OTURUMLAR[t]
    return None


def yaz(ben, col, id_, veri):
    if ben is None:
        return 'giris'
    if col not in KOLEKSIYON or not isinstance(id_, str) or not ID_RE.match(id_) or not isinstance(veri, dict):
        return 'gecersiz'
    yeni = {**veri, 'id': id_}
    eski = S[col].get(id_)
    tr, cv, ul = ben['ulke'] == 'tr', ben.get('rol') == 'cv', ben['ulke']
    if col == 'kullanicilar':
        return kullanici_yaz(ben, id_, yeni, eski)
    for g in GIZLI:
        yeni.pop(g, None)
    if cv:
        if col == 'adaylar' and id_ == ben.get('aday') and eski and yeni.get('ulke') == eski.get('ulke'):
            S[col][id_] = yeni
            return None
        return 'yetki'
    if col in ('ulkeler', 'sahipler'):
        if not tr:
            return 'yetki'
        if col == 'ulkeler':
            ad = str(yeni.get('ad') or '').replace('İ', 'i').replace('I', 'ı').strip().lower()
            if not ad or id_ == 'tr':
                return 'gecersiz'
            if any(u['id'] != id_ and str(u.get('ad') or '').replace('İ', 'i').replace('I', 'ı').strip().lower() == ad
                   for u in S['ulkeler'].values()):
                return 'ayni'
    elif col == 'adaylar':
        if not tr and (yeni.get('ulke') != ul or (eski and eski.get('ulke') != ul)):
            return 'yetki'
        if not taraf_var(yeni.get('ulke')) or yeni.get('ulke') == 'tr':
            return 'gecersiz'
    elif col == 'talepler':
        if not tr:
            if not eski:
                return 'yetki'
            a = {k: v for k, v in eski.items() if k != 'secilenler'}
            b = {k: v for k, v in yeni.items() if k != 'secilenler'}
            fark = set(eski.get('secilenler') or []) ^ set(yeni.get('secilenler') or [])
            if a != b or not fark <= kendi_adaylar(ben):
                return 'yetki'
    elif col == 'surecler':
        if not tr:
            A = kendi_adaylar(ben)
            if yeni.get('aday') not in A or (eski and eski.get('aday') not in A):
                return 'yetki'
        if yeni.get('talep') not in S['talepler']:
            return 'gecersiz'
    elif col == 'mesajlar':
        if eski:
            return 'yetki'
        s, kime = yeni.get('sohbet'), yeni.get('kime')
        if s == 'hepsi':
            if kime != 'hepsi':
                return 'gecersiz'
        else:
            p = s.split('~') if isinstance(s, str) else []
            if len(p) != 2 or p != sorted(p) or ul not in p or kime not in p or kime == ul or not taraf_var(kime):
                return 'gecersiz'
        metin = yeni.get('metin')
        if metin is not None and (not isinstance(metin, str) or len(metin) > 4000):
            return 'gecersiz'
        d = yeni.get('dosya')
        if d is not None and not (isinstance(d, dict) and d.get('id') in DOSYALAR):
            return 'gecersiz'
        if not metin and not d:
            return 'gecersiz'
        yeni.update(kimden=ul, kullanici=ben['kullanici'], ad=ben.get('ad') or ben['kullanici'], tarih=simdi_iso())
    elif col == 'okunma':
        if yeni.get('ulke') != ul or not sohbet_gorur(yeni.get('sohbet'), ul) or not isinstance(yeni.get('son'), str):
            return 'yetki'
    S[col][id_] = yeni
    return None


def sil(ben, col, id_):
    if ben is None:
        return 'giris'
    if col not in KOLEKSIYON:
        return 'gecersiz'
    eski = S[col].get(id_)
    if not eski:
        return None
    tr, ul = ben['ulke'] == 'tr', ben['ulke']
    if ben.get('rol') == 'cv' or col in ('mesajlar', 'okunma'):
        return 'yetki'
    if col in ('ulkeler', 'sahipler', 'talepler') and not tr:
        return 'yetki'
    if col == 'adaylar' and not tr and eski.get('ulke') != ul:
        return 'yetki'
    if col == 'surecler' and not tr and eski.get('aday') not in kendi_adaylar(ben):
        return 'yetki'
    if col == 'kullanicilar':
        if id_ == ben['id']:
            return 'yetki'
        if tr:
            if eski.get('ulke') == 'tr' and sum(1 for k in S['kullanicilar'].values() if k.get('ulke') == 'tr') <= 1:
                return 'yetki'
        elif eski.get('ulke') != ul or ana_mi(eski):
            return 'yetki'
        for t, o in list(OTURUMLAR.items()):
            if o['kid'] == id_:
                del OTURUMLAR[t]
    del S[col][id_]
    return None


def dosya_gorur(ben, id_):
    m = DOSYALAR.get(id_)
    if not m or ben is None:
        return False
    if ben['ulke'] == 'tr' or m.get('kid') == ben['id'] or (ben.get('rol') != 'cv' and m.get('ulke') == ben['ulke']):
        return True
    for col in ('adaylar', 'surecler', 'mesajlar'):
        if id_ in json.dumps(gorunur(col, ben), ensure_ascii=False):
            return True
    return False


def tur_dogru(tur, bas):
    return ((tur == 'application/pdf' and bas.startswith(b'%PDF')) or
            (tur == 'image/jpeg' and bas.startswith(b'\xff\xd8\xff')) or
            (tur == 'image/png' and bas.startswith(b'\x89PNG')) or
            (tur == 'image/webp' and bas[:4] == b'RIFF' and bas[8:12] == b'WEBP'))


# ---------- HTTP ----------

# ----- çeviri vekili (/api/cevir) -----
# Sayfadaki yazılar burada ücretsiz çevrilir (ücretli servis yok): JB_LIBRE_URL verilmişse kendi sunucumuzdaki
# LibreTranslate (yazılar dışarı çıkmaz, kota yok), motorun bilmediği dillerde anahtarsız MyMemory.
# Sonuçlar diske önbelleklenir; aynı yazı bir dil için bir kez çevrilir.
CEVIRI_KAYIT = os.path.join(VERI, 'ceviri.json')
CEVIRI = {}
CEVIRI_IP = {}
ceviri_kilit = threading.Lock()
ceviri_kayit_zaman = [0.0]
DIL_RE = re.compile(r'^[a-z]{2,3}(-[A-Za-z]{2,4})?$')
CEVIRI_EN_COK = 60          # bir istekte en çok yazı
CEVIRI_YAZI_SINIR = 500     # bir yazının en çok uzunluğu
CEVIRI_TOPLAM_SINIR = 12000
CEVIRI_IP_SINIR = 240       # bir IP için 10 dakikada istek
CEVIRI_PENCERE = 600


LIBRE_URL = os.environ.get('JB_LIBRE_URL', '').rstrip('/')
LIBRE_DILLER = {'zaman': 0.0, 'kume': set()}


def ceviri_servisi():
    return 'libretranslate' if LIBRE_URL else 'mymemory'


def libre_diller(istenen=None):
    # Motorun yüklediği diller; 10 dakikada bir yenilenir.
    if time.time() - LIBRE_DILLER['zaman'] > (60 if istenen and not istenen <= LIBRE_DILLER['kume'] else 600) or not LIBRE_DILLER['kume']:
        try:
            d = http_json(LIBRE_URL + '/languages', sure=10)
            LIBRE_DILLER['kume'] = {x.get('code') for x in d if isinstance(x, dict)}
        except Exception:
            LIBRE_DILLER['kume'] = set()
        LIBRE_DILLER['zaman'] = time.time()
    return LIBRE_DILLER['kume']


def libre_kod(k):
    return {'zh-CN': 'zh-Hans'}.get(k, k.split('-')[0])


def cevir_libre(metinler, kaynak, hedef):
    d = http_json(LIBRE_URL + '/translate', {'q': metinler, 'source': libre_kod(kaynak), 'target': libre_kod(hedef), 'format': 'text'}, sure=120)
    t = d.get('translatedText')
    return (t if isinstance(t, list) and len(t) == len(metinler) else [None] * len(metinler)), False


def ceviri_yukle():
    try:
        with open(CEVIRI_KAYIT, encoding='utf-8') as f:
            d = json.load(f)
        if isinstance(d, dict):
            CEVIRI.update({k: v for k, v in d.items() if isinstance(v, dict)})
    except (OSError, ValueError):
        pass


def ceviri_kaydet(zorla=False):
    simdi = time.time()
    with ceviri_kilit:
        if not zorla and simdi - ceviri_kayit_zaman[0] < 5:
            return
        ceviri_kayit_zaman[0] = simdi
        veri = json.dumps(CEVIRI, ensure_ascii=False)
    try:
        os.makedirs(VERI, exist_ok=True)
        tmp = CEVIRI_KAYIT + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(veri)
        os.replace(tmp, CEVIRI_KAYIT)
    except OSError:
        pass


def http_json(url, govde=None, basliklar=None, sure=20):
    veri = json.dumps(govde).encode() if govde is not None else None
    b = {'User-Agent': 'jobbridge-ceviri/1.0', 'Accept': 'application/json'}
    if veri is not None:
        b['Content-Type'] = 'application/json'
    b.update(basliklar or {})
    with urllib.request.urlopen(urllib.request.Request(url, data=veri, headers=b), timeout=sure) as r:
        return json.loads(r.read().decode('utf-8'))


def mymemory_sec(d):
    m = d.get('matches') or []
    for x in m:
        if 'machine translation' in str(x.get('reference') or '').lower():
            return x.get('translation')
    for x in m:
        try:
            if float(x.get('quality') or 0) >= 60:
                return x.get('translation')
        except (TypeError, ValueError):
            pass
    return None


MYMEMORY_BEKLE = [0.0]       # 429 / kota sonrası bu zamana kadar MyMemory'ye gidilmez


def cevir_mymemory(metinler, kaynak, hedef):
    kota = [False]
    if time.time() < MYMEMORY_BEKLE[0]:
        return [None] * len(metinler), True

    def bir(m):
        if time.time() < MYMEMORY_BEKLE[0]:
            kota[0] = True
            return None
        try:
            d = http_json('https://api.mymemory.translated.net/get?' + urlencode({'q': m, 'langpair': f'{kaynak}|{hedef}'}), sure=15)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                MYMEMORY_BEKLE[0] = time.time() + 600
                kota[0] = True
            return None
        except Exception:
            return None
        if d.get('quotaFinished'):
            MYMEMORY_BEKLE[0] = time.time() + 3600
            kota[0] = True
            return None
        return mymemory_sec(d) or ''   # '' = servis yanıt verdi ama güvenilir çeviri yok; yeniden sorulmaz

    with ThreadPoolExecutor(max_workers=6) as h:
        sonuc = list(h.map(bir, metinler))
    return sonuc, kota[0]


def cevir(metinler, kaynak, hedef):
    anahtar = f'{kaynak}|{hedef}'
    with ceviri_kilit:
        harita = CEVIRI.setdefault(anahtar, {})
        eksik = list(dict.fromkeys(m for m in metinler if m not in harita))
    kota = False
    if eksik:
        try:
            # Kendi motorumuz bu dili biliyorsa yazılar sunucudan çıkmaz; bilmiyorsa (ör. Özbekçe) ücretsiz MyMemory denenir.
            if LIBRE_URL and {libre_kod(kaynak), libre_kod(hedef)} <= libre_diller({libre_kod(kaynak), libre_kod(hedef)}):
                sonuc, kota = cevir_libre(eksik, kaynak, hedef)
            else:
                sonuc, kota = cevir_mymemory(eksik, kaynak, hedef)
        except Exception as e:
            print(f'çeviri hatası: {type(e).__name__}', flush=True)
            sonuc = [None] * len(eksik)
        with ceviri_kilit:
            for m, c in zip(eksik, sonuc):
                if isinstance(c, str):
                    harita[m] = c.strip()
        ceviri_kaydet()
    with ceviri_kilit:
        return [harita.get(m) for m in metinler], kota

class Isleyici(BaseHTTPRequestHandler):
    server_version = 'jobbridge'
    sys_version = ''
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        pass

    def koken_basliklari(self):
        k = (self.headers.get('Origin') or '').rstrip('/')
        if k and k in CEVIRI_KOKENLER:
            return {'Access-Control-Allow-Origin': k, 'Vary': 'Origin'}
        return {}

    def do_OPTIONS(self):
        yol = urlparse(self.path).path
        ek = self.koken_basliklari()
        if yol != '/api/cevir' or not ek:
            return self.hata(403, 'yetki')
        ek.update({'Access-Control-Allow-Methods': 'POST', 'Access-Control-Allow-Headers': 'Content-Type, X-JB',
                   'Access-Control-Max-Age': '86400'})
        self.gonder(204, b'', 'text/plain', ek)

    def ortak_basliklar(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('X-Frame-Options', 'DENY')

    def gonder(self, kod, govde, tur='application/json; charset=utf-8', ek=None):
        if not isinstance(govde, (bytes, bytearray)):
            govde = json.dumps(govde, ensure_ascii=False).encode()
        self.send_response(kod)
        self.send_header('Content-Type', tur)
        self.send_header('Content-Length', str(len(govde)))
        self.send_header('Cache-Control', 'no-store')
        self.ortak_basliklar()
        for k, v in (ek or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(govde)

    def hata(self, kod, ad):
        self.gonder(kod, {'hata': ad})

    def jeton(self):
        c = SimpleCookie()
        try:
            c.load(self.headers.get('Cookie', ''))
        except Exception:
            return None
        m = c.get(COOKIE)
        return m.value if m else None

    def ben(self, jeton=None):
        j = jeton or self.jeton()
        o = OTURUMLAR.get(j) if j else None
        if not o:
            return None
        if o['bitis'] < time.time():
            OTURUMLAR.pop(j, None)
            return None
        return S['kullanicilar'].get(o['kid'])

    def govde(self, sinir=GOVDE_SINIR):
        n = int(self.headers.get('Content-Length') or 0)
        if n > sinir:
            raise ValueError('buyuk')
        return self.rfile.read(n) if n else b''

    def vekil(self):
        # Yalnız aynı makinedeki ters vekilden (cloudflared, nginx) gelen istekte vekil başlıklarına güvenilir.
        # Cloud Run'a doğrudan erişilemez; her istek Google'ın ön ucundan geçer.
        if VEKIL == 'cloudrun':
            return True
        a = self.client_address[0]
        return a.startswith('127.') or a == '::1' or a.startswith('172.') or a.startswith('192.168.')

    def ip(self):
        if VEKIL == 'cloudrun':
            # Google istemci IP'sini sona ekler; baştaki öğeleri istemci kendisi uydurabilir.
            g = (self.headers.get('X-Forwarded-For') or '').split(',')[-1].strip()
            return g or self.client_address[0]
        if self.vekil():
            g = (self.headers.get('CF-Connecting-IP') or self.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
            if g:
                return g
        return self.client_address[0]

    def cerez(self, deger, sure):
        guvenli = '; Secure' if self.vekil() and self.headers.get('X-Forwarded-Proto', '').lower() == 'https' else ''
        return f'{COOKIE}={deger}; Path=/; Max-Age={sure}; HttpOnly; SameSite=Strict{guvenli}'

    # ----- GET -----
    def do_GET(self):
        yol = urlparse(self.path).path
        if yol in ('/', '/index.html'):
            return self.sayfa()
        if yol == '/ceviri.js':
            with open(CEVIRI_MODUL, 'rb') as f:
                return self.gonder(200, f.read(), 'text/javascript; charset=utf-8',
                                   {'Access-Control-Allow-Origin': '*', 'Cross-Origin-Resource-Policy': 'cross-origin'})
        if yol == '/jb-sunucu.js':
            with open(SHIM, 'rb') as f:
                return self.gonder(200, f.read(), 'text/javascript; charset=utf-8')
        if yol == '/api/ben':
            with kilit:
                b = self.ben()
                return self.gonder(200, b and {'ulke': b['ulke'], 'kullanici': b['kullanici'], 'ad': b.get('ad', ''), 'rol': b.get('rol')})
        if yol == '/api/akis':
            return self.akis()
        if yol.startswith('/_blob/'):
            return self.blob(yol[7:])
        if yol == '/saglik':
            return self.gonder(200, {'durum': 'ok'})
        self.hata(404, 'yok')

    def sayfa(self):
        with open(SAYFA, encoding='utf-8') as f:
            h = f.read()
        h = h.replace('</head>', '<script src="/jb-sunucu.js"></script>\n</head>', 1)
        self.gonder(200, h.encode(), 'text/html; charset=utf-8', {'Content-Security-Policy': CSP})

    def blob(self, id_):
        if not DOSYA_ID_RE.match(id_):
            return self.hata(404, 'yok')
        with kilit:
            ben = self.ben()
            if ben is None:
                return self.hata(401, 'giris')
            if not dosya_gorur(ben, id_):
                return self.hata(404, 'yok')
            m = dict(DOSYALAR[id_])
        try:
            with open(os.path.join(DOSYA_KLASOR, id_), 'rb') as f:
                veri = f.read()
        except OSError:
            return self.hata(404, 'yok')
        self.send_response(200)
        self.send_header('Content-Type', m['tur'])
        self.send_header('Content-Length', str(len(veri)))
        self.send_header('Content-Disposition', "inline; filename*=UTF-8''" + quote(m.get('ad') or 'dosya'))
        self.send_header('Cache-Control', 'private, max-age=3600')
        self.ortak_basliklar()
        self.end_headers()
        self.wfile.write(veri)

    def akis(self):
        jeton = self.jeton()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Accel-Buffering', 'no')
        self.send_header('Connection', 'keep-alive')
        self.ortak_basliklar()
        self.end_headers()
        self.close_connection = True
        son, gorulen, ilk = {}, -1, True
        try:
            while True:
                parcalar = []
                with kilit:
                    while gorulen == surum and not ilk:
                        if not degisim.wait(timeout=20):
                            break
                    yerel = surum
                    ben = self.ben(jeton)
                    for col in KOLEKSIYON:
                        docs = gorunur(col, ben)
                        metin = json.dumps({'col': col, 'docs': docs}, ensure_ascii=False)
                        oz = hashlib.sha1(metin.encode()).hexdigest()
                        if son.get(col) != oz:
                            son[col] = oz
                            parcalar.append('data: ' + metin + '\n\n')
                if ilk:
                    parcalar.append('event: hazir\ndata: {}\n\n')
                    ilk = False
                if not parcalar and yerel == gorulen:
                    parcalar.append(': ping\n\n')
                gorulen = yerel
                self.wfile.write(''.join(parcalar).encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    # ----- POST -----
    def do_POST(self):
        yol = urlparse(self.path).path
        if self.headers.get('X-JB') != '1':
            return self.hata(403, 'yetki')
        try:
            if yol == '/api/dosya':
                return self.dosya_yukle()
            ham = self.govde()
            d = json.loads(ham or b'{}')
            if not isinstance(d, dict):
                raise ValueError
        except ValueError:
            return self.hata(413 if yol == '/api/dosya' else 400, 'gecersiz')
        if yol == '/api/giris':
            return self.giris(d)
        if yol == '/api/cevir':
            return self.cevir(d)
        if yol == '/api/cikis':
            j = self.jeton()
            with kilit:
                OTURUMLAR.pop(j, None)
            return self.gonder(200, {'tamam': True}, ek={'Set-Cookie': self.cerez('', 0)})
        with kilit:
            ben = self.ben()
            if yol == '/api/yaz':
                s = yaz(ben, d.get('col'), d.get('id'), d.get('veri'))
            elif yol == '/api/sil':
                s = sil(ben, d.get('col'), d.get('id'))
            elif yol == '/api/dosya-sil':
                s = self.dosya_sil(ben, d.get('id'))
            else:
                return self.hata(404, 'yok')
            if s:
                return self.hata(401 if s == 'giris' else 403 if s in ('yetki', 'eski_sifre') else 400, s)
            degisti()
        self.gonder(200, {'tamam': True})

    def cevir(self, d):
        ip, now = self.ip(), time.time()
        with ceviri_kilit:
            L = [t for t in CEVIRI_IP.get(ip, []) if now - t < CEVIRI_PENCERE]
            if len(L) >= CEVIRI_IP_SINIR:
                CEVIRI_IP[ip] = L
                return self.hata(429, 'cok_deneme')
            L.append(now)
            CEVIRI_IP[ip] = L
        M, kaynak, hedef = d.get('metinler'), str(d.get('kaynak') or 'tr'), str(d.get('hedef') or '')
        if (not isinstance(M, list) or not M or len(M) > CEVIRI_EN_COK or not DIL_RE.match(kaynak) or not DIL_RE.match(hedef)
                or not all(isinstance(m, str) and 0 < len(m) <= CEVIRI_YAZI_SINIR for m in M)
                or sum(len(m) for m in M) > CEVIRI_TOPLAM_SINIR):
            return self.hata(400, 'gecersiz')
        M = [m.strip() for m in M]
        ek = self.koken_basliklari()
        if kaynak == hedef:
            return self.gonder(200, {'ceviriler': M, 'kota': False}, ek=ek)
        c, kota = cevir(M, kaynak, hedef)
        self.gonder(200, {'ceviriler': c, 'kota': kota, 'servis': ceviri_servisi()}, ek=ek)

    def giris(self, d):
        ip, now = self.ip(), time.time()
        with kilit:
            H = [t for t in HATALI.get(ip, []) if now - t < HATALI_PENCERE]
            HATALI[ip] = H
            if len(H) >= EN_COK_HATALI:
                return self.hata(429, 'cok_deneme')
            ul, kul, oz = d.get('ulke'), str(d.get('kullanici') or '').strip().lower(), d.get('ozet')
            k = next((x for x in S['kullanicilar'].values() if x.get('ulke') == ul and x.get('kullanici') == kul), None)
            ok = bool(k and isinstance(oz, str) and OZET_RE.match(oz) and dogrula(oz, k.get('sifreHash', '')))
            if not ok:
                H.append(now)
        if not ok:
            time.sleep(0.6)
            return self.hata(401, 'giris')
        j = secrets.token_urlsafe(32)
        with kilit:
            OTURUMLAR[j] = {'kid': k['id'], 'bitis': now + OTURUM_SURE}
        self.gonder(200, {'ulke': k['ulke'], 'kullanici': k['kullanici'], 'ad': k.get('ad', ''), 'rol': k.get('rol')},
                    ek={'Set-Cookie': self.cerez(j, OTURUM_SURE)})

    def dosya_yukle(self):
        with kilit:
            ben = self.ben()
        if ben is None:
            return self.hata(401, 'giris')
        tur = (self.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        if tur not in TURLER:
            return self.hata(415, 'unsupported_type')
        try:
            veri = self.govde(DOSYA_SINIR)
        except ValueError:
            return self.hata(413, 'too_large')
        if not veri or not tur_dogru(tur, veri[:16]):
            return self.hata(415, 'unsupported_type')
        id_ = secrets.token_urlsafe(24)
        with open(os.path.join(DOSYA_KLASOR, id_), 'wb') as f:
            f.write(veri)
        ad = unquote(self.headers.get('X-Dosya-Ad') or 'dosya')[:160]
        with kilit:
            DOSYALAR[id_] = {'tur': tur, 'boyut': len(veri), 'ulke': ben['ulke'], 'kid': ben['id'], 'ad': ad, 'tarih': simdi_iso()}
            kaydet()
        self.gonder(200, {'id': id_, 'url': '/_blob/' + id_, 'sizeBytes': len(veri), 'contentType': tur})

    def dosya_sil(self, ben, id_):
        if ben is None:
            return 'giris'
        m = DOSYALAR.get(id_) if isinstance(id_, str) else None
        if not m:
            return None
        if ben['ulke'] != 'tr' and m.get('ulke') != ben['ulke']:
            return 'yetki'
        DOSYALAR.pop(id_, None)
        try:
            os.remove(os.path.join(DOSYA_KLASOR, id_))
        except OSError:
            pass
        return None


def main():
    try:
        import sys
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    yukle()
    ceviri_yukle()
    print(f'çeviri servisi: {ceviri_servisi()}', flush=True)
    sunucu = ThreadingHTTPServer(('0.0.0.0', PORT), Isleyici)
    sunucu.daemon_threads = True
    print(f'jobbridge sunucusu {PORT} kapısında', flush=True)
    sunucu.serve_forever()


if __name__ == '__main__':
    main()
