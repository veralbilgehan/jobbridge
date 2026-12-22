#!/usr/bin/env python3
"""jobbridge sunucusu.

Ortak kayıt, sunucuda doğrulanan giriş, hesaba göre süzülen veri, canlı güncelleme (SSE)
ve dosya deposu. Yalnız Python standart kütüphanesi kullanır.

Ortam değişkenleri:
  JB_VERI  kayıtların ve dosyaların klasörü (varsayılan /veri)
  JB_PORT  dinlenecek kapı (varsayılan 8080)
  JB_TOHUM 'bos' ise örnek veri yüklenmez ve herkesçe bilinen örnek şifreler geçici sayılır (canlı kullanım)
  JB_VEKIL başka makinedeki ters vekilin adresi ya da ağı (virgülle); aynı makinedeki vekil kendiliğinden tanınır.
           'cloudrun': Google Cloud Run'ın ön ucu (kapsayıcıya ondan başka yoldan ulaşılamaz)
  JB_KAYIT veritabanı dosyası (varsayılan JB_VERI/veri.db); Cloud Run'da kapsayıcının kendi diskindedir

Komutlar (JB_VERI klasörü üzerinde çalışır):
  python server.py --yedekle                 hemen bir yedek alır (sunucu açıkken de çalışır)
  python server.py --yedekler                yedekleri listeler
  python server.py --geri-yukle <yedek adı>  yedeğe döner (önce sunucuyu durdurun)
"""
import base64
import gzip
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import struct
import sys
import threading
import time
from contextlib import closing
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
DOSYA_KLASOR = os.path.join(VERI, 'dosyalar')
SILINEN_KLASOR = os.path.join(DOSYA_KLASOR, 'silinen')   # silinen dosyalar yedeklerle aynı süre burada bekler
YEDEK_KLASOR = os.path.join(VERI, 'yedekler')
KAYIT = os.environ.get('JB_KAYIT') or os.path.join(VERI, 'veri.db')
ESKI_KAYIT = os.path.join(VERI, 'veri.json')               # önceki sürümlerin kaydı; ilk açılışta veri.db'ye aktarılır
DEMO = os.environ.get('JB_TOHUM', 'ornek') != 'bos'
ORNEK_SIFRE = 'Demo2026!'
YEDEK_ARA = 24 * 3600
YEDEK_GUN = 30
ISLEM_GUN = 730
OTURUM_KAYIT = os.path.join(VERI, 'oturumlar.json')

OTURUM_SURE = 12 * 3600
EN_COK_HATALI = 10           # bir IP için 15 dakikada
EN_COK_HATALI_HESAP = 50     # bir hesap için, adresten bağımsız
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
# Aday CV hesabının kendi kaydında gördüğü ve değiştirdiği alanlar; ofisin notları, belgeleri ve değerlendirmesi dışarıda kalır.
CV_ALANLARI = ('ad', 'soyad', 'dogum', 'cinsiyet', 'uyruk', 'medeni', 'telefon', 'boy', 'kilo', 'meslek', 'deneyim',
               'egitim', 'diller', 'beceriler', 'foto', 'cvForm')
SURUMSUZ = ('mesajlar', 'okunma')   # çakışma denetimi gerekmeyen kayıtlar

kilit = threading.RLock()
degisim = threading.Condition(kilit)
surum = 0
S = {k: {} for k in KOLEKSIYON}
DOSYALAR = {}
OTURUMLAR = {}               # jetonun sha256 özeti -> {'kid', 'bitis'}; jetonun kendisi saklanmaz
HATALI = {}


def docker_gecidi():
    """Kapsayıcıdaysak ağ geçidinin adresi: aynı makinedeki vekilin (cloudflared, nginx) istekleri oradan gelir."""
    if not os.path.exists('/.dockerenv'):
        return None
    try:
        with open('/proc/net/route', encoding='ascii') as f:
            for satir in f.readlines()[1:]:
                p = satir.split()
                if p[1] == '00000000' and int(p[3], 16) & 2:
                    return socket.inet_ntoa(struct.pack('<L', int(p[2], 16)))
    except (OSError, ValueError, IndexError):
        pass
    return None


VEKIL_AYAR = [a.strip() for a in os.environ.get('JB_VEKIL', '').split(',') if a.strip()]
# Cloud Run'da her istek Google'ın ön ucundan gelir; istemcinin adresi X-Forwarded-For'un son öğesidir.
CLOUDRUN = 'cloudrun' in [a.lower() for a in VEKIL_AYAR]


def vekil_aglari():
    if CLOUDRUN:
        return [ipaddress.ip_network('0.0.0.0/0'), ipaddress.ip_network('::/0')]
    L = ['127.0.0.0/8', '::1/128', docker_gecidi(), *VEKIL_AYAR]
    return [ipaddress.ip_network(a, strict=False) for a in L if a]


VEKILLER = vekil_aglari()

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


def ornek_ozet(k):
    return hashlib.sha256(f"ctd:{k.get('kullanici')}:{ORNEK_SIFRE}".encode()).hexdigest()


