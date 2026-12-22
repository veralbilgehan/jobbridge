"""KVKK korumalı çeviri (ceviri/): maskeleme, erişim denetimi ve Gemini yanıtının denetimi.
Gemini'ye hiç gidilmez; requests.post taklit edilir ve gönderilen gövde incelenir.
Çalıştır: python -m unittest tests.test_ceviri -v"""
import os
import sys
import tempfile
import unittest
from unittest import mock

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
sys.path.insert(0, os.path.join(KOK, "lawrag"))

METIN = ("Çalışan 12345678901 maaş bilgisi ali@ornek.com adresine gönderildi. "
         "IBAN: TR33 0006 1005 1978 6457 8413 26, Tel: 0532 123 45 67, Kart: 4543 1234 5678 9012")
HASSAS = ("12345678901", "ali@ornek.com", "TR33 0006 1005 1978 6457 8413 26", "0532 123 45 67", "4543 1234 5678 9012")


def _gemini(metin_donustur):
    """requests.post yerine: gönderilen metni metin_donustur'den geçirip Gemini yanıtı biçiminde döndürür."""
    def post(url, headers=None, json=None, timeout=None):
        gelen = json["contents"][0]["parts"][0]["text"]
        yanit = mock.Mock(status_code=200)
        yanit.json.return_value = {"candidates": [{"content": {"role": "model",
                                                               "parts": [{"text": metin_donustur(gelen)}]}}]}
        return yanit
    return post


class CeviriTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ortam = mock.patch.dict(os.environ, {
            "ABONELIK_DIR": self.tmp.name, "YASAL_DIR": os.path.join(self.tmp.name, "yasal"),
            "CONTRACTCODE_OUT_DIR": os.path.join(self.tmp.name, "udf"), "UDF_PER_USER": "1",
            "GIRIS": "", "BIGLO_ODEME": "", "VERI_DEPOSU": "", "GEMINI_API_KEY": "test-anahtari"})
        self.ortam.start()
        import biglo_app
        import hesap
        hesap._hatalar.clear()
        self.app = biglo_app.app
        self.app.testing = True

    def tearDown(self):
        self.ortam.stop()
        self.tmp.cleanup()

    def _kullanici(self, eposta="c@ornek.test"):
        c = self.app.test_client()
        r = c.post("/api/hesap/kayit", json={"eposta": eposta, "ad": "Deneme", "sifre": "gizli-sifre-1"})
        self.assertEqual(r.status_code, 200, r.get_json())
        for kimlik in ("abonelik", "kullanim", "aydinlatma"):
            for islem in ("kabul", "onay"):
                self.assertEqual(c.post(f"/api/yasal/{kimlik}", json={"islem": islem}).status_code, 200)
        return c

    def test_maskeleme_geri_donusu(self):
        import ceviri
        maskeli, eslesme, sayac = ceviri.maskele(METIN)
        for deger in HASSAS:
            self.assertNotIn(deger, maskeli)
        self.assertEqual(sayac, {"E-posta": 1, "IBAN": 1, "Kart No": 1, "Telefon": 1, "TC Kimlik No": 1})
        self.assertEqual(ceviri.maske_kaldir(maskeli, eslesme), METIN)

    def test_ceviri_kisisel_veriyi_gondermez(self):
        c = self._kullanici()
        gonderilen = []

        def cevir(gelen):
            gonderilen.append(gelen)
            return gelen.replace("Çalışan", "Employee").replace("maaş bilgisi", "salary info")

        with mock.patch("ceviri.requests.post", side_effect=_gemini(cevir)) as post:
            r = c.post("/api/ceviri", json={"metin": METIN, "dil": "en"})
        self.assertEqual(r.status_code, 200, r.get_json())
        for deger in HASSAS:
            self.assertNotIn(deger, gonderilen[0])
            self.assertIn(deger, r.get_json()["ceviri"])
        self.assertTrue(r.get_json()["ceviri"].startswith("Employee 12345678901 salary info"))
        self.assertEqual(r.get_json()["dil"], "EN")
        self.assertEqual(post.call_args.kwargs["headers"], {"x-goog-api-key": "test-anahtari"})

    def test_etiket_kaybolursa_ceviri_verilmez(self):
        c = self._kullanici()
        with mock.patch("ceviri.requests.post", side_effect=_gemini(lambda g: g.replace("[[KVKK_1]]", ""))):
            r = c.post("/api/ceviri", json={"metin": METIN, "dil": "DE"})
        self.assertEqual(r.status_code, 502)
        self.assertNotIn("ceviri", r.get_json())

    def test_gemini_hatasi(self):
        c = self._kullanici()
        with mock.patch("ceviri.requests.post", return_value=mock.Mock(status_code=429)):
            r = c.post("/api/ceviri", json={"metin": "Merhaba", "dil": "FR"})
        self.assertEqual(r.status_code, 502)

    def test_giris_ve_onay_ister(self):
        c = self.app.test_client()
        with mock.patch("ceviri.requests.post") as post:
            self.assertEqual(c.post("/api/ceviri", json={"metin": "Merhaba", "dil": "EN"}).status_code, 401)
        post.assert_not_called()

    def test_gecersiz_istek(self):
        c = self._kullanici()
        with mock.patch("ceviri.requests.post") as post:
            self.assertEqual(c.post("/api/ceviri", json={"metin": "Merhaba", "dil": "XX"}).status_code, 400)
            self.assertEqual(c.post("/api/ceviri", json={"metin": "  ", "dil": "EN"}).status_code, 400)
            self.assertEqual(c.post("/api/ceviri", json={"metin": "a" * 20001, "dil": "EN"}).status_code, 400)
        post.assert_not_called()

    def test_anahtar_yoksa_kapali(self):
        c = self._kullanici()
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}), mock.patch("ceviri.requests.post") as post:
            self.assertFalse(c.get("/api/ceviri").get_json()["acik"])
            self.assertEqual(c.post("/api/ceviri", json={"metin": "Merhaba", "dil": "EN"}).status_code, 404)
        post.assert_not_called()
        bilgi = c.get("/api/ceviri").get_json()
        self.assertTrue(bilgi["acik"])
        self.assertEqual([k for k, _ in bilgi["ana_diller"]], ["TR", "EN", "DE", "FR"])


if __name__ == "__main__":
    unittest.main()
