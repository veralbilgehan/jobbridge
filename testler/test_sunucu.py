"""Sunucu testleri: çakışan kayıtlar, oturumlar, iş kuralları ve giriş sınırı. Yalnız standart kütüphane.

Çalıştırma:  python -m unittest discover -s testler
Her sınıf kendi geçici veri klasöründe, boş bir kapıda ayrı bir sunucu açar; gerçek kayıtlara dokunmaz.
"""
import base64
import hashlib
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor

SUNUCU = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'sunucu', 'server.py')
SIFRE = 'Demo2026!'


def ozet(kul, sifre):
    return hashlib.sha256(f'ctd:{kul}:{sifre}'.encode()).hexdigest()


class Temel(unittest.TestCase):
    def setUp(self):
        self.klasor = tempfile.TemporaryDirectory()
        self.addCleanup(self.klasor.cleanup)
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.kapi = s.getsockname()[1]
        self.surec = None
        self.ac()
        self.addCleanup(self.kapat)

    ORTAM = {}

    def ac(self):
        env = dict(os.environ, **{'JB_VEKIL': '', 'JB_TOHUM': 'ornek', **self.ORTAM}, JB_VERI=self.klasor.name, JB_PORT=str(self.kapi), PYTHONDONTWRITEBYTECODE='1')
        self.surec = subprocess.Popen([sys.executable, SUNUCU], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{self.kapi}/saglik', timeout=1).close()
                return
            except OSError:
                time.sleep(0.1)
        self.fail('sunucu açılmadı')

    def kapat(self):
        self.surec.terminate()
        self.surec.wait()

    def istek(self, yol, govde=None, cerez=None, ek=None):
        b = {'X-JB': '1', 'Content-Type': 'application/json', **(ek or {})}
        if cerez:
            b['Cookie'] = cerez
        r = urllib.request.Request(f'http://127.0.0.1:{self.kapi}{yol}', headers=b,
                                   data=None if govde is None else json.dumps(govde).encode())
        try:
            with urllib.request.urlopen(r, timeout=15) as y:
                self.basliklar = y.headers
                return y.status, json.loads(y.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def giris(self, ulke='tr', kul='turkiye', sifre=SIFRE):
        kod, _ = self.istek('/api/giris', {'ulke': ulke, 'kullanici': kul, 'ozet': ozet(kul, sifre)})
        self.assertEqual(kod, 200)
        return self.basliklar['Set-Cookie'].split(';')[0]

    def akis(self, cerez):
        """Bu hesabın ilk açılışta gördüğü her şey."""
        r = urllib.request.Request(f'http://127.0.0.1:{self.kapi}/api/akis', headers={'Cookie': cerez})
        d = {}
        with urllib.request.urlopen(r, timeout=15) as y:
            for s in y:
                s = s.decode()
                if s.startswith('event: hazir'):
                    return d
                if s.startswith('data: {"col"'):
                    m = json.loads(s[6:])
                    d[m['col']] = m['docs']

    def yaz(self, cerez, col, id_, veri):
        return self.istek('/api/yaz', {'col': col, 'id': id_, 'veri': veri}, cerez)

    def kayit(self):
        d = {}
        with closing(sqlite3.connect(os.path.join(self.klasor.name, 'veri.db'))) as c:
            for col, id_, veri in c.execute('SELECT col, id, veri FROM kayit'):
                d.setdefault(col, {})[id_] = json.loads(veri)
        return d

    def aday(self, ulke='id'):
        return next(a for a in self.kayit()['adaylar'].values() if a['ulke'] == ulke)


class Cakisma(Temel):
    def test_eski_kopya_yeni_kaydi_ezemez(self):
        tr, idn, a = self.giris(), self.giris('id', 'endonezya'), self.aday()
        self.assertEqual(self.yaz(tr, 'adaylar', a['id'], {**a, 'telefon': '111'}), (200, {'tamam': True, '_s': 1}))
        kod, d = self.yaz(idn, 'adaylar', a['id'], {**a, 'meslek': 'Aşçı'})
        self.assertEqual((kod, d['hata'], d['guncel']['telefon'], d['guncel']['_s']), (409, 'cakisma', '111', 1))
        self.assertEqual(self.kayit()['adaylar'][a['id']]['telefon'], '111')
        self.assertEqual(self.yaz(idn, 'adaylar', a['id'], {**d['guncel'], 'meslek': 'Aşçı'})[1]['_s'], 2)
        son = self.kayit()['adaylar'][a['id']]
        self.assertEqual((son['telefon'], son['meslek']), ('111', 'Aşçı'))

    def test_silinen_kayit_geri_gelmez(self):
        tr, a = self.giris(), self.aday()
        self.yaz(tr, 'adaylar', a['id'], a)
        self.istek('/api/sil', {'col': 'adaylar', 'id': a['id']}, tr)
        self.assertEqual(self.yaz(tr, 'adaylar', a['id'], {**a, '_s': 1}), (409, {'hata': 'silinmis'}))
        self.assertNotIn(a['id'], self.kayit()['adaylar'])

    def test_goremedigi_kaydin_icerigi_donmez(self):
        a = self.aday('id')
        self.assertEqual(self.yaz(self.giris('ph', 'filipinler'), 'adaylar', a['id'], {**a, '_s': 99}), (403, {'hata': 'yetki'}))

    def test_ulke_kendi_adayini_talepten_cikarabilir(self):
        tr, d = self.giris(), self.kayit()
        t = next(t for t in d['talepler'].values() if any(d['adaylar'][i]['ulke'] == 'id' for i in t['secilenler']))
        s1 = self.yaz(tr, 'talepler', t['id'], t)[1]['_s']
        kalan = [i for i in t['secilenler'] if d['adaylar'][i]['ulke'] != 'id']
        self.assertEqual(self.yaz(self.giris('id', 'endonezya'), 'talepler', t['id'], {**t, 'secilenler': kalan, '_s': s1})[0], 200)

    def test_mesaj_ve_okundu_isareti_surumsuz(self):
        tr = self.giris()
        self.assertEqual(self.yaz(tr, 'mesajlar', 'm1', {'sohbet': 'hepsi', 'kime': 'hepsi', 'metin': 'Merhaba'})[0], 200)
        for son in ('2026-01-01', '2026-01-02'):
            self.assertEqual(self.yaz(tr, 'okunma', 'tr_hepsi', {'ulke': 'tr', 'sohbet': 'hepsi', 'son': son})[0], 200)


class Oturum(Temel):
    def test_sifre_degisince_diger_oturumlar_kapanir(self):
        a, b, diger = self.giris(), self.giris(), self.giris('id', 'endonezya')
        kid = next(k['id'] for k in self.kayit()['kullanicilar'].values() if k['ulke'] == 'tr')
        yanlis = {'sifre': ozet('turkiye', 'YeniSifre1'), 'sifreEski': ozet('turkiye', 'yanlis')}
        self.assertEqual(self.yaz(a, 'kullanicilar', kid, yanlis)[0], 403)
        self.assertIsNotNone(self.istek('/api/ben', cerez=b)[1])
        self.assertEqual(self.yaz(a, 'kullanicilar', kid, {**yanlis, 'sifreEski': ozet('turkiye', SIFRE)})[0], 200)
        self.assertIsNotNone(self.istek('/api/ben', cerez=a)[1])
        self.assertIsNone(self.istek('/api/ben', cerez=b)[1])
        self.assertIsNotNone(self.istek('/api/ben', cerez=diger)[1])
        self.giris(sifre='YeniSifre1')

    def test_oturum_yeniden_baslatmada_korunur(self):
        acik, cikan = self.giris(), self.giris('id', 'endonezya')
        self.istek('/api/cikis', {}, cikan)
        with open(os.path.join(self.klasor.name, 'oturumlar.json'), encoding='utf-8') as f:
            self.assertNotIn(acik.split('=', 1)[1], f.read(), 'jeton açık yazılmamalı')
        self.kapat()
        self.ac()
        self.assertEqual(self.istek('/api/ben', cerez=acik)[1]['kullanici'], 'turkiye')
        self.assertIsNone(self.istek('/api/ben', cerez=cikan)[1])

    def test_suresi_dolan_ve_bozuk_oturum_dosyasi(self):
        c, yol = self.giris(), os.path.join(self.klasor.name, 'oturumlar.json')
        with open(yol, encoding='utf-8') as f:
            d = json.load(f)
        for icerik in (json.dumps({t: {**o, 'bitis': 1} for t, o in d.items()}), '{bozuk'):
            self.kapat()
            with open(yol, 'w', encoding='utf-8') as f:
                f.write(icerik)
            self.ac()
            self.assertIsNone(self.istek('/api/ben', cerez=c)[1])


class Kurallar(Temel):
    def setUp(self):
        super().setUp()
        self.tr, self.d = self.giris(), self.kayit()
        secili = {i for t in self.d['talepler'].values() for i in t['secilenler']}
        self.bos = [i for i in self.d['adaylar'] if i not in secili]

    def talep(self, id_, **k):
        return self.yaz(self.tr, 'talepler', id_, {'firma': 'Deneme', 'meslek': 'Aşçı', 'adet': 2, 'secilenler': [], **k})

    def test_kontenjan(self):
        self.assertEqual(self.talep('t1', secilenler=self.bos[:3]), (400, {'hata': 'kontenjan'}))
        self.assertNotIn('t1', self.kayit()['talepler'])
        self.assertEqual(self.talep('t1', secilenler=self.bos[:2])[0], 200)
        self.assertEqual(self.talep('t1', secilenler=self.bos[:2], adet=1, _s=1)[1]['hata'], 'kontenjan')
        self.assertEqual(self.talep('t1', secilenler=self.bos[:1], adet=1, _s=1)[0], 200)
        self.assertEqual(self.talep('t2', secilenler=self.bos[1:4], adet=None)[0], 200)

    def test_aday_tek_talepte_secilir(self):
        self.assertEqual(self.talep('t1', secilenler=self.bos[:1])[0], 200)
        self.assertEqual(self.talep('t2', secilenler=self.bos[:1])[1]['hata'], 'secili')
        for kotu in ([self.bos[1]] * 2, ['yok-boyle'], 'abc', [1]):
            self.assertEqual(self.talep('t2', secilenler=kotu)[1]['hata'], 'gecersiz')

    def test_ornek_taleplerin_hepsi_kurallara_uyar(self):
        for t in self.d['talepler'].values():
            self.assertEqual(self.yaz(self.tr, 'talepler', t['id'], t)[0], 200, t['id'])

    def test_ayni_pasaport(self):
        a, idn = self.aday(), self.giris('ph', 'filipinler')
        p = a['pasaport']
        yeni = {'ulke': 'ph', 'ad': 'X', 'pasaport': f' {p[:2].lower()}-{p[2:]} '}
        self.assertEqual(self.yaz(idn, 'adaylar', 'n1', yeni), (400, {'hata': 'pasaport'}))
        self.assertEqual(self.yaz(idn, 'adaylar', 'n1', {**yeni, 'ulke': 'id'}), (403, {'hata': 'yetki'}))
        self.assertEqual(self.yaz(idn, 'adaylar', 'n1', {**yeni, 'pasaport': 'YENI123'})[0], 200)
        self.assertEqual(self.yaz(idn, 'adaylar', 'n1', {**yeni, '_s': 1})[1]['hata'], 'pasaport')
        for i in ('b1', 'b2'):
            self.assertEqual(self.yaz(idn, 'adaylar', i, {'ulke': 'ph', 'ad': 'X', 'pasaport': ''})[0], 200)
        self.assertEqual(self.yaz(self.tr, 'adaylar', a['id'], {**a, 'telefon': '1'})[0], 200)

    def test_silme_kalinti_birakmaz(self):
        s = next(iter(self.d['surecler'].values()))
        self.istek('/api/sil', {'col': 'adaylar', 'id': s['aday']}, self.tr)
        n = self.kayit()
        self.assertFalse([x for x in n['surecler'].values() if x['aday'] == s['aday']])
        self.assertFalse([t for t in n['talepler'].values() if s['aday'] in t['secilenler']])
        s = next(iter(n['surecler'].values()))
        self.istek('/api/sil', {'col': 'talepler', 'id': s['talep']}, self.tr)
        son = self.kayit()
        self.assertFalse([x for x in son['surecler'].values() if x['talep'] == s['talep']])
        self.assertIn(s['aday'], son['adaylar'])


class Roller(Temel):
    """Üç rolün (Türkiye, ülke ofisi, aday CV hesabı) gördüğü ve değiştirebildiği kayıtlar."""

    def setUp(self):
        super().setUp()
        self.tr, self.ph = self.giris(), self.giris('ph', 'filipinler')
        self.d = self.kayit()
        self.a = next(a for a in self.d['adaylar'].values() if a['ulke'] == 'ph')
        self.a = {**self.a, 'nitelik': {'genel': 2}, 'saglikNot': 'iç not', 'belgeler': {**(self.a.get('belgeler') or {}), 'saglik': {'id': 'gizli-belge'}}}
        self.assertEqual(self.yaz(self.ph, 'adaylar', self.a['id'], self.a)[0], 200)
        self.assertEqual(self.yaz(self.ph, 'kullanicilar', 'k-cv', {'ulke': 'ph', 'kullanici': 'adaycv', 'ad': 'CV', 'rol': 'cv', 'aday': self.a['id'], 'sifre': ozet('adaycv', 'ilk-sifre-1')})[0], 200)
        c = self.giris('ph', 'adaycv', 'ilk-sifre-1')
        self.yaz(c, 'kullanicilar', 'k-cv', {'sifre': ozet('adaycv', 'kendi-sifrem'), 'sifreEski': ozet('adaycv', 'ilk-sifre-1')})
        self.cv = c

    def test_cv_hesabi_yalniz_kendi_cvsini_gorur(self):
        g = self.akis(self.cv)
        self.assertEqual([x['id'] for x in g['adaylar']], [self.a['id']])
        self.assertEqual(g['adaylar'][0]['telefon'], self.a['telefon'])
        for k in ('nitelik', 'saglikNot', 'pasaport', 'sabika', 'saglik'):
            self.assertNotIn(k, g['adaylar'][0])
        self.assertNotIn('gizli-belge', json.dumps(g))
        for col in ('talepler', 'surecler', 'sahipler', 'mesajlar', 'okunma'):
            self.assertEqual(g[col], [], col)
        self.assertEqual([k['id'] for k in g['kullanicilar']], ['k-cv'])

    def test_cv_hesabi_yalniz_cv_alanlarini_degistirir(self):
        x, f = self.akis(self.cv)['adaylar'][0], YedekVeIslem.dosya_yukle(self, self.cv)
        ofisin = YedekVeIslem.dosya_yukle(self, self.ph)
        self.assertEqual(self.yaz(self.cv, 'adaylar', x['id'], {**x, 'belgeler': {'cv': {'id': ofisin}}})[0], 400)
        self.assertEqual(self.yaz(self.cv, 'adaylar', x['id'], {**x, 'telefon': '555', 'cvForm': {'ozet': 'Merhaba'}, 'sabika': 'Temiz (uydurma)', 'nitelik': {'genel': 5},
                                                                'evrak': {'hepsi': True}, 'belgeler': {'cv': {'id': f}, 'saglik': {'id': 'sahte'}}})[0], 200)
        y = self.kayit()['adaylar'][x['id']]
        self.assertEqual((y['telefon'], y['cvForm'], y['belgeler']['cv']), ('555', {'ozet': 'Merhaba'}, {'id': f}))
        self.assertEqual((y['nitelik'], y['saglikNot'], y['sabika'], y.get('evrak'), y['belgeler']['saglik']),
                         (self.a['nitelik'], 'iç not', self.a['sabika'], self.a.get('evrak'), {'id': 'gizli-belge'}))
        for col, v in (('talepler', {'firma': 'X'}), ('surecler', {}), ('kullanicilar', {'ulke': 'ph', 'kullanici': 'baska', 'sifre': '0' * 64}), ('mesajlar', {})):
            self.assertEqual(self.yaz(self.cv, col, 'yeni-1', v)[1]['hata'], 'yetki', col)
        self.assertEqual(self.istek('/api/sil', {'col': 'adaylar', 'id': x['id']}, self.cv)[0], 403)
        self.assertEqual(self.istek('/api/islemler', cerez=self.cv)[0], 403)

    def test_cv_hesabi_baskasinin_dosyasini_silemez(self):
        f = YedekVeIslem.dosya_yukle(self, self.ph)
        f = f if isinstance(f, str) else f['id']
        self.assertEqual(self.istek('/api/dosya-sil', {'id': f}, self.cv)[0], 403)
        kendi = YedekVeIslem.dosya_yukle(self, self.cv)
        kendi = kendi if isinstance(kendi, str) else kendi['id']
        self.assertEqual(self.istek('/api/dosya-sil', {'id': kendi}, self.cv)[0], 200)
        self.assertEqual(self.istek('/api/dosya-sil', {'id': f}, self.ph)[0], 200)

    def test_ulke_yalniz_kendi_kayitlarini_gorur(self):
        g = self.akis(self.ph)
        self.assertEqual({a['ulke'] for a in g['adaylar']}, {'ph'})
        benim = {a['id'] for a in g['adaylar']}
        surecte = {s['talep'] for s in g['surecler']}
        self.assertTrue(all(benim & set(t['secilenler']) or t['id'] in surecte for t in g['talepler']))
        self.assertTrue(all(s['aday'] in benim for s in g['surecler']))
        self.assertEqual(g['sahipler'], [])
        self.assertEqual({k['ulke'] for k in g['kullanicilar']}, {'ph'})
        self.assertNotIn('sifreHash', json.dumps(g))
        self.assertEqual(self.istek('/api/islemler', cerez=self.ph)[0], 403)

    def test_ulke_aday_secemez_yalniz_secimi_kaldirir(self):
        t = next(t for t in self.akis(self.ph)['talepler'])
        benim = {a['id'] for a in self.d['adaylar'].values() if a['ulke'] == 'ph'}
        secili = {i for x in self.d['talepler'].values() for i in x['secilenler']}
        bos = next(iter(benim - secili))
        tr_t = self.d['talepler'][t['id']]
        self.assertEqual(self.yaz(self.tr, 'talepler', t['id'], {**tr_t, 'adet': 99})[0], 200)
        t = next(x for x in self.akis(self.ph)['talepler'] if x['id'] == t['id'])
        self.assertEqual(self.yaz(self.ph, 'talepler', t['id'], {**t, 'secilenler': t['secilenler'] + [bos]})[1]['hata'], 'yetki')
        self.assertEqual(self.yaz(self.ph, 'surecler', 'uydurma', {'aday': bos, 'talep': t['id'], 'asamalar': {}})[1]['hata'], 'yetki')
        self.assertEqual(self.yaz(self.ph, 'talepler', t['id'], {**t, 'maas': '1'})[1]['hata'], 'yetki')
        self.assertEqual(self.yaz(self.ph, 'talepler', t['id'], {**t, 'secilenler': [i for i in t['secilenler'] if i not in benim]})[0], 200)

    def test_iptal_edilen_surec_ulkede_gorunur_ve_geri_alinir(self):
        s = next(s for s in self.akis(self.ph)['surecler'] if not s.get('iptal'))
        t = next(t for t in self.akis(self.ph)['talepler'] if t['id'] == s['talep'])
        benim = {a['id'] for a in self.d['adaylar'].values() if a['ulke'] == 'ph'}
        self.assertEqual(self.yaz(self.ph, 'surecler', s['id'], {**s, 'iptal': {'neden': 'x'}})[0], 200)
        kalan = [i for i in t['secilenler'] if i not in benim]
        self.assertEqual(self.yaz(self.ph, 'talepler', t['id'], {**t, 'secilenler': kalan})[0], 200)
        g = self.akis(self.ph)
        t = next(x for x in g['talepler'] if x['id'] == t['id'])
        self.assertTrue(next(x for x in g['surecler'] if x['id'] == s['id'])['iptal'])
        self.assertEqual(self.yaz(self.ph, 'talepler', t['id'], {**t, 'secilenler': kalan + [s['aday']]})[0], 200)

    def test_silinen_adayin_cv_hesabi_kapanir(self):
        self.assertEqual(self.istek('/api/sil', {'col': 'adaylar', 'id': self.a['id']}, self.ph)[0], 200)
        self.assertNotIn('k-cv', self.kayit()['kullanicilar'])
        self.assertIsNone(self.istek('/api/ben', cerez=self.cv)[1])

    def test_ulke_baska_ulkeye_ve_ana_hesaba_dokunamaz(self):
        b = next(a for a in self.d['adaylar'].values() if a['ulke'] == 'id')
        self.assertEqual(self.yaz(self.ph, 'adaylar', b['id'], {**b, 'ad': 'X'})[1]['hata'], 'yetki')
        self.assertEqual(self.istek('/api/sil', {'col': 'adaylar', 'id': b['id']}, self.ph)[0], 403)
        for ulke in ('id', 'tr'):
            self.assertEqual(self.yaz(self.ph, 'kullanicilar', 'k-x', {'ulke': ulke, 'kullanici': 'sizan', 'sifre': '0' * 64})[1]['hata'], 'yetki')
        for col in ('ulkeler', 'sahipler', 'talepler'):
            self.assertEqual(self.yaz(self.ph, col, 'yeni-1', {'ad': 'X'})[1]['hata'], 'yetki', col)

    def test_ulkenin_hesaplarini_yalniz_ana_hesap_yonetir(self):
        yeni = {'ulke': 'ph', 'kullanici': 'ikinci', 'ad': 'İ', 'sifre': ozet('ikinci', 'ilk-sifre-1')}
        self.assertEqual(self.yaz(self.ph, 'kullanicilar', 'k-ek', {**yeni, 'ana': True})[0], 200)
        c = self.giris('ph', 'ikinci', 'ilk-sifre-1')
        self.assertEqual(self.yaz(c, 'kullanicilar', 'k-ek', {'sifre': ozet('ikinci', 'kendi-sifrem'), 'sifreEski': ozet('ikinci', 'ilk-sifre-1')})[0], 200)
        g = self.akis(c)
        self.assertEqual([k['id'] for k in g['kullanicilar']], ['k-ek'])
        self.assertTrue(g['adaylar'])
        self.assertEqual(self.yaz(c, 'kullanicilar', 'k-uc', {**yeni, 'kullanici': 'ucuncu'})[1]['hata'], 'yetki')
        cv = self.kayit()['kullanicilar']['k-cv']
        self.assertEqual(self.yaz(c, 'kullanicilar', 'k-cv', {**cv, 'sifre': '0' * 64})[1]['hata'], 'yetki')
        self.assertEqual(self.istek('/api/sil', {'col': 'kullanicilar', 'id': 'k-cv'}, c)[0], 403)
        self.assertEqual(self.istek('/api/sil', {'col': 'kullanicilar', 'id': 'k-ek'}, self.ph)[0], 200)

    def test_adayi_olan_ulke_silinemez(self):
        self.assertEqual(self.istek('/api/sil', {'col': 'ulkeler', 'id': 'ph'}, self.tr)[1]['hata'], 'dolu')
        self.assertEqual(self.yaz(self.tr, 'ulkeler', 'xx', {'ad': 'Deneme', 'kod': 'XX'})[0], 200)
        self.assertEqual(self.yaz(self.tr, 'kullanicilar', 'k-xx', {'ulke': 'xx', 'kullanici': 'deneme', 'ad': 'D', 'sifre': ozet('deneme', 'ilk-sifre-1')})[0], 200)
        c = self.giris('xx', 'deneme', 'ilk-sifre-1')
        self.assertEqual(self.istek('/api/sil', {'col': 'ulkeler', 'id': 'xx'}, self.tr)[0], 200)
        self.assertNotIn('k-xx', self.kayit()['kullanicilar'])
        self.assertIsNone(self.istek('/api/ben', cerez=c)[1])


class GirisSiniri(Temel):
    def dene(self, **ek):
        ek = {k.replace('_', '-'): v for k, v in ek.items()}
        return self.istek('/api/giris', {'ulke': 'tr', 'kullanici': 'turkiye', 'ozet': '0' * 64}, ek=ek)[0]

    def test_vekilin_ekledigi_son_adres_gecerli(self):
        with ThreadPoolExecutor(10) as h:
            list(h.map(lambda i: self.dene(X_Forwarded_For=f'9.9.9.{i}, 5.5.5.5'), range(10)))
        self.assertEqual(self.dene(X_Forwarded_For='1.2.3.4, 5.5.5.5'), 429)
        self.assertEqual(self.dene(X_Forwarded_For='5.5.5.5, 6.6.6.6'), 401)
        self.assertEqual(self.dene(CF_Connecting_IP='7.7.7.7'), 401)


class VekilTanima(unittest.TestCase):
    def sor(self, adres, basliklar, vekil=''):
        kod = ("import sys, json; sys.path.insert(0, sys.argv[1]); import server as s\n"
               "i = s.Isleyici.__new__(s.Isleyici); i.client_address = (sys.argv[2], 1); i.headers = json.loads(sys.argv[3]); print(i.ip())")
        return subprocess.run([sys.executable, '-c', kod, os.path.dirname(SUNUCU), adres, json.dumps(basliklar)], check=True,
                              capture_output=True, text=True, env=dict(os.environ, JB_VEKIL=vekil, PYTHONDONTWRITEBYTECODE='1')).stdout.strip()

    def test_yerel_agdaki_kisi_adres_uyduramaz(self):
        b = {'CF-Connecting-IP': '9.9.9.9'}
        for a in ('192.168.1.20', '172.20.0.5', '8.8.8.8'):
            self.assertEqual(self.sor(a, b), a)
        self.assertEqual(self.sor('127.0.0.1', b), '9.9.9.9')
        self.assertEqual(self.sor('10.0.0.5', b, '10.0.0.0/24'), '9.9.9.9')
        self.assertEqual(self.sor('127.0.0.1', {'CF-Connecting-IP': 'uydurma'}), '127.0.0.1')

    def test_cloud_run_on_ucu(self):
        # Cloud Run'da her istek Google'ın ön ucundan gelir; CF-Connecting-IP'yi ziyaretçi uydurabilir.
        self.assertEqual(self.sor('169.254.1.1', {'X-Forwarded-For': '6.6.6.6, 9.9.9.9'}, 'cloudrun'), '9.9.9.9')
        self.assertEqual(self.sor('169.254.1.1', {'CF-Connecting-IP': '7.7.7.7', 'X-Forwarded-For': '9.9.9.9'}, 'cloudrun'), '9.9.9.9')
        self.assertEqual(self.sor('169.254.1.1', {}, 'cloudrun'), '169.254.1.1')


    def test_docker_ag_gecidi_okunur(self):
        kod = ("import sys, io, builtins, os.path; sys.path.insert(0, sys.argv[1]); import server as s\n"
               "t = 'Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\\n"
               "eth0 000011AC 00000000 0001 0 0 0 0000FFFF 0 0 0\\neth0 00000000 010011AC 0003 0 0 0 00000000 0 0 0\\n'\n"
               "os.path.exists = lambda y: True; builtins.open = lambda *a, **k: io.StringIO(t); print(s.docker_gecidi())")
        c = subprocess.run([sys.executable, '-c', kod, os.path.dirname(SUNUCU)], check=True, capture_output=True, text=True,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
        self.assertEqual(c.stdout.strip(), '172.17.0.1')


class AyriVeritabani(Temel):
    """Cloud Run: veritabanı JB_KAYIT ile kapsayıcının kendi diskinde, dosyalar JB_VERI'de."""
    def setUp(self):
        self.vt = tempfile.TemporaryDirectory()
        self.addCleanup(self.vt.cleanup)
        self.ORTAM = {'JB_KAYIT': os.path.join(self.vt.name, 'veri.db')}
        super().setUp()

    def test_kayit_ayri_klasore_yazilir(self):
        self.giris()
        self.assertTrue(os.path.exists(os.path.join(self.vt.name, 'veri.db')))
        self.assertFalse(os.path.exists(os.path.join(self.klasor.name, 'veri.db')))


class Canli(Temel):
    """Canlı kullanım ayarı (JB_TOHUM=bos): örnek şifreler ve başkasının verdiği şifreler geçicidir."""
    ORTAM = {'JB_TOHUM': 'bos'}

    def setUp(self):
        self.klasor = tempfile.TemporaryDirectory()
        self.addCleanup(self.klasor.cleanup)
        # Önceki sürümün kaydı: örnek şifreli hesaplarla veri.json
        with open(os.path.join(os.path.dirname(SUNUCU), 'ornek.json'), encoding='utf-8') as f:
            o = json.load(f)
        d = {k: {x['id']: dict(x) for x in L} for k, L in o.items()}
        for k in d['kullanicilar'].values():
            tuz = b'0' * 16
            h = hashlib.scrypt(k.pop('sifre').encode(), salt=tuz, n=2 ** 14, r=8, p=1, dklen=32)
            k['sifreHash'] = 'scrypt$' + base64.b64encode(tuz).decode() + '$' + base64.b64encode(h).decode()
        self.eski = d
        with open(os.path.join(self.klasor.name, 'veri.json'), 'w', encoding='utf-8') as f:
            json.dump({**d, '_dosyalar': {}}, f, ensure_ascii=False)
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.kapi = s.getsockname()[1]
        self.ac()
        self.addCleanup(self.kapat)

    def sifre_degistir(self, c, kid, kul, eski, yeni):
        return self.yaz(c, 'kullanicilar', kid, {'sifre': ozet(kul, yeni), 'sifreEski': ozet(kul, eski)})

    def test_eski_kayit_eksiksiz_aktarilir(self):
        y = self.kayit()
        for k, L in self.eski.items():
            self.assertEqual(y.get(k, {}), L, k)
        self.assertFalse(os.path.exists(os.path.join(self.klasor.name, 'veri.json')))
        self.assertTrue(os.path.exists(os.path.join(self.klasor.name, 'veri.json.aktarildi')))

    def test_ornek_sifreyle_giren_degistirmeden_is_yapamaz(self):
        kid = next(k['id'] for k in self.eski['kullanicilar'].values() if k['ulke'] == 'tr')
        a = next(iter(self.eski['adaylar'].values()))
        c = self.giris()
        self.assertEqual([len(x) for k, x in self.akis(c).items() if k != 'ulkeler' and k != 'kullanicilar'], [0] * 6)
        self.assertEqual(self.yaz(c, 'adaylar', a['id'], {**a, 'boy': 1})[1]['hata'], 'sifre_degistir')
        self.assertEqual(self.istek('/api/sil', {'col': 'adaylar', 'id': a['id']}, c)[1]['hata'], 'sifre_degistir')
        self.assertEqual(self.istek('/api/islemler', None, c)[0], 403)
        self.assertEqual(self.sifre_degistir(c, kid, 'turkiye', SIFRE, SIFRE)[1]['hata'], 'ayni_sifre')
        self.assertEqual(self.sifre_degistir(c, kid, 'turkiye', SIFRE, 'yeni-sifre-1')[0], 200)
        self.assertEqual(len(self.akis(c)['adaylar']), len(self.eski['adaylar']))
        self.assertEqual(self.yaz(c, 'adaylar', a['id'], {**a, 'boy': 170})[0], 200)

    def test_baskasinin_verdigi_sifre_gecicidir(self):
        kid = next(k['id'] for k in self.eski['kullanicilar'].values() if k['ulke'] == 'tr')
        c = self.giris()
        self.sifre_degistir(c, kid, 'turkiye', SIFRE, 'yeni-sifre-1')
        self.assertEqual(self.yaz(c, 'kullanicilar', 'k-yeni', {'ulke': 'tr', 'kullanici': 'ayse', 'ad': 'A', 'sifre': ozet('ayse', 'ilk-sifre-1')})[0], 200)
        y = self.giris('tr', 'ayse', 'ilk-sifre-1')
        self.assertEqual(self.akis(y)['adaylar'], [])
        self.assertTrue(self.akis(y)['kullanicilar'][0]['gecici'])
        # Bayrağı kendisi kaldıramaz.
        self.yaz(y, 'kullanicilar', 'k-yeni', {'ad': 'B', 'gecici': False})
        self.assertEqual(self.akis(y)['adaylar'], [])
        self.assertEqual(self.sifre_degistir(y, 'k-yeni', 'ayse', 'ilk-sifre-1', 'kendi-sifrem')[0], 200)
        self.assertTrue(self.akis(y)['adaylar'])


class YedekVeIslem(Temel):
    def dosya_yukle(self, c, ad='belge.pdf'):
        r = urllib.request.Request(f'http://127.0.0.1:{self.kapi}/api/dosya', data=b'%PDF-1.4 deneme',
                                   headers={'X-JB': '1', 'Cookie': c, 'Content-Type': 'application/pdf', 'X-Dosya-Ad': ad})
        with urllib.request.urlopen(r, timeout=15) as y:
            return json.loads(y.read())['id']

    def komut(self, *a):
        return subprocess.run([sys.executable, SUNUCU, *a], env=dict(os.environ, JB_VERI=self.klasor.name, PYTHONDONTWRITEBYTECODE='1'),
                              capture_output=True, text=True, encoding='utf-8')

    def test_yedekten_silinen_aday_ve_belgesi_geri_gelir(self):
        c = self.giris()
        id_, a = next(iter(self.kayit()['adaylar'].items()))
        f = self.dosya_yukle(c)
        a['belgeler'] = {**(a.get('belgeler') or {}), 'cv': {'id': f, 'ad': 'cv.pdf'}}
        self.assertEqual(self.yaz(c, 'adaylar', id_, a)[0], 200)
        r = self.komut('--yedekle')                       # sunucu açıkken
        self.assertEqual(r.returncode, 0, r.stderr)
        ad = r.stdout.split('yedek alındı: ')[1].split(' ')[0]
        self.assertEqual(self.istek('/api/sil', {'col': 'adaylar', 'id': id_}, c)[0], 200)
        yol = os.path.join(self.klasor.name, 'dosyalar')
        self.assertFalse(os.path.exists(os.path.join(yol, f)))
        self.assertTrue(os.path.exists(os.path.join(yol, 'silinen', f)))
        self.kapat()
        r = self.komut('--geri-yukle', ad)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.ac()
        self.assertEqual(self.kayit()['adaylar'][id_]['belgeler']['cv']['id'], f)
        self.assertTrue(os.path.exists(os.path.join(yol, f)))
        self.assertTrue(any(x.startswith('geri-yuklemeden-once') for x in os.listdir(os.path.join(self.klasor.name, 'yedekler'))))
        self.giris()

    def test_acilista_kendiliginden_yedek_alinir(self):
        for _ in range(50):
            if re.search(r'veri-\d{8}-\d{6}\.db', self.komut('--yedekler').stdout):
                return
            time.sleep(0.1)
        self.fail('yedek yok')

    def test_islem_kaydi(self):
        c, u = self.giris(), self.giris('ph', 'filipinler')
        id_, a = next((i, a) for i, a in self.kayit()['adaylar'].items() if a['ulke'] == 'ph')
        self.yaz(u, 'adaylar', id_, {**a, 'boy': 171, 'ekBelgeler': [], 'saglikNot': ''})     # boş alanlar değişiklik sayılmaz
        self.istek('/api/giris', {'ulke': 'ph', 'kullanici': 'filipinler', 'ozet': 'a' * 64})
        kod, d = self.istek('/api/islemler', None, c)
        self.assertEqual(kod, 200)
        x = next(i for i in d['islemler'] if i['eylem'] == 'degistir')
        self.assertEqual((x['kul'], x['col'], x['id'], x['alanlar']), ('filipinler', 'adaylar', id_, 'boy'))
        self.assertIn(a['ad'], x['ad'])
        self.assertIn('giris_hata', [i['eylem'] for i in d['islemler']])
        self.assertEqual(self.istek('/api/islemler', None, u)[0], 403)
        self.assertEqual(self.istek('/api/islemler')[0], 401)
        self.istek('/api/sil', {'col': 'adaylar', 'id': id_}, c)
        self.assertNotIn(a['soyad'], json.dumps(self.istek('/api/islemler', None, c)[1], ensure_ascii=False))

    def test_akis_yalniz_degiseni_gonderir(self):
        c = self.giris()
        L = list(self.kayit()['adaylar'].items())
        r = urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{self.kapi}/api/akis', headers={'Cookie': c}), timeout=15)
        self.addCleanup(r.close)

        def sonraki(col):
            while True:
                s = r.readline().decode()
                if s.startswith('data: {"col": "%s"' % col):
                    return json.loads(s[6:])
        self.assertEqual(len(sonraki('adaylar')['docs']), len(L))
        self.yaz(c, 'adaylar', L[0][0], {**L[0][1], 'boy': 172})
        m = sonraki('adaylar')
        self.assertEqual(([x['id'] for x in m['degisen']], m['silinen']), ([L[0][0]], []))
        self.istek('/api/sil', {'col': 'adaylar', 'id': L[1][0]}, c)
        m = sonraki('adaylar')
        self.assertEqual((m['degisen'], m['silinen']), ([], [L[1][0]]))

    def test_baska_kayitta_gecen_dosya_silinmez(self):
        c = self.giris()
        L = list(self.kayit()['adaylar'].items())[:2]
        f = self.dosya_yukle(c)
        for i, a in L:
            self.yaz(c, 'adaylar', i, {**a, 'belgeler': {'cv': {'id': f}}})
        self.istek('/api/sil', {'col': 'adaylar', 'id': L[0][0]}, c)
        self.assertIn(f, self.kayit()['_dosyalar'])
        self.istek('/api/sil', {'col': 'adaylar', 'id': L[1][0]}, c)
        self.assertNotIn(f, self.kayit().get('_dosyalar', {}))


if __name__ == '__main__':
    unittest.main()