def dogrula(ozet, kayit):
    try:
        _, t, h = kayit.split('$')
        bek = hashlib.scrypt(ozet.encode(), salt=base64.b64decode(t), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(bek, base64.b64decode(h))
    except Exception:
        return False


# ---------- Kayıt ----------
# Kayıtlar bellekte durur, değişenler tek işlemde veri.db'ye yazılır. damgala(), kaydı hem diske yazılacaklara
# ekler hem de açık ekranlara gönderilecek değişiklik olarak işaretler.
VT = None
KIRLI = set()
DAMGA = {}
damga_no = 0


def vt_ac(yol=None):
    c = sqlite3.connect(yol or KAYIT, check_same_thread=False, isolation_level=None, timeout=20)
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('PRAGMA synchronous=FULL')
    c.execute('CREATE TABLE IF NOT EXISTS kayit (col TEXT NOT NULL, id TEXT NOT NULL, veri TEXT NOT NULL, PRIMARY KEY (col, id))')
    c.execute('CREATE TABLE IF NOT EXISTS islem (no INTEGER PRIMARY KEY AUTOINCREMENT, zaman TEXT NOT NULL, kid TEXT, kul TEXT, '
              'ulke TEXT, eylem TEXT NOT NULL, col TEXT, id TEXT, alanlar TEXT, ip TEXT)')
    return c


def damgala(col, id_):
    global damga_no
    damga_no += 1
    DAMGA[(col, id_)] = damga_no
    KIRLI.add((col, id_))


def kaydet():
    if not KIRLI:
        return
    try:
        VT.execute('BEGIN IMMEDIATE')
        for col, id_ in KIRLI:
            o = (DOSYALAR if col == '_dosyalar' else S[col]).get(id_)
            if o is None:
                VT.execute('DELETE FROM kayit WHERE col=? AND id=?', (col, id_))
            else:
                VT.execute('INSERT INTO kayit VALUES (?,?,?) ON CONFLICT (col, id) DO UPDATE SET veri=excluded.veri',
                           (col, id_, json.dumps(o, ensure_ascii=False)))
        VT.execute('COMMIT')
        KIRLI.clear()
    except sqlite3.Error as e:
        # Diske yazılamayan değişiklik kaydedilmiş gibi görünmesin: son sağlam duruma dönülür.
        print(f'KAYIT YAZILAMADI: {e}', flush=True)
        try:
            VT.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        L = list(KIRLI)
        KIRLI.clear()
        bellege_al()
        for k in L:
            damgala(*k)
        KIRLI.clear()
        raise


def bellege_al():
    for k in KOLEKSIYON:
        S[k] = {}
    DOSYALAR.clear()
    for col, id_, veri in VT.execute('SELECT col, id, veri FROM kayit ORDER BY rowid'):
        if col == '_dosyalar':
            DOSYALAR[id_] = json.loads(veri)
        elif col in S:
            S[col][id_] = json.loads(veri)


# ---------- İşlem kaydı: kim, ne zaman, neyi değiştirdi (değerler yazılmaz) ----------
def islem(ben, eylem, col=None, id_=None, alanlar=None, ip=None, kul=None):
    try:
        VT.execute('INSERT INTO islem (zaman, kid, kul, ulke, eylem, col, id, alanlar, ip) VALUES (?,?,?,?,?,?,?,?,?)',
                   (simdi_iso(), (ben or {}).get('id'), kul or (ben or {}).get('kullanici'), (ben or {}).get('ulke'), eylem, col, id_,
                    ', '.join(alanlar or [])[:400] or None, ip))
    except sqlite3.Error as e:
        print(f'işlem kaydı yazılamadı: {e}', flush=True)


def islem_listesi(once=None):
    R = VT.execute('SELECT no, zaman, kid, kul, ulke, eylem, col, id, alanlar, ip FROM islem WHERE no < ? ORDER BY no DESC LIMIT 200',
                   (once or 2 ** 62,)).fetchall()
    L = []
    for r in R:
        o = dict(zip(('no', 'zaman', 'kid', 'kul', 'ulke', 'eylem', 'col', 'id', 'alanlar', 'ip'), r))
        k = S.get(o['col'], {}).get(o['id']) if o['col'] in S else None
        if k:
            if o['col'] == 'surecler':
                k = S['adaylar'].get(k.get('aday')) or {}
            # Ad okunurken bulunur: silinen kişinin adı işlem kaydında kalmaz.
            o['ad'] = ' '.join(str(k[x]) for x in ('ad', 'soyad') if k.get(x)) or str(k.get('firma') or k.get('kullanici') or '')
        L.append(o)
    return L


# ---------- Yedek ----------
def yedek_listesi():
    try:
        return sorted(f for f in os.listdir(YEDEK_KLASOR) if re.match(r'^veri-\d{8}-\d{6}\.db$', f))
    except FileNotFoundError:
        return []


def yedekle():
    """Tutarlı bir kopya alır, açılıp okunduğunu sınar, eskileri siler."""
    os.makedirs(YEDEK_KLASOR, exist_ok=True)
    ad = 'veri-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S') + '.db'
    yol = os.path.join(YEDEK_KLASOR, ad)
    # Kopya önce veritabanının yanında hazırlanır, sonra yedek klasörüne bir seferde yazılır: yedek klasörü
    # Cloud Storage bağlantısı olabilir ve SQLite'ın dağınık yazmalarını (günlük dosyası) kaldırmaz.
    hazir = KAYIT + '.yedek-tmp'
    try:
        with closing(sqlite3.connect(KAYIT, timeout=20)) as k, closing(sqlite3.connect(hazir)) as h:
            k.backup(h)
            h.execute('PRAGMA journal_mode=DELETE')
            if h.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise sqlite3.DatabaseError('yedek bozuk')
            n = h.execute('SELECT COUNT(*) FROM kayit').fetchone()[0]
        shutil.copyfile(hazir, yol + '.tmp')
    finally:
        for son in ('', '-journal'):
            try:
                os.remove(hazir + son)
            except FileNotFoundError:
                pass
    os.replace(yol + '.tmp', yol)
    for f in yedek_listesi()[:-YEDEK_GUN]:
        os.remove(os.path.join(YEDEK_KLASOR, f))
    return ad, n


