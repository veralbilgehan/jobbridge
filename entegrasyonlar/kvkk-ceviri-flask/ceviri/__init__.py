"""biglo Mobil UDF — KVKK korumalı çeviri (Google Gemini).

Belge metni Gemini'ye gitmeden önce sunucuda kişisel veriler [[KVKK_n]] etiketleriyle değiştirilir; çeviri dönünce
gerçek değerler geri konur. Gemini bir etiketi kaybeder ya da çoğaltırsa çeviri verilmez (502). Metin ve çeviri
hiçbir yere yazılmaz ve günlüğe düşmez. Ad-soyad gibi serbest metin kişisel verileri kalıpla yakalanamaz;
bunlar Gemini'ye gider.

Ortam:
  GEMINI_API_KEY        Google AI Studio anahtarı; tanımlı değilse çeviri kapalıdır (/api/ceviri 404 döner)
  BIGLO_CEVIRI_MODEL    Gemini modeli (varsayılan gemini-3.1-flash-lite-preview)"""
import logging
import os
import re

import requests
from flask import Blueprint, jsonify, request

from yasal import kabul_gerekli

log = logging.getLogger("biglo")
ceviri_api = Blueprint("ceviri_api", __name__)

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
EN_UZUN = 20000  # karakter
ZAMAN_ASIMI_SN = 60

ANA_DILLER = {"TR": "Türkçe", "EN": "English", "DE": "Deutsch", "FR": "Français"}
DIGER_DILLER = {
    "AR": "العربية (Arapça)", "AZ": "Azərbaycanca", "BG": "Български (Bulgarca)", "ES": "Español (İspanyolca)",
    "FA": "فارسی (Farsça)", "IT": "Italiano (İtalyanca)", "KA": "ქართული (Gürcüce)", "NL": "Nederlands (Felemenkçe)",
    "PL": "Polski (Lehçe)", "PT": "Português (Portekizce)", "RO": "Română (Rumence)", "RU": "Русский (Rusça)",
    "UK": "Українська (Ukraynaca)", "ZH": "中文 (Çince)",
}
DILLER = {**ANA_DILLER, **DIGER_DILLER}

# Sıra önemli: daha özgül kalıplar önce maskelenir (IBAN ve kart numarası TC kimlik no gibi görünen parçalar içerir)
HASSAS_KALIPLAR = (
    ("E-posta", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("IBAN", re.compile(r"\bTR\d{2}(?:\s?\d{4}){5}\s?\d{2}\b", re.IGNORECASE)),
    ("Kart No", re.compile(r"\b(?:\d{4}[\s-]?){3}\d{4}\b")),
    ("Telefon", re.compile(r"(?:\+90[\s-]?|\b0)5\d{2}[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}\b")),
    ("TC Kimlik No", re.compile(r"\b[1-9]\d{10}\b")),
)
ETIKET = re.compile(r"\[\[KVKK_\d+\]\]")


class CeviriHatasi(Exception):
    def __init__(self, mesaj: str, kod: int = 502):
        super().__init__(mesaj)
        self.kod = kod


def anahtar() -> str:
    return os.environ.get("GEMINI_API_KEY", "").strip()


def model() -> str:
    return os.environ.get("BIGLO_CEVIRI_MODEL", "gemini-3.1-flash-lite-preview")


def acik() -> bool:
    return bool(anahtar())


def maskele(metin: str) -> tuple[str, dict[str, str], dict[str, int]]:
    """Kişisel verileri etiketlerle değiştirir: (maskeli metin, etiket → değer, tür → adet)."""
    eslesme: dict[str, str] = {}
    sayac: dict[str, int] = {}
    for tur, kalip in HASSAS_KALIPLAR:
        def degistir(m, tur=tur):
            etiket = f"[[KVKK_{len(eslesme) + 1}]]"
            eslesme[etiket] = m.group(0)
            sayac[tur] = sayac.get(tur, 0) + 1
            return etiket
        metin = kalip.sub(degistir, metin)
    return metin, eslesme, sayac


def maske_kaldir(metin: str, eslesme: dict[str, str]) -> str:
    bulunan = ETIKET.findall(metin)
    if sorted(bulunan) != sorted(eslesme):
        raise CeviriHatasi("Çeviride korunan bir alan kayboldu ya da değişti; çeviri verilmedi. Tekrar deneyin.")
    return ETIKET.sub(lambda m: eslesme[m.group(0)], metin)


def gemini_cevir(metin: str, hedef: str) -> str:
    talimat = (f"Translate the user's text into {hedef}. Return only the translation, with no explanations or quotes. "
               "Keep line breaks and formatting. Placeholders like [[KVKK_1]] are protected personal data: "
               "copy each one exactly, unchanged, once.")
    try:
        r = requests.post(API.format(model=model()), headers={"x-goog-api-key": anahtar()}, timeout=ZAMAN_ASIMI_SN,
                          json={"systemInstruction": {"parts": [{"text": talimat}]},
                                "contents": [{"role": "user", "parts": [{"text": metin}]}],
                                "generationConfig": {"temperature": 0.2}})
    except requests.RequestException as e:
        log.warning("Gemini'ye ulaşılamadı: %s", type(e).__name__)
        raise CeviriHatasi("Çeviri servisine ulaşılamadı. Biraz sonra tekrar deneyin.") from e
    if r.status_code != 200:
        log.warning("Gemini çeviri hatası: HTTP %s", r.status_code)
        raise CeviriHatasi(f"Çeviri servisi hata döndürdü ({r.status_code}).")
    try:
        parcalar = r.json()["candidates"][0]["content"]["parts"]
        cikti = "".join(p.get("text", "") for p in parcalar).strip()
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise CeviriHatasi("Çeviri servisi boş ya da okunamayan yanıt döndürdü.") from e
    if not cikti:
        raise CeviriHatasi("Çeviri servisi boş yanıt döndürdü.")
    return cikti


@ceviri_api.route("/api/ceviri")
def durum():
    # Sıra korunsun diye liste (jsonify sözlük anahtarlarını alfabetik sıralar)
    return jsonify({"acik": acik(), "ana_diller": list(ANA_DILLER.items()), "diger_diller": list(DIGER_DILLER.items()),
                    "en_uzun": EN_UZUN})


@ceviri_api.route("/api/ceviri", methods=["POST"])
@kabul_gerekli
def cevir():
    if not acik():
        return jsonify({"error": "Çeviri bu sunucuda kapalı."}), 404
    data = request.get_json(silent=True) or {}
    metin = str(data.get("metin") or "")
    dil = str(data.get("dil") or "").upper()
    if dil not in DILLER:
        return jsonify({"error": "Geçerli bir hedef dil seçin."}), 400
    if not metin.strip():
        return jsonify({"error": "Çevrilecek metin boş."}), 400
    if len(metin) > EN_UZUN:
        return jsonify({"error": f"Metin en çok {EN_UZUN} karakter olabilir; daha kısa bir bölüm seçin."}), 400
    maskeli, eslesme, sayac = maskele(metin)
    try:
        ceviri = maske_kaldir(gemini_cevir(maskeli, f"{DILLER[dil]} ({dil})"), eslesme)
    except CeviriHatasi as e:
        return jsonify({"error": str(e)}), e.kod
    return jsonify({"ceviri": ceviri, "dil": dil, "korunan": sayac})
