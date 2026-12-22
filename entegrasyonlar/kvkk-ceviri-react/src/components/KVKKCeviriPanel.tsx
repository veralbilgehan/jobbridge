import React, { useState } from 'react';
import { Languages, ShieldCheck, Lock, ChevronDown, Loader2, Copy, AlertTriangle } from 'lucide-react';
import { kvkkKorumaliCevir } from '../services/kvkkCeviriService';

interface Dil {
  kod: string;
  ad: string;
}

const ANA_DILLER: Dil[] = [
  { kod: 'TR', ad: 'Türkçe' },
  { kod: 'EN', ad: 'English' },
  { kod: 'DE', ad: 'Deutsch' },
  { kod: 'FR', ad: 'Français' },
];

const DIGER_DILLER: Dil[] = [
  { kod: 'AR', ad: 'العربية (Arapça)' },
  { kod: 'AZ', ad: 'Azərbaycanca' },
  { kod: 'BG', ad: 'Български (Bulgarca)' },
  { kod: 'ES', ad: 'Español (İspanyolca)' },
  { kod: 'FA', ad: 'فارسی (Farsça)' },
  { kod: 'IT', ad: 'Italiano (İtalyanca)' },
  { kod: 'KA', ad: 'ქართული (Gürcüce)' },
  { kod: 'NL', ad: 'Nederlands (Felemenkçe)' },
  { kod: 'PL', ad: 'Polski (Lehçe)' },
  { kod: 'PT', ad: 'Português (Portekizce)' },
  { kod: 'RO', ad: 'Română (Rumence)' },
  { kod: 'RU', ad: 'Русский (Rusça)' },
  { kod: 'UK', ad: 'Українська (Ukraynaca)' },
  { kod: 'ZH', ad: '中文 (Çince)' },
];

const TUM_DILLER = [...ANA_DILLER, ...DIGER_DILLER];

const KVKK_UYARI: Record<string, string> = {
  TR: 'KVKK Korumalı: Hassas alanlar çevrilmez',
  EN: 'KVKK Protected: Sensitive fields will not be translated',
  DE: 'KVKK-geschützt: Sensible Felder werden nicht übersetzt',
  FR: 'Protégé KVKK : les champs sensibles ne seront pas traduits',
};

const STORAGE_KEY = 'kvkk-ceviri-dil';

function kayitliDiliOku(): string {
  try {
    const kod = localStorage.getItem(STORAGE_KEY);
    if (kod && TUM_DILLER.some((d) => d.kod === kod)) return kod;
  } catch {
    // ignore storage failures
  }
  return 'TR';
}