def geri_yukle(ad):
    if ad not in yedek_listesi():
        raise SystemExit(f'Yedek bulunamadı: {ad}\nVar olanlar:\n' + '\n'.join(yedek_listesi()))
    yol = os.path.join(YEDEK_KLASOR, ad)
    with closing(sqlite3.connect(yol)) as y:
        if y.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise SystemExit('Bu yedek bozuk; başka bir yedek seçin.')
        n = y.execute('SELECT COUNT(*) FROM kayit').fetchone()[0]
    if os.path.exists(KAYIT):
        # Şimdiki kayıt silinmez, kenara alınır.
        damga = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
        for son in ('', '-wal', '-shm'):
            if os.path.exists(KAYIT + son):
                shutil.move(KAYIT + son, os.path.join(YEDEK_KLASOR, f'geri-yuklemeden-once-{damga}.db{son}'))
    shutil.copyfile(yol, KAYIT)
    try:
        os.remove(OTURUM_KAYIT)
    except FileNotFoundError:
        pass
    return n


def bakim():
    """Arka planda: günde bir yedek, süresi dolan silinmiş dosyaların ve eski işlem kayıtlarının temizliği."""
    while True:
        try:
            L = yedek_listesi()
            if not L or time.time() - os.path.getmtime(os.path.join(YEDEK_KLASOR, L[-1])) > YEDEK_ARA:
                ad, n = yedekle()
                print(f'yedek alındı: {ad} ({n} kayıt)', flush=True)
            sinir = time.time() - YEDEK_GUN * 86400
            for f in os.listdir(SILINEN_KLASOR):
                yol = os.path.join(SILINEN_KLASOR, f)
                if os.path.getmtime(yol) < sinir:
                    os.remove(yol)
            eski = datetime.fromtimestamp(time.time() - ISLEM_GUN * 86400, timezone.utc).isoformat()
            with kilit:
                VT.execute('DELETE FROM islem WHERE zaman < ?', (eski,))
        except (OSError, sqlite3.Error) as e:
            print(f'YEDEK ALINAMADI: {type(e).__name__}: {e}', flush=True)
        time.sleep(1800)


def jeton_ozet(jeton):
    return hashlib.sha256(jeton.encode()).hexdigest()


def oturum_kaydet():
    simdi = time.time()
    for t in [t for t, o in OTURUMLAR.items() if o['bitis'] < simdi]:
        del OTURUMLAR[t]
    tmp = OTURUM_KAYIT + '.tmp'
    try:
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
            json.dump(OTURUMLAR, f)
        os.replace(tmp, OTURUM_KAYIT)
    except OSError as e:
        print(f'oturumlar yazılamadı: {type(e).__name__}', flush=True)


def oturum_yukle():
    try:
        with open(OTURUM_KAYIT, encoding='utf-8') as f:
            d = json.load(f)
        simdi = time.time()
        OTURUMLAR.update({t: {'kid': o['kid'], 'bitis': o['bitis']} for t, o in d.items() if o['bitis'] > simdi})
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f'oturumlar okunamadı, herkes yeniden girecek: {type(e).__name__}', flush=True)


def oturum_kapat(kid, haric=None):
    """Bir kullanıcının oturumlarını kapatır; haric verilirse o oturum açık kalır."""
    L = [t for t, o in OTURUMLAR.items() if o['kid'] == kid and t != haric]
    for t in L:
        del OTURUMLAR[t]
    if L:
        oturum_kaydet()


def tohumla():
    yol = os.path.join(KOK, 'ornek.json')
    if DEMO and os.path.exists(yol):
        with open(yol, encoding='utf-8') as f:
            d = json.load(f)
        for k in KOLEKSIYON:
            for o in d.get(k, []):
                o = dict(o)
                if k == 'kullanicilar':
                    o['sifreHash'] = hashle(o.pop('sifre'))
                S[k][o['id']] = o
                damgala(k, o['id'])
        print('Örnek verilerle başlatıldı. Örnek hesapların şifresi herkesçe biliniyor: hemen değiştirin.', flush=True)
    else:
        sifre = secrets.token_urlsafe(9)
        ozet = hashlib.sha256(f'ctd:turkiye:{sifre}'.encode()).hexdigest()
        S['kullanicilar']['k-turkiye'] = {'id': 'k-turkiye', 'ulke': 'tr', 'kullanici': 'turkiye', 'ad': 'Türkiye ofisi', 'ana': True, 'gecici': True, 'sifreHash': hashle(ozet)}
        damgala('kullanicilar', 'k-turkiye')
        print(f'Boş kayıtla başlatıldı. İlk hesap: ülke Türkiye, kullanıcı adı turkiye, şifre {sifre} (ilk girişte yenisi istenir)', flush=True)


