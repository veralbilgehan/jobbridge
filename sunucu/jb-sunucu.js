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
    if (!r.ok) throw { code: (d && d.hata) || 'ag', status: r.status };
    return d;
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
    es.onmessage = e => {
      let m; try { m = JSON.parse(e.data); } catch (_) { return; }
      sonVeri[m.col] = m.docs;
      for (const fn of dinleyiciler[m.col] || []) { try { fn(anlik(m.col, m.docs)); } catch (err) { console.error(err); } }
    };
    es.addEventListener('hazir', () => { const L = hazirBekleyen; hazirBekleyen = []; L.forEach(f => f()); });
  }
  const hazirOl = () => new Promise(res => { hazirBekleyen.push(res); setTimeout(res, 8000); });

  const db = {
    collection(col) {
      return {
        doc(id) {
          return {
            set: veri => istek('/api/yaz', { col, id, veri }),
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