const KVKKCeviriPanel: React.FC = () => {
  const [seciliDil, setSeciliDil] = useState<string>(kayitliDiliOku);
  const [kaynakMetin, setKaynakMetin] = useState('');
  const [ceviri, setCeviri] = useState('');
  const [korunanlar, setKorunanlar] = useState<Record<string, number>>({});
  const [yukleniyor, setYukleniyor] = useState(false);
  const [hata, setHata] = useState<string | null>(null);
  const [kopyalandi, setKopyalandi] = useState(false);

  const dilSec = (kod: string) => {
    setSeciliDil(kod);
    try {
      localStorage.setItem(STORAGE_KEY, kod);
    } catch {
      // ignore storage failures
    }
  };

  const cevir = async () => {
    if (!kaynakMetin.trim()) return;
    setHata(null);
    setCeviri('');
    setKorunanlar({});
    setYukleniyor(true);
    try {
      const sonuc = await kvkkKorumaliCevir(kaynakMetin, `${seciliDilAdi} (${seciliDil})`);
      setCeviri(sonuc.ceviri);
      setKorunanlar(sonuc.turSayilari);
    } catch (err) {
      setHata(err instanceof Error ? err.message : 'Çeviri yapılamadı.');
    } finally {
      setYukleniyor(false);
    }
  };

  const kopyala = async () => {
    try {
      await navigator.clipboard.writeText(ceviri);
      setKopyalandi(true);
      setTimeout(() => setKopyalandi(false), 1500);
    } catch {
      // ignore clipboard failures
    }
  };

  const seciliDilAdi = TUM_DILLER.find((d) => d.kod === seciliDil)?.ad ?? seciliDil;
  const digerDilSecili = DIGER_DILLER.some((d) => d.kod === seciliDil);

  return (
    <div className="bg-slate-900 rounded-2xl p-5 text-white max-w-xl">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Languages className="w-5 h-5 text-blue-400" />
          <h3 className="font-semibold">KVKK Korumalı Çeviri</h3>
        </div>
        <span className="inline-flex items-center gap-1 text-xs font-semibold text-amber-300 bg-amber-500/10 border border-amber-500/40 rounded-full px-2.5 py-1">
          <ShieldCheck className="w-3.5 h-3.5" />
          Aktif
        </span>
      </div>

      <p className="text-xs uppercase tracking-wide text-slate-400 mb-2">
        Seçilen dil: <span className="text-white font-semibold normal-case">{seciliDil} · {seciliDilAdi}</span>
      </p>

      <div className="grid grid-cols-4 gap-2 mb-3">
        {ANA_DILLER.map((dil) => (
          <button
            key={dil.kod}
            type="button"
            onClick={() => dilSec(dil.kod)}
            aria-pressed={seciliDil === dil.kod}
            title={dil.ad}
            className={`py-2.5 rounded-xl text-sm font-bold transition-colors ${
              seciliDil === dil.kod
                ? 'bg-blue-600 text-white'
                : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
            }`}
          >
            {dil.kod}
          </button>
        ))}
      </div>

      <label htmlFor="kvkk-diger-dil" className="block text-xs text-slate-400 mb-1">
        Diğer diller
      </label>
      <div className="relative mb-4">
        <select
          id="kvkk-diger-dil"
          value={digerDilSecili ? seciliDil : ''}
          onChange={(e) => e.target.value && dilSec(e.target.value)}
          className={`w-full appearance-none rounded-xl px-3 py-2.5 pr-9 text-sm bg-slate-800 border focus:outline-none focus:ring-2 focus:ring-blue-500 ${
            digerDilSecili ? 'border-blue-500 text-white' : 'border-slate-700 text-slate-300'
          }`}
        >
          <option value="">Dil seçin…</option>
          {DIGER_DILLER.map((dil) => (
            <option key={dil.kod} value={dil.kod}>
              {dil.kod} · {dil.ad}
            </option>
          ))}
        </select>
        <ChevronDown className="w-4 h-4 text-slate-400 absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none" />
      </div>

      <div className="flex items-start gap-2 rounded-xl border border-amber-700/60 bg-amber-900/30 px-3 py-2.5 text-sm text-amber-300">
        <Lock className="w-4 h-4 mt-0.5 shrink-0" />
        <span>{KVKK_UYARI[seciliDil] ?? KVKK_UYARI.EN}</span>
      </div>

      <label htmlFor="kvkk-kaynak-metin" className="block text-xs text-slate-400 mt-4 mb-1">
        Çevrilecek metin
      </label>
      <textarea
        id="kvkk-kaynak-metin"
        rows={4}
        value={kaynakMetin}
        onChange={(e) => setKaynakMetin(e.target.value)}
        placeholder="Metni buraya yapıştırın. TC kimlik no, IBAN, telefon, e-posta ve kart numaraları Gemini'ye gönderilmez."
        className="w-full rounded-xl px-3 py-2.5 text-sm bg-slate-800 border border-slate-700 text-white placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500 resize-y"
      />
      <button
        type="button"
        onClick={cevir}
        disabled={yukleniyor || !kaynakMetin.trim()}
        className="mt-2 w-full inline-flex items-center justify-center gap-2 py-2.5 rounded-xl text-sm font-semibold bg-blue-600 hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {yukleniyor && <Loader2 className="w-4 h-4 animate-spin" />}
        {yukleniyor ? 'Çevriliyor…' : `${seciliDil} diline çevir`}
      </button>

      {hata && (
        <div className="mt-3 flex items-start gap-2 rounded-xl border border-red-700/60 bg-red-900/30 px-3 py-2.5 text-sm text-red-300">
          <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
          <span>{hata}</span>
        </div>
      )}

      {ceviri && (
        <div className="mt-3">
          <div className="flex items-center justify-between mb-1">
            <span className="text-xs text-slate-400">Çeviri ({seciliDil})</span>
            <button
              type="button"
              onClick={kopyala}
              className="inline-flex items-center gap-1 text-xs text-slate-300 hover:text-white"
            >
              <Copy className="w-3.5 h-3.5" />
              {kopyalandi ? 'Kopyalandı' : 'Kopyala'}
            </button>
          </div>
          <div className="whitespace-pre-wrap rounded-xl bg-slate-800 border border-slate-700 px-3 py-2.5 text-sm">
            {ceviri}
          </div>
          {Object.keys(korunanlar).length > 0 && (
            <p className="mt-2 text-xs text-amber-300">
              Korunan alanlar (Gemini'ye gönderilmedi):{' '}
              {Object.entries(korunanlar).map(([tur, adet]) => `${tur} ×${adet}`).join(', ')}
            </p>
          )}
        </div>
      )}
    </div>
  );
};

export default KVKKCeviriPanel;