def yukle():
    global VT
    os.makedirs(SILINEN_KLASOR, exist_ok=True)
    VT = vt_ac()
    bellege_al()
    if not any(S.values()):
        if os.path.exists(ESKI_KAYIT):
            with open(ESKI_KAYIT, encoding='utf-8') as f:
                d = json.load(f)
            for k in KOLEKSIYON:
                S[k] = d.get(k, {})
            DOSYALAR.update(d.get('_dosyalar', {}))
            for k in KOLEKSIYON:
                for id_ in S[k]:
                    damgala(k, id_)
            for id_ in DOSYALAR:
                damgala('_dosyalar', id_)
            kaydet()
            os.replace(ESKI_KAYIT, ESKI_KAYIT + '.aktarildi')
            print(f"veri.json aktarıldı: {sum(len(S[k]) for k in KOLEKSIYON)} kayıt, {len(DOSYALAR)} dosya", flush=True)
        else:
            tohumla()
            kaydet()
    # Yedeğe dönüldüyse, yedekte olup sonradan silinmiş dosyalar geri konur.
    for id_ in DOSYALAR:
        a, b = os.path.join(SILINEN_KLASOR, id_), os.path.join(DOSYA_KLASOR, id_)
        if not os.path.exists(b) and os.path.exists(a):
            os.replace(a, b)


def degisti():
    global surum
    kaydet()
    surum += 1
    degisim.notify_all()


# ---------- Kim, neyi görür ----------
def ana_mi(k):
    return bool(k.get('ana') or k.get('ornek') or k.get('id') == 'k-' + str(k.get('ulke')))


def kendi_adaylar(ben):
    if ben.get('rol') == 'cv':
        return {ben.get('aday')}
    return {a['id'] for a in S['adaylar'].values() if a.get('ulke') == ben['ulke']}


def cv_gorunumu(a):
    g = {k: a[k] for k in ('id', 'ulke', '_s', *CV_ALANLARI) if k in a}
    cv = (a.get('belgeler') or {}).get('cv')
    g['belgeler'] = {'cv': cv} if cv else {}
    return g


def belge_id(b):
    return b.get('id') if isinstance(b, dict) else None


def sohbet_gorur(s, ulke):
    return isinstance(s, str) and (s == 'hepsi' or ulke in s.split('~'))


def temiz(o):
    return {k: v for k, v in o.items() if k not in GIZLI}


def gorunur(col, ben):
    if ben is not None and ben.get('gecici') and col == 'kullanicilar':
        return [temiz(ben)]
    if ben is None or ben.get('gecici'):     # geçici şifreyle giren, yenisini belirleyene kadar kayıt görmez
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
        elif cv or not ana_mi(ben):      # ülkenin hesaplarını yalnız ana hesap yönetir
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
        return [cv_gorunumu(a) if cv else a for a in D if a['id'] in A]
    if cv:
        return []
    if col == 'talepler':
        A = kendi_adaylar(ben)
        # İptal edilen süreç ülkenin geçmişinde kalır; talebi de görünmezse kayıt ekrandan düşer.
        surecte = {s.get('talep') for s in S['surecler'].values() if s.get('aday') in A}
        return [t for t in D if t['id'] in surecte or A & set(t.get('secilenler') or [])]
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
def kullanici_yaz(ben, id_, yeni, eski, oturum=None):
    tr = ben['ulke'] == 'tr'
    sifre = yeni.pop('sifre', None)
    eski_sifre = yeni.pop('sifreEski', None)
    yeni.pop('sifreHash', None)
    yeni.pop('gecici', None)
    if sifre is not None and not (isinstance(sifre, str) and OZET_RE.match(sifre)):
        return 'gecersiz'
    if id_ == ben['id']:
        if sifre:
            if not (isinstance(eski_sifre, str) and dogrula(eski_sifre, ben.get('sifreHash', ''))):
                return 'eski_sifre'
            if sifre == eski_sifre or sifre == ornek_ozet(ben):
                return 'ayni_sifre'
        kayit = dict(eski)
        if isinstance(yeni.get('ad'), str):
            kayit['ad'] = yeni['ad'][:120]
        if sifre:
            kayit['sifreHash'] = hashle(sifre)
            kayit.pop('gecici', None)
        S['kullanicilar'][id_] = kayit
        if sifre:
            oturum_kapat(id_, haric=oturum)
        return None
    if ben.get('rol') == 'cv' or not (tr or ana_mi(ben)):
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
    if sifre or eski.get('gecici'):
        yeni['gecici'] = True      # şifreyi başkası belirledi: kişi ilk girişte kendi şifresini koyar
    S['kullanicilar'][id_] = yeni
    if sifre and eski:
        oturum_kapat(id_)
    return None


def pasaport_no(a):
    return re.sub(r'[\W_]', '', str((a or {}).get('pasaport') or '')).upper()


