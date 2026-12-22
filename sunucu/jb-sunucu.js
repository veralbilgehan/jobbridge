/* jobbridge sunucu köprüsü: sayfanın kullandığı kayıt, dosya ve indirme arayüzünü bu sunucuya bağlar. */
(() => {
  'use strict';
  const dinleyiciler = {};   // col -> [fn]
  const sonVeri = {};        // col -> docs
  let akis = null, hazirBekleyen = [];

  async function istek(yol, govde, ek) {
    const r = await fetch(yol, {
      method: 'POST', credentials: 'same-origin',
      headers: Object.assign({ 'X-JB': '1', 'Content-Type': 'application/json' }, ek && ek.headers),
      body: ek && ek.ham !== undefined ? ek.ham : JSON.stringify(govde || {})
    });
    let d = null; try { d = await r.json(); } catch (_) { }
    if (!r.ok) throw { code: (d && d.hata) || 'ag', status: r.status, guncel: d && d.guncel };
    return d;
  }

  /* Eşzamanlı düzenleme: her kaydın sürümü (_s) vardır. Sunucu eski kopyayı 'cakisma' ile geri çevirirse düzenlemenin
     başladığı kopya bulunur; iki tarafın ayrı ayrı değiştirdiği alanlar birleştirilir. Aynı alan değiştiyse kayıt yapılmaz. */
  const gecmis = new Map();  // "col/id" -> Map(_s -> kayıt), son 8 sürüm; sürümden önceki kayıtlar 0 sayılır
  function hatirla(col, o) {
    if (!o || col === 'mesajlar' || col === 'okunma') return;
    const k = col + '/' + o.id; let m = gecmis.get(k); if (!m) gecmis.set(k, m = new Map());
    m.set(o._s || 0, o); while (m.size > 8) m.delete(m.keys().next().value);
  }
  const nesne = x => !!x && typeof x === 'object' && !Array.isArray(x);
  const bos = x => x === undefined || x === null || x === '';
  const ayni = (a, b) => (bos(a) && bos(b)) || JSON.stringify(a) === JSON.stringify(b);
  function birlestir(temel, benim, onun, yol, cakisan) {
    const r = {};
    for (const k of new Set([...Object.keys(onun), ...Object.keys(benim), ...Object.keys(temel)])) {
      if (k === '_s' || k === 'id') continue;
      const t = temel[k], b = benim[k], o = onun[k]; let v;
      if (ayni(b, t) || ayni(b, o)) v = o;
      else if (ayni(o, t)) v = b;
      else if (nesne(b) && nesne(o) && (nesne(t) || bos(t))) v = birlestir(t || {}, b, o, yol.concat(k), cakisan);
      else { cakisan.push(yol.concat(k).join('.')); v = o; }
      if (v !== undefined) r[k] = v;
    }
    return r;
  }
  async function kaydet(col, id, veri) {
    const temel = (gecmis.get(col + '/' + id) || new Map()).get(veri._s || 0);
    let gonder = veri;
    for (let i = 0; ; i++) {
      try {
        const r = await istek('/api/yaz', { col, id, veri: gonder });
        const son = Object.assign({}, gonder, { id, _s: r._s }); delete son.sifre; delete son.sifreEski;
        hatirla(col, son); return son;
      } catch (e) {
        if (e.code !== 'cakisma' || !e.guncel || !temel || i >= 4) throw e;
        const cakisan = [], b = birlestir(temel, veri, e.guncel, [], cakisan);
        if (cakisan.length) throw { code: 'cakisma', status: 409, alanlar: cakisan };
        gonder = Object.assign(b, { _s: e.guncel._s });
      }
    }
  }

  function anlik(col, docs) {
    return {
      docs: docs.map(o => { const { id, ...v } = o; return { id, data: () => JSON.parse(JSON.stringify(v)) }; }),
      metadata: { fromCache: false }
    };
  }

  function ac() {
    if (akis) akis.close();
    const es = new EventSource('/api/akis');
    akis = es;
    es.onerror = () => window.dispatchEvent(new Event('jb-koptu'));
    es.onopen = () => window.dispatchEvent(new Event('jb-bagli'));
    es.onmessage = e => {
      let m; try { m = JSON.parse(e.data); } catch (_) { return; }
      if (m.docs) { sonVeri[m.col] = m.docs; m.docs.forEach(o => hatirla(m.col, o)); }
      else {  // yalnız değişenler: var olan yerinde yenilenir, yeni olan sona eklenir
        const M = new Map((sonVeri[m.col] || []).map(o => [o.id, o]));
        m.silinen.forEach(id => M.delete(id));
        m.degisen.forEach(o => { M.set(o.id, o); hatirla(m.col, o); });
        sonVeri[m.col] = [...M.values()];
      }
      for (const fn of dinleyiciler[m.col] || []) { try { fn(anlik(m.col, sonVeri[m.col])); } catch (err) { console.error(err); } }
    };
    es.addEventListener('hazir', () => { const L = hazirBekleyen; hazirBekleyen = []; L.forEach(f => f()); });
  }
  const hazirOl = () => new Promise(res => { hazirBekleyen.push(res); setTimeout(res, 8000); });

  const db = {
    collection(col) {
      return {
        doc(id) {
          return {
            set: veri => kaydet(col, id, veri),
            delete: () => istek('/api/sil', { col, id })
          };
        },
        onSnapshot(fn) {
          (dinleyiciler[col] = dinleyiciler[col] || []).push(fn);
          if (sonVeri[col]) fn(anlik(col, sonVeri[col]));
          return () => { dinleyiciler[col] = (dinleyiciler[col] || []).filter(f => f !== fn); };
        }
      };
    }
  };

  const assets = {
    upload: (dosya, o) => istek('/api/dosya', null, {
      ham: dosya,
      headers: { 'Content-Type': (o && o.type) || dosya.type, 'X-Dosya-Ad': encodeURIComponent(dosya.name || 'dosya') }
    }),
    delete: id => istek('/api/dosya-sil', { id }).then(() => ({ deleted: true }))
  };

  const downloads = {
    async save({ filename, data }) {
      const u = URL.createObjectURL(new Blob([data], { type: 'application/json' }));
      const a = document.createElement('a'); a.href = u; a.download = filename;
      document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 3000);
    }
  };

  window.claude = {
    use: async ad => {
      if (ad === 'db') { if (!akis) ac(); return db; }
      if (ad === 'assets') return assets;
      if (ad === 'downloads') return downloads;
      return null;
    }
  };

  window.JB = {
    sunucu: true,
    async ben() {
      try { const r = await fetch('/api/ben', { credentials: 'same-origin' }); return r.ok ? await r.json() : null; } catch (_) { return null; }
    },
    async giris(ulke, kullanici, ozet) {
      const o = await istek('/api/giris', { ulke, kullanici, ozet });
      const h = hazirOl(); ac(); await h;
      return o;
    },
    async cikis() {
      try { await istek('/api/cikis', {}); } catch (_) { }
      const h = hazirOl(); ac(); await h;
    }
  };
})();
