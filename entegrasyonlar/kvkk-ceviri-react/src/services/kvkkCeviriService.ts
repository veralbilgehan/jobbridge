import { GoogleGenAI } from '@google/genai';

const MODEL_NAME = 'gemini-3.1-flash-lite-preview';

interface HassasDesen {
  tur: string;
  regex: RegExp;
}

// Sıra önemli: daha uzun/özgül desenler önce maskelenir.
const HASSAS_DESENLER: HassasDesen[] = [
  { tur: 'E-posta', regex: /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g },
  { tur: 'IBAN', regex: /\bTR\d{2}(?:\s?\d{4}){5}\s?\d{2}\b/gi },
  { tur: 'Kart No', regex: /\b(?:\d{4}[\s-]?){3}\d{4}\b/g },
  { tur: 'Telefon', regex: /(?:\+90[\s-]?|\b0)5\d{2}[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}\b/g },
  { tur: 'TC Kimlik No', regex: /\b[1-9]\d{10}\b/g },
];

export interface MaskeSonucu {
  maskeliMetin: string;
  eslesmeler: Map<string, string>;
  turSayilari: Record<string, number>;
}

export function hassasAlanlariMaskele(metin: string): MaskeSonucu {
  const eslesmeler = new Map<string, string>();
  const turSayilari: Record<string, number> = {};
  let maskeliMetin = metin;

  for (const { tur, regex } of HASSAS_DESENLER) {
    maskeliMetin = maskeliMetin.replace(regex, (deger) => {
      const token = `[[KVKK_${eslesmeler.size + 1}]]`;
      eslesmeler.set(token, deger);
      turSayilari[tur] = (turSayilari[tur] ?? 0) + 1;
      return token;
    });
  }

  return { maskeliMetin, eslesmeler, turSayilari };
}

function maskeyiKaldir(metin: string, eslesmeler: Map<string, string>): string {
  let sonuc = metin;
  for (const [token, deger] of eslesmeler) {
    if (!sonuc.includes(token)) {
      throw new Error('Çeviri sırasında korunan bir alan kayboldu. Lütfen tekrar deneyin.');
    }
    sonuc = sonuc.split(token).join(deger);
  }
  return sonuc;
}

function getAiClient() {
  const apiKey = import.meta.env.VITE_GEMINI_API_KEY?.trim();
  if (!apiKey || !/^AIza[A-Za-z0-9_-]{20,}$/.test(apiKey)) {
    throw new Error('Geçerli bir VITE_GEMINI_API_KEY tanımlı değil. .env dosyasını kontrol edin.');
  }
  return new GoogleGenAI({ apiKey });
}

export interface CeviriSonucu {
  ceviri: string;
  turSayilari: Record<string, number>;
}

export async function kvkkKorumaliCevir(metin: string, hedefDil: string): Promise<CeviriSonucu> {
  const { maskeliMetin, eslesmeler, turSayilari } = hassasAlanlariMaskele(metin);

  const response = await getAiClient().models.generateContent({
    model: MODEL_NAME,
    contents: maskeliMetin,
    config: {
      systemInstruction:
        `Translate the user's text into ${hedefDil}. ` +
        'Return only the translation, with no explanations or quotes. ' +
        'Keep line breaks and formatting. ' +
        'Placeholders like [[KVKK_1]] are protected personal data: copy each one exactly, unchanged, once.',
      temperature: 0.2,
    },
  });

  const ham = response.text?.trim();
  if (!ham) {
    throw new Error('Gemini boş yanıt döndürdü.');
  }

  return { ceviri: maskeyiKaldir(ham, eslesmeler), turSayilari };
}