def secim_hatasi(id_, yeni, eski):
    """Talebin seçim kuralları. Eskiden kalan aykırı kayıtlar, durum kötüleşmedikçe düzenlenebilir."""
    L, onceki = yeni.get('secilenler') or [], (eski or {}).get('secilenler') or []
    if not isinstance(L, list) or not all(isinstance(x, str) for x in L) or len(set(L)) != len(L):
        return 'gecersiz'

    def adet(t):
        try:
            return int(float((t or {}).get('adet') or 0)) or float('inf')
        except (TypeError, ValueError, OverflowError):
            return float('inf')
    eklenen = set(L) - set(onceki)
    if not eklenen <= S['adaylar'].keys():
        return 'gecersiz'
    if any(eklenen & set(t.get('secilenler') or []) for t in S['talepler'].values() if t['id'] != id_):
        return 'secili'
    if len(L) > adet(yeni) and (eklenen or adet(yeni) < adet(eski)):
        return 'kontenjan'
    return None


def surum_no(o):
    s = (o or {}).get('_s')
    return s if isinstance(s, int) and not isinstance(s, bool) else 0


def yaz(ben, col, id_, veri, oturum=None):
    """Kaydı yazar. Her kaydın sürümü (_s) vardır; eski bir kopyanın üstüne yazılmaz, 'cakisma' döner."""
    if ben is None:
        return 'giris'
    if col not in KOLEKSIYON or not isinstance(id_, str) or not ID_RE.match(id_) or not isinstance(veri, dict):
        return 'gecersiz'
    gelen, eski = surum_no(veri), S[col].get(id_)
    kendi_hesabi = col == 'kullanicilar' and id_ == ben['id']   # yalnız gelen alanlar işlenir, ezme olmaz
    if col not in SURUMSUZ and not kendi_hesabi:
        if eski is None and gelen:
            return 'silinmis'
        # Kişinin göremediği kayıtta çakışma bildirilmez; yetki kuralı yanıtlar.
        if eski is not None and gelen != surum_no(eski) and any(o['id'] == id_ for o in gorunur(col, ben)):
            return 'cakisma'
    if ben.get('gecici') and not kendi_hesabi:
        return 'sifre_degistir'
    onceki = surum_no(eski)
    s = kural_yaz(ben, col, id_, {k: v for k, v in veri.items() if k != '_s'}, oturum)
    if s is None and col not in SURUMSUZ:
        S[col][id_]['_s'] = onceki + 1
    if s is None:
        damgala(col, id_)
    return s


