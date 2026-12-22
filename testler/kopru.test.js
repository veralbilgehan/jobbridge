// Tarayıcı köprüsünün birleştirme testleri. Çalıştırma:  node --test testler/kopru.test.js
const test = require('node:test'), assert = require('node:assert'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const kod = fs.readFileSync(path.join(__dirname, '../sunucu/jb-sunucu.js'), 'utf8');

async function kur(kayit) {
  let sunucu = structuredClone(kayit), es;
  const w = { console, setTimeout, structuredClone,
    EventSource: class { constructor() { es = this; } addEventListener() { } close() { } },
    fetch: async (yol, o) => {
      const { veri } = JSON.parse(o.body);
      if ((veri._s || 0) !== (sunucu._s || 0)) return { ok: false, status: 409, json: async () => ({ hata: 'cakisma', guncel: structuredClone(sunucu) }) };
      sunucu = { ...veri, id: sunucu.id, _s: (sunucu._s || 0) + 1 };
      return { ok: true, status: 200, json: async () => ({ tamam: true, _s: sunucu._s }) };
    } };
  w.window = w; vm.runInNewContext(kod, w);
  const db = await w.claude.use('db');
  es.onmessage({ data: JSON.stringify({ col: 'adaylar', docs: [kayit] }) });
  return { set: v => db.collection('adaylar').doc(kayit.id).set(v), son: () => sunucu, disaridan: d => { sunucu = { ...sunucu, ...d, _s: (sunucu._s || 0) + 1 }; } };
}
const A = { id: 'a1', _s: 1, telefon: '1', meslek: 'Aşçı', evrak: { x: false }, liste: ['a'] };

test('ayrı alanlardaki değişiklikler birleşir', async () => {
  const k = await kur(A); k.disaridan({ telefon: '2' });
  const { id, ...v } = A; await k.set({ ...v, meslek: 'Garson' });
  assert.equal(k.son().telefon, '2'); assert.equal(k.son().meslek, 'Garson');
});
test('sürüm numarası olmayan eski kayıtlar da birleşir', async () => {
  const { _s, ...eski } = A, k = await kur(eski); k.disaridan({ telefon: '2' });
  await k.set({ ...eski, meslek: 'Garson' });
  assert.equal(k.son().telefon, '2'); assert.equal(k.son().meslek, 'Garson');
});
test('aynı alan değiştiyse kayıt yapılmaz', async () => {
  const k = await kur(A); k.disaridan({ telefon: '2' });
  await assert.rejects(k.set({ ...A, telefon: '3' }), e => e.code === 'cakisma' && e.alanlar[0] === 'telefon');
  assert.equal(k.son().telefon, '2');
});
test('art arda işaretlenen belgeler birbirini silmez', async () => {
  const k = await kur(A);
  await Promise.all([k.set({ ...A, evrak: { x: true } }), k.set({ ...A, evrak: { x: false, y: true } })]);
  assert.deepEqual(JSON.parse(JSON.stringify(k.son().evrak)), { x: true, y: true });
});
test('iki tarafta değişen liste sessizce birleştirilmez', async () => {
  const k = await kur(A); k.disaridan({ liste: ['a', 'b'] });
  await assert.rejects(k.set({ ...A, liste: ['a', 'c'] }), e => e.code === 'cakisma');
});
test('başlangıç kopyası bilinmiyorsa birleştirme denenmez', async () => {
  const k = await kur(A); k.disaridan({ telefon: '2' });
  await assert.rejects(k.set({ ...A, _s: undefined, meslek: 'Garson' }), e => e.code === 'cakisma');
});
