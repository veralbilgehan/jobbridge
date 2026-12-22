// Çeviri modülünün sözlük ve parçalama kuralları:  node --test testler/ceviri.test.js
const test = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path');
global.window = global; global.localStorage = { getItem: () => null, setItem() {} };
const kod = fs.readFileSync(path.join(__dirname, '..', 'ceviri', 'UniversalTranslator.js'), 'utf8');
const UT = new Function(kod + ';return window.UniversalTranslator')();
const yap = (ek = {}) => new UT({ varsayilanDil: 'EN', parcala: true, izinli: y => ['Kaydet', 'Vize'].includes(y), sozluk: { en: { Vize: 'Visa', '# yaş': '# years old', 'Dosya %#': 'File #%' } }, ...ek });
test('sözlük servisten önce gelir, sayılar yerine konur', () => {
  assert.deepEqual(yap()._coz(' Vize '), { metin: 'Visa', eksik: [] });
  assert.equal(yap()._coz('Dosya %91').metin, 'File 91%');
});
test('birleşik yazı bölünür, tanınmayan parça servise gitmez', () => {
  assert.equal(yap()._coz('Ayşe Yılmaz · 37 yaş').metin, 'Ayşe Yılmaz · 37 years old');
  assert.deepEqual(yap()._coz('Ayşe Yılmaz: Kaydet').eksik, ['Kaydet']);
  assert.equal(yap()._coz('Ayşe Yılmaz · İzmir'), null);
});
test('seçenek verilmezse eski davranış sürer', () => {
  assert.equal(yap({ parcala: false, sozluk: null })._coz('Vize · 37 yaş'), null);
  assert.deepEqual(yap({ parcala: false, sozluk: null })._coz('Vize').eksik, ['Vize']);
});
test('servisin HTML kaçışları düz yazıya çevrilir', () => {
  const u = yap(); u._harita().set('Kaydet', 'To&#39;liq &amp; A');
  assert.equal(u._coz('Kaydet').metin, "To'liq & A");
});