def kural_yaz(ben, col, id_, veri, oturum=None):
    if ben is None:
        return 'giris'
    if col not in KOLEKSIYON or not isinstance(id_, str) or not ID_RE.match(id_) or not isinstance(veri, dict):
        return 'gecersiz'
    yeni = {**veri, 'id': id_}
    eski = S[col].get(id_)
    tr, cv, ul = ben['ulke'] == 'tr', ben.get('rol') == 'cv', ben['ulke']
    if col == 'kullanicilar':
        return kullanici_yaz(ben, id_, yeni, eski, oturum)
    for g in GIZLI:
        yeni.pop(g, None)
    if col == 'adaylar':
        p = pasaport_no(yeni)
        # Kural yetkiden sonra uygulanır: yetkisiz kişi bu yolla pasaport sorgulayamaz.
        ayni_pasaport = bool(p) and p != pasaport_no(eski) and any(
            a['id'] != id_ and pasaport_no(a) == p for a in S['adaylar'].values())
    if cv:
        if col == 'adaylar' and id_ == ben.get('aday') and eski and yeni.get('ulke') == eski.get('ulke'):
            kayit = {**eski, **{k: yeni[k] for k in CV_ALANLARI if k in yeni}}
            onceki = (eski.get('belgeler') or {}).get('cv')
            belge = (yeni.get('belgeler') or {}).get('cv') if isinstance(yeni.get('belgeler'), dict) else None
            if belge and belge != onceki:
                if (DOSYALAR.get(belge_id(belge)) or {}).get('kid') != ben['id']:
                    return 'gecersiz'          # yalnız kendi yüklediği dosyayı CV yapabilir
                kayit['belgeler'] = {**(eski.get('belgeler') or {}), 'cv': belge}
            S[col][id_] = kayit
            f = belge_id(onceki)
            if f and kayit.get('belgeler') != eski.get('belgeler') and f in DOSYALAR and f not in json.dumps(
                    [S['adaylar'], S['surecler'], S['mesajlar']], ensure_ascii=False):
                dosya_at(f)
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
        if ayni_pasaport:
            return 'pasaport'
    elif col == 'talepler':
        if not tr:
            if not eski:
                return 'yetki'
            a = {k: v for k, v in eski.items() if k not in ('secilenler', '_s')}
            b = {k: v for k, v in yeni.items() if k != 'secilenler'}
            fark = set(eski.get('secilenler') or []) ^ set(yeni.get('secilenler') or [])
            if a != b or not fark <= kendi_adaylar(ben):
                return 'yetki'
            # Adayı Türkiye seçer. Ülke seçimi kaldırabilir, yalnız kendi iptal ettiği süreci geri alırken yeniden ekler.
            iptal = {s.get('aday') for s in S['surecler'].values() if s.get('talep') == id_ and s.get('iptal')}
            if not set(yeni.get('secilenler') or []) - set(eski.get('secilenler') or []) <= iptal:
                return 'yetki'
        h = secim_hatasi(id_, yeni, eski)
        if h:
            return h
    elif col == 'surecler':
        if not tr:
            A = kendi_adaylar(ben)
            if yeni.get('aday') not in A or (eski and (eski.get('aday') != yeni['aday'] or eski.get('talep') != yeni.get('talep'))):
                return 'yetki'
            if not eski and yeni['aday'] not in ((S['talepler'].get(yeni.get('talep')) or {}).get('secilenler') or []):
                return 'yetki'      # süreç, Türkiye'nin seçimiyle başlar
        if yeni.get('talep') not in S['talepler'] or yeni.get('aday') not in S['adaylar']:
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
    if ben.get('gecici'):
        return 'sifre_degistir'
    if col not in KOLEKSIYON or not isinstance(id_, str):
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
    if col == 'ulkeler' and any(a.get('ulke') == id_ for a in S['adaylar'].values()):
        return 'dolu'
    if col == 'kullanicilar':
        if id_ == ben['id']:
            return 'yetki'
        if tr:
            if eski.get('ulke') == 'tr' and sum(1 for k in S['kullanicilar'].values() if k.get('ulke') == 'tr') <= 1:
                return 'yetki'
        elif not ana_mi(ben) or eski.get('ulke') != ul or ana_mi(eski):
            return 'yetki'
        oturum_kapat(id_)
    del S[col][id_]
    damgala(col, id_)
    if col in ('ulkeler', 'adaylar'):
        # Silinen ülkenin hesapları ve silinen adayın CV hesabı açık kalmaz.
        for x in [x for x, k in S['kullanicilar'].items() if (k.get('ulke') if col == 'ulkeler' else k.get('rol') == 'cv' and k.get('aday')) == id_]:
            del S['kullanicilar'][x]
            damgala('kullanicilar', x)
            oturum_kapat(x)
    gidenler = [eski]
    if col in ('adaylar', 'talepler'):
        # Silinen adayın ya da talebin süreçleri ve seçimleri ortada kalmasın.
        alan = 'aday' if col == 'adaylar' else 'talep'
        for x in [x for x, s in S['surecler'].items() if s.get(alan) == id_]:
            gidenler.append(S['surecler'].pop(x))
            damgala('surecler', x)
    if col == 'adaylar':
        for t in S['talepler'].values():
            if id_ in (t.get('secilenler') or []):
                t['secilenler'] = [x for x in t['secilenler'] if x != id_]
                t['_s'] = surum_no(t) + 1
                damgala('talepler', t['id'])
    if col in ('adaylar', 'talepler', 'surecler'):
        # Silinen kaydın belgeleri de gider; başka bir kayıtta geçen dosyaya dokunulmaz.
        metin = json.dumps(gidenler, ensure_ascii=False)
        F = [f for f in DOSYALAR if f in metin]
        if F:
            kalan = json.dumps([S['adaylar'], S['surecler'], S['mesajlar']], ensure_ascii=False)
            for f in F:
                if f not in kalan:
                    dosya_at(f)
    return None


def dosya_at(id_):
    """Dosyayı hemen erişilmez yapar; kendisi yedek süresi boyunca 'silinen' klasöründe bekler."""
    DOSYALAR.pop(id_, None)
    damgala('_dosyalar', id_)
    try:
        yol = os.path.join(SILINEN_KLASOR, id_)
        os.replace(os.path.join(DOSYA_KLASOR, id_), yol)
        os.utime(yol)
    except OSError:
        pass


def dosya_gorur(ben, id_):
    m = DOSYALAR.get(id_)
    if not m or ben is None or ben.get('gecici'):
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
    timeout = 65                 # yarım kalan bağlantılar sunucuyu tutmasın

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
        self.send_header('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        if self.https():
            self.send_header('Strict-Transport-Security', 'max-age=15552000')

    def gonder(self, kod, govde, tur='application/json; charset=utf-8', ek=None):
        if not isinstance(govde, (bytes, bytearray)):
            govde = json.dumps(govde, ensure_ascii=False).encode()
        ek = dict(ek or {})
        if len(govde) > 1400 and 'gzip' in (self.headers.get('Accept-Encoding') or ''):
            govde = gzip.compress(govde, 6)
            ek['Content-Encoding'] = 'gzip'
        self.send_response(kod)
        self.send_header('Content-Type', tur)
        self.send_header('Content-Length', str(len(govde)))
        self.send_header('Cache-Control', 'no-store')
        self.ortak_basliklar()
        for k, v in ek.items():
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
        t = jeton_ozet(j) if j else None
        o = OTURUMLAR.get(t) if t else None
        if not o:
            return None
        if o['bitis'] < time.time():
            OTURUMLAR.pop(t, None)
            return None
        return S['kullanicilar'].get(o['kid'])

    def govde(self, sinir=GOVDE_SINIR):
        n = int(self.headers.get('Content-Length') or 0)
        if n > sinir:
            raise ValueError('buyuk')
        return self.rfile.read(n) if n else b''

    def vekil(self):
        # Yalnız bilinen ters vekilden gelen istekte vekil başlıklarına güvenilir; yoksa herkes adresini uydurabilir.
        a = ipaddress.ip_address(self.client_address[0])
        return any(a in ag for ag in VEKILLER)

    def ip(self):
        if self.vekil():
            # X-Forwarded-For'un son adresini vekil ekler; öncekileri ziyaretçi uydurabilir.
            # Cloud Run'da Cloudflare yoktur; CF-Connecting-IP'yi ziyaretçi uydurabilir.
            cf = None if CLOUDRUN else self.headers.get('CF-Connecting-IP')
            g = cf or (self.headers.get('X-Forwarded-For') or '').split(',')[-1]
            try:
                return str(ipaddress.ip_address(g.strip()))
            except ValueError:
                pass
        return self.client_address[0]

    def https(self):
        return self.vekil() and self.headers.get('X-Forwarded-Proto', '').lower() == 'https'

    def cerez(self, deger, sure):
        guvenli = '; Secure' if self.https() else ''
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
        if yol == '/api/islemler':
            with kilit:
                b = self.ben()
                if b is None:
                    return self.hata(401, 'giris')
                if b['ulke'] != 'tr' or b.get('gecici'):
                    return self.hata(403, 'yetki')
                m = re.search(r'(?:^|&)once=(\d{1,15})(?:&|$)', urlparse(self.path).query)
                L = islem_listesi(int(m[1]) if m else None)
            return self.gonder(200, {'islemler': L})
        if yol == '/api/akis':
            return self.akis()
        if yol.startswith('/_blob/'):
            return self.blob(yol[7:])
        if yol == '/saglik':
            try:
                with kilit:
                    VT.execute('SELECT 1 FROM kayit LIMIT 1').fetchone()
            except sqlite3.Error:
                return self.gonder(503, {'durum': 'kayit'})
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
        # İlk seferde koleksiyonun tamamı, sonra yalnız değişen ve silinen kayıtlar gider.
        son, gorulen, ilk, kimdi = {}, -1, True, None
        try:
            while True:
                L = []
                with kilit:
                    while gorulen == surum and not ilk:
                        if not degisim.wait(timeout=20):
                            break
                    yerel = surum
                    ben = self.ben(jeton)
                    kim = ben and (ben['id'], ben['ulke'], ben.get('rol'), ben.get('aday'), bool(ben.get('gecici')))
                    if kim != kimdi:
                        son, kimdi = {}, kim
                    if yerel != gorulen or not son:
                        for col in KOLEKSIYON:
                            D = gorunur(col, ben)
                            yeni, eski = {o['id']: DAMGA.get((col, o['id']), 0) for o in D}, son.get(col)
                            if eski is None:
                                L.append({'col': col, 'docs': [dict(o) for o in D]})
                            elif yeni != eski:
                                L.append({'col': col, 'degisen': [dict(o) for o in D if eski.get(o['id']) != yeni[o['id']]],
                                          'silinen': [x for x in eski if x not in yeni]})
                            son[col] = yeni
                parcalar = ['data: ' + json.dumps(m, ensure_ascii=False) + '\n\n' for m in L]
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
        try:
            self.post()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception as e:      # beklenmeyen hata: ayrıntı günlüğe, kullanıcıya yalın yanıt
            print(f'HATA {urlparse(self.path).path}: {type(e).__name__}: {e}', flush=True)
            self.close_connection = True
            self.hata(500, 'sunucu')

    def post(self):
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
                b = self.ben()
                if j and OTURUMLAR.pop(jeton_ozet(j), None):
                    oturum_kaydet()
                    islem(b, 'cikis', ip=self.ip())
            return self.gonder(200, {'tamam': True}, ek={'Set-Cookie': self.cerez('', 0)})
        with kilit:
            ben, ek, kayit = self.ben(), {}, None
            if yol == '/api/yaz':
                col, id_ = d.get('col'), d.get('id')
                eski = S[col].get(id_) if col in KOLEKSIYON and isinstance(id_, str) else None
                eski = eski and dict(eski)
                s = yaz(ben, col, id_, d.get('veri'), jeton_ozet(self.jeton() or ''))
                if s == 'cakisma':
                    return self.gonder(409, {'hata': s, 'guncel': next(o for o in gorunur(col, ben) if o['id'] == id_)})
                if s == 'silinmis':
                    return self.hata(409, s)
                if s is None:
                    yeni = S[col][id_]
                    ek['_s'] = surum_no(yeni)
                    if col not in SURUMSUZ:
                        F = sorted(k for k in {*yeni, *(eski or {})} - {'_s', 'id', 'gecici'} if (yeni.get(k) or None) != ((eski or {}).get(k) or None))
                        kayit = (ben, 'degistir' if eski else 'ekle', col, id_, F if eski else None)
            elif yol == '/api/sil':
                s = sil(ben, d.get('col'), d.get('id'))
                kayit = (ben, 'sil', d.get('col'), d.get('id'))
            elif yol == '/api/aktarildi':          # Excel tarayıcıda hazırlanır; kimin aktardığı kayda geçer
                if ben is None or ben.get('gecici'):
                    return self.hata(401, 'giris')
                islem(ben, 'aktar', ip=self.ip())
                return self.gonder(200, {'tamam': True})
            elif yol == '/api/dosya-sil':
                s = self.dosya_sil(ben, d.get('id'))
            else:
                return self.hata(404, 'yok')
            if s:
                return self.hata(401 if s == 'giris' else 403 if s in ('yetki', 'eski_sifre', 'sifre_degistir') else 400, s)
            degisti()
            if kayit:
                islem(*kayit, ip=self.ip())
        self.gonder(200, {'tamam': True, **ek})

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
        ul, kul, oz = d.get('ulke'), str(d.get('kullanici') or '').strip().lower()[:64], d.get('ozet')
        hesap = f'{ul}/{kul}'
        with kilit:
            for a in [a for a, L in HATALI.items() if now - L[-1] >= HATALI_PENCERE]:
                del HATALI[a]
            for a, sinir in ((ip, EN_COK_HATALI), (hesap, EN_COK_HATALI_HESAP)):
                if sum(1 for t in HATALI.get(a, []) if now - t < HATALI_PENCERE) >= sinir:
                    return self.hata(429, 'cok_deneme')
            k = next((x for x in S['kullanicilar'].values() if x.get('ulke') == ul and x.get('kullanici') == kul), None)
            hash_ = (k or {}).get('sifreHash', '')
            # Deneme baştan sayılır, doğruysa geri alınır: aynı anda gelen istekler sınırı aşamaz.
            for a in (ip, hesap):
                HATALI.setdefault(a, []).append(now)
        # Şifre denetimi yavaştır; kilit dışında yapılır ki herkesi bekletmesin.
        ok = bool(k and isinstance(oz, str) and OZET_RE.match(oz) and dogrula(oz, hash_))
        if not ok:
            with kilit:
                islem(None, 'giris_hata', ip=ip, kul=hesap[:80])
            time.sleep(0.6)
            return self.hata(401, 'giris')
        j = secrets.token_urlsafe(32)
        with kilit:
            for a in (ip, hesap):
                if now in HATALI.get(a, []):
                    HATALI[a].remove(now)
                if not HATALI.get(a):
                    HATALI.pop(a, None)
            k = S['kullanicilar'].get(k['id'])
            if not k or k.get('sifreHash') != hash_:      # bu arada silindi ya da şifresi değişti
                return self.hata(401, 'giris')
            if not DEMO and not k.get('gecici') and oz == ornek_ozet(k):
                k['gecici'] = True
                damgala('kullanicilar', k['id'])
                degisti()
            OTURUMLAR[jeton_ozet(j)] = {'kid': k['id'], 'bitis': now + OTURUM_SURE}
            oturum_kaydet()
            islem(k, 'giris', ip=ip)
        self.gonder(200, {'ulke': k['ulke'], 'kullanici': k['kullanici'], 'ad': k.get('ad', ''), 'rol': k.get('rol')},
                    ek={'Set-Cookie': self.cerez(j, OTURUM_SURE)})

    def dosya_yukle(self):
        with kilit:
            ben = self.ben()
        if ben is None:
            return self.hata(401, 'giris')
        if ben.get('gecici'):
            return self.hata(403, 'sifre_degistir')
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
            damgala('_dosyalar', id_)
            kaydet()
        self.gonder(200, {'id': id_, 'url': '/_blob/' + id_, 'sizeBytes': len(veri), 'contentType': tur})

    def dosya_sil(self, ben, id_):
        if ben is None:
            return 'giris'
        m = DOSYALAR.get(id_) if isinstance(id_, str) else None
        if not m:
            return None
        if ben.get('gecici'):
            return 'sifre_degistir'
        if ben['ulke'] != 'tr' and m.get('ulke') != ben['ulke']:
            return 'yetki'
        if ben.get('rol') == 'cv' and m.get('kid') != ben['id']:
            return 'yetki'
        dosya_at(id_)
        return None


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    if len(sys.argv) > 1:
        if sys.argv[1] == '--yedekle' and os.path.exists(KAYIT):
            ad, n = yedekle()
            print(f'yedek alındı: {ad} ({n} kayıt)')
        elif sys.argv[1] == '--yedekler':
            print('\n'.join(yedek_listesi()) or 'henüz yedek yok')
        elif sys.argv[1] == '--geri-yukle' and len(sys.argv) == 3:
            print(f'geri yüklendi: {geri_yukle(sys.argv[2])} kayıt. Sunucuyu başlatın; herkes yeniden giriş yapacak.')
        else:
            raise SystemExit(__doc__)
        return
    yukle()
    oturum_yukle()
    ceviri_yukle()
    threading.Thread(target=bakim, daemon=True).start()
    print(f'çeviri servisi: {ceviri_servisi()}', flush=True)
    sunucu = ThreadingHTTPServer(('0.0.0.0', PORT), Isleyici)
    sunucu.daemon_threads = True

    def dur(*_):
        # Süren yazma bitsin, sonra çık (docker stop bunu gönderir).
        threading.Thread(target=sunucu.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, dur)
    print(f'jobbridge sunucusu {PORT} kapısında', flush=True)
    sunucu.serve_forever()
    with kilit:
        VT.close()
    print('sunucu kapandı', flush=True)


if __name__ == '__main__':
    main()
