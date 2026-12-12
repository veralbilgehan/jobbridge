/**
 * UniversalTranslator SDK v2.1 — evrensel sayfa çeviri modülü (UMD)
 * Web, React/Vue, Electron/Tauri, Android/iOS/Flutter WebView ve tarayıcı eklentilerinde çalışır.
 *
 * Kipler:
 *   'yerinde' (varsayılan): sayfadaki yazılar (düğmeler, başlıklar, etiketler, placeholder/title) yerinde çevrilir;
 *                           "Orijinal" ile hepsi eski haline döner. Uygulamalar için uygundur.
 *   'alt':                  her paragrafın altına çeviri kutusu eklenir (çift dilli okuma). Makaleler için uygundur.
 *
 * Servisler:
 *   'sunucu'   : backendUrl'e POST {metinler, kaynak, hedef} → {ceviriler}. Anahtar sunucuda kalır (önerilen).
 *   'gemini'   : Google Gemini doğrudan (apiKey sayfada görünür; yalnız kendi cihazınızda/eklentide kullanın).
 *   'ucretsiz' : MyMemory ücretsiz servisi, anahtarsız (günlük kota düşük, kalite değişken).
 *
 * Kullanım:  window.cevirici = new UniversalTranslator({ servis: 'sunucu', backendUrl: '/api/cevir' }).baslat();
 * Metotlar:  toggle(), ac(), kapat(), dilDegistir('EN'), onbellegiTemizle(), yokEt()
 * Çevrilmesin: öğeye translate="no" ya da class="notranslate" verin, haric seçeneğine seçici ekleyin
 *              ya da izinli(yazi) işleviyle yalnız izin verilen yazıları çevirin.
 */
(function (root, factory) {
  if (typeof define === 'function' && define.amd) define([], factory);
  else if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.UniversalTranslator = factory();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var DILLER = [
    { ad: 'Türkçe', kod: 'TR', iso: 'tr' },
    { ad: 'English', kod: 'EN', iso: 'en' },
    { ad: 'Bahasa Indonesia', kod: 'ID', iso: 'id' },
    { ad: 'Filipino', kod: 'TL', iso: 'tl' },
    { ad: 'Oʻzbekcha', kod: 'UZ', iso: 'uz' },
    { ad: 'Türkmençe', kod: 'TK', iso: 'tk' },
    { ad: 'Кыргызча', kod: 'KY', iso: 'ky' },
    { ad: 'Қазақша', kod: 'KK', iso: 'kk' },
    { ad: 'Azərbaycanca', kod: 'AZ', iso: 'az' },
    { ad: 'Русский', kod: 'RU', iso: 'ru' },
    { ad: 'Deutsch', kod: 'DE', iso: 'de' },
    { ad: 'Français', kod: 'FR', iso: 'fr' },
    { ad: 'Español', kod: 'ES', iso: 'es' },
    { ad: 'Italiano', kod: 'IT', iso: 'it' },
    { ad: 'Português', kod: 'PT', iso: 'pt' },
    { ad: 'Nederlands', kod: 'NL', iso: 'nl' },
    { ad: 'Polski', kod: 'PL', iso: 'pl' },
    { ad: 'Українська', kod: 'UK', iso: 'uk' },
    { ad: 'Ελληνικά', kod: 'EL', iso: 'el' },
    { ad: 'Svenska', kod: 'SV', iso: 'sv' },
    { ad: 'العربية', kod: 'AR', iso: 'ar' },
    { ad: 'فارسی', kod: 'FA', iso: 'fa' },
    { ad: 'اردو', kod: 'UR', iso: 'ur' },
    { ad: 'हिन्दी', kod: 'HI', iso: 'hi' },
    { ad: 'বাংলা', kod: 'BN', iso: 'bn' },
    { ad: 'नेपाली', kod: 'NE', iso: 'ne' },
    { ad: 'Tiếng Việt', kod: 'VI', iso: 'vi' },
    { ad: 'ไทย', kod: 'TH', iso: 'th' },
    { ad: '日本語', kod: 'JA', iso: 'ja' },
    { ad: '한국어', kod: 'KO', iso: 'ko' },
    { ad: '中文', kod: 'ZH', iso: 'zh-CN' }
  ];
  var SAG_SOL = { AR: 1, FA: 1, UR: 1 };
  var K_DIL = 'ut_secili_dil', K_DURUM = 'ut_otomatik_aktif', K_ONBELLEK = 'ut_onbellek_';
  var ATTR = ['placeholder', 'title', 'aria-label'];
  var HARIC = 'script,style,noscript,textarea,code,pre,svg,[contenteditable=""],[contenteditable="true"],[translate="no"],.notranslate,#ut-panel';
  var HARF = /[A-Za-zÀ-ɏͰ-ϿЀ-ӿ؀-ۿऀ-ॿঀ-৿฀-๿぀-ヿ一-鿿가-힯]/;
  // Kişisel veri gibi görünen yazılar (TC, telefon, IBAN, e-posta) çeviri servisine hiç gönderilmez.
  var KISISEL = /\d{5,}|@|\bTR\d{2}\b|^\+?[\d\s().-]{7,}$/;
  // Kısa kodlar (TR, ID, PDF, CV) çevrilmez.
  var KOD = /^[A-Z0-9]{1,4}$/;

  function oku(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function yaz(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function bol(dizi, n) { var r = []; for (var i = 0; i < dizi.length; i += n) r.push(dizi.slice(i, i + n)); return r; }

  function UniversalTranslator(s) {
    s = s || {};
    var kayitli = oku(K_DIL);
    this.ayarlar = {
      servis: s.servis || 'sunucu',
      apiKey: s.apiKey || '',
      geminiModel: s.geminiModel || 'gemini-2.5-flash',
      backendUrl: s.backendUrl || '/api/cevir',
      basliklar: s.basliklar || {},
      kaynakDil: (s.kaynakDil || 'TR').toUpperCase(),
      varsayilanDil: (kayitli || s.varsayilanDil || 'EN').toUpperCase(),
      kip: s.kip || 'yerinde',
      panelGoster: s.panelGoster !== false,
      durumuHatirla: s.durumuHatirla !== false,
      paketBoyutu: s.paketBoyutu || 40,
      seciciler: s.seciciler || 'p, h1, h2, h3, h4, li, blockquote',
      haric: s.haric ? HARIC + ',' + s.haric : HARIC,
      zIndex: s.zIndex || 2147483000,
      renk: s.renk || '#1c0ba4',
      metinler: Object.assign({ cevir: 'Çevir', orijinal: 'Orijinal', cevriliyor: 'Çevriliyor…', dil: 'Dil', hata: 'Çeviri şu an yapılamadı', kota: 'Ücretsiz çeviri kotası doldu' }, s.metinler || {}),
      bildir: s.bildir || null,
      // izinli(yazi) → true ise çevrilir. Örn. yalnız uygulamanın kendi kodunda geçen yazılar (kayıtlardaki ad, firma vb. gönderilmez).
      izinli: typeof s.izinli === 'function' ? s.izinli : null
    };
    this._izinler = new Map();
    this.aktifMi = false;
    this.seciliDil = DILLER.find(function (d) { return d.kod === this.ayarlar.varsayilanDil; }, this) || DILLER[1];
    this.kaynak = DILLER.find(function (d) { return d.kod === this.ayarlar.kaynakDil; }, this) || DILLER[0];
    this.orj = new Map();      // metin düğümü → orijinal yazı
    this.konan = new WeakMap(); // metin düğümü → bizim koyduğumuz yazı
    this.orjAttr = new Map();  // öğe → {özellik: orijinal}
    this.onbellek = {};        // dil → Map(orijinal → çeviri)
    this.bekleyen = new Set();
    this.zaman = null;
    this.islem = 0;
    this.observer = null;
  }

  var P = UniversalTranslator.prototype;
  UniversalTranslator.DILLER = DILLER;

  P.baslat = function () {
    if (typeof document === 'undefined' || document.getElementById('ut-panel')) return this;
    this._stil();
    if (this.ayarlar.panelGoster) this._panel();
    if (this.ayarlar.durumuHatirla && oku(K_DURUM) === 'evet') this.ac();
    return this;
  };

  P.toggle = function () { return this.aktifMi ? this.kapat() : this.ac(); };

  P.ac = function () {
    this.aktifMi = true;
    if (this.ayarlar.durumuHatirla) yaz(K_DURUM, 'evet');
    this._dugme();
    if (this.ayarlar.kip === 'alt') {
      document.querySelectorAll('.ut-ceviri-kutusu').forEach(function (k) { k.classList.remove('ut-gizli'); });
      this._izle();
      return this._altCevir();
    }
    this._yon();
    this._izle();
    return this._gecis(document.body);
  };

  P.kapat = function () {
    this.aktifMi = false;
    if (this.ayarlar.durumuHatirla) yaz(K_DURUM, 'hayir');
    clearTimeout(this.zaman);
    this.bekleyen.clear();
    if (this._soz) { this._soz.r(); this._soz = null; }
    if (this.observer) { this.observer.disconnect(); this.observer = null; }
    if (this.ayarlar.kip === 'alt') {
      document.querySelectorAll('.ut-ceviri-kutusu').forEach(function (k) { k.classList.add('ut-gizli'); });
    } else this._geriAl();
    document.documentElement.removeAttribute('data-ut-dil');
    this._dugme();
    return Promise.resolve();
  };

  P.dilDegistir = function (kod) {
    var d = DILLER.find(function (x) { return x.kod === String(kod).toUpperCase(); });
    if (!d) return Promise.resolve();
    this.seciliDil = d;
    yaz(K_DIL, d.kod);
    var sec = document.getElementById('ut-dil');
    if (sec) sec.value = d.kod;
    if (!this.aktifMi) return Promise.resolve();
    if (this.ayarlar.kip === 'alt') { this.onbellegiTemizle(); return this._altCevir(); }
    this._geriAl();
    this._yon();
    return this._gecis(document.body);
  };

  P.onbellegiTemizle = function () {
    document.querySelectorAll('.ut-ceviri-kutusu').forEach(function (el) { el.remove(); });
    document.querySelectorAll('[data-ut-durum]').forEach(function (el) { delete el.dataset.utDurum; });
  };

  P.yokEt = function () {
    this.kapat();
    var p = document.getElementById('ut-panel'); if (p) p.remove();
    var st = document.getElementById('ut-styles'); if (st) st.remove();
  };

  // ---------- yerinde kip ----------
  P._yon = function () {
    document.documentElement.setAttribute('data-ut-dil', this.seciliDil.iso);
  };

  P._harita = function () {
    var k = this.seciliDil.iso;
    if (!this.onbellek[k]) {
      var m = new Map();
      try { var j = JSON.parse(oku(K_ONBELLEK + k) || '{}'); Object.keys(j).forEach(function (a) { m.set(a, j[a]); }); } catch (e) {}
      this.onbellek[k] = m;
    }
    return this.onbellek[k];
  };

  P._kaydet = function () {
    var k = this.seciliDil.iso, m = this.onbellek[k];
    if (!m) return;
    var o = {}, n = 0;
    m.forEach(function (v, a) { if (n++ < 3000) o[a] = v; });
    yaz(K_ONBELLEK + k, JSON.stringify(o));
  };

  P._uygun = function (t) {
    var s = t.trim();
    if (!(s.length > 1 && s.length <= 500 && HARF.test(s) && !KISISEL.test(s) && !KOD.test(s))) return false;
    var f = this.ayarlar.izinli;
    if (!f) return true;
    var c = this._izinler.get(s);
    if (c === undefined) { c = !!f(s); this._izinler.set(s, c); }
    return c;
  };

  // Kökün altındaki metin düğümlerini ve özellikleri bulur; önbellekte olanı hemen koyar, olmayanı kuyruğa alır.
  P._gecis = function (kok) {
    if (!this.aktifMi || !kok || this.seciliDil.kod === this.kaynak.kod) return Promise.resolve();
    var self = this, harita = this._harita(), haric = this.ayarlar.haric;
    var w = document.createTreeWalker(kok, NodeFilter.SHOW_TEXT, null), n;
    while ((n = w.nextNode())) {
      var v = n.nodeValue;
      if (self.konan.get(n) === v) continue;
      var ust = n.parentElement;
      if (!ust || ust.closest(haric) || !self._uygun(v)) continue;
      self.orj.set(n, v);
      var a = v.trim(), c = harita.get(a);
      if (c == null) self.bekleyen.add(a); else if (c) self._koy(n, v, c);
    }
    var el = kok.nodeType === 1 ? [kok] : [];
    el = el.concat(Array.prototype.slice.call(kok.querySelectorAll ? kok.querySelectorAll('[placeholder],[title],[aria-label]') : []));
    el.forEach(function (e) {
      if (e.closest(haric)) return;
      ATTR.forEach(function (at) {
        var v = e.getAttribute(at);
        if (v == null) return;
        var kayit = self.orjAttr.get(e) || {};
        if (kayit['_' + at] === v) return;           // zaten bizim çevirimiz
        if (!self._uygun(v)) return;
        kayit[at] = v; self.orjAttr.set(e, kayit);
        var c = harita.get(v.trim());
        if (c == null) self.bekleyen.add(v.trim()); else if (c) { kayit['_' + at] = c; e.setAttribute(at, c); }
      });
    });
    return this._kuyruk();
  };

  P._koy = function (n, v, c) {
    var bas = v.match(/^\s*/)[0], son = v.match(/\s*$/)[0], yeni = bas + c + son;
    this.konan.set(n, yeni);
    if (n.nodeValue !== yeni) n.nodeValue = yeni;
  };

  P._kuyruk = function () {
    var self = this;
    if (!this.bekleyen.size) return this._soz ? this._soz.p : Promise.resolve();
    if (!this._soz) { var s = {}; s.p = new Promise(function (r) { s.r = r; }); this._soz = s; }
    clearTimeout(this.zaman);
    this.zaman = setTimeout(function () {
      var s = self._soz; self._soz = null;
      self._gonder().then(s.r, s.r);
    }, 250);
    return this._soz.p;
  };

  P._gonder = function () {
    var self = this, liste = Array.from(this.bekleyen), dil = this.seciliDil.iso, no = ++this.islem;
    this.bekleyen.clear();
    if (!liste.length || !this.aktifMi) return Promise.resolve();
    if (Date.now() < (this._bekle || 0)) return Promise.resolve(); // kota doldu: bir süre yeniden sorma
    this._yukleniyor(true);
    var harita = this._harita(), hataVar = false, kota = false;
    var paketler = bol(liste, this.ayarlar.paketBoyutu);
    var sira = Promise.resolve();
    paketler.forEach(function (p) {
      sira = sira.then(function () {
        if (!self.aktifMi || self.seciliDil.iso !== dil) return;
        return self._cevir(p).then(function (r) {
          if (r.kota) kota = true;
          p.forEach(function (a, i) { if (r.ceviriler[i] != null) harita.set(a, String(r.ceviriler[i]).trim()); });
          self._uygula();
        }, function (e) { hataVar = true; if (window.console) console.warn('[UniversalTranslator]', e); });
      });
    });
    return sira.then(function () {
      self._kaydet();
      if (no === self.islem) self._yukleniyor(false);
      if (kota) { self._bekle = Date.now() + 5 * 60 * 1000; self._bildir(self.ayarlar.metinler.kota); }
      else if (hataVar) self._bildir(self.ayarlar.metinler.hata);
    });
  };

  // Gelen çevirileri bekleyen düğümlere uygular.
  P._uygula = function () {
    if (!this.aktifMi) return;
    var self = this, harita = this._harita();
    this.orj.forEach(function (v, n) {
      if (!n.isConnected) { self.orj.delete(n); return; }
      if (self.konan.get(n) === n.nodeValue) return;
      if (n.nodeValue !== v) return;
      var c = harita.get(v.trim());
      if (c) self._koy(n, v, c);
    });
    this.orjAttr.forEach(function (k, e) {
      if (!e.isConnected) { self.orjAttr.delete(e); return; }
      ATTR.forEach(function (at) {
        if (k[at] == null || e.getAttribute(at) !== k[at]) return;
        var c = harita.get(k[at].trim());
        if (c) { k['_' + at] = c; e.setAttribute(at, c); }
      });
    });
  };

  P._geriAl = function () {
    var self = this;
    this.orj.forEach(function (v, n) { if (n.isConnected && self.konan.get(n) === n.nodeValue) n.nodeValue = v; });
    this.orj.clear();
    this.konan = new WeakMap();
    this.orjAttr.forEach(function (k, e) {
      ATTR.forEach(function (at) { if (k[at] != null && e.getAttribute(at) === k['_' + at]) e.setAttribute(at, k[at]); });
    });
    this.orjAttr.clear();
  };

  P._izle = function () {
    if (this.observer || typeof MutationObserver === 'undefined') return;
    var self = this;
    this.observer = new MutationObserver(function (kayitlar) {
      if (!self.aktifMi) return;
      if (self.ayarlar.kip === 'alt') { clearTimeout(self.zaman); self.zaman = setTimeout(function () { self._altCevir(); }, 800); return; }
      // Önbellekteki çeviriler ekran çizilmeden konur (titreme olmaz); yenileri kuyruğa girer.
      kayitlar.forEach(function (k) {
        if (k.type === 'childList') k.addedNodes.forEach(function (d) { if (d.nodeType === 1 || d.nodeType === 3) self._gecis(d.nodeType === 3 ? d.parentNode : d); });
        else if (k.type === 'characterData') { if (k.target.parentNode) self._gecis(k.target.parentNode); }
        else if (k.type === 'attributes') self._gecis(k.target);
      });
    });
    this.observer.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTR });
  };

  // ---------- alt (çift dilli) kip ----------
  P._altCevir = function () {
    var self = this;
    if (!this.aktifMi || this.seciliDil.kod === this.kaynak.kod) return Promise.resolve();
    var hedef = Array.from(document.querySelectorAll(this.ayarlar.seciciler)).filter(function (el) {
      return !el.dataset.utDurum && !el.closest('.ut-ceviri-kutusu') && !el.closest(self.ayarlar.haric) && self._uygun(el.innerText || '');
    });
    if (!hedef.length) return Promise.resolve();
    this._yukleniyor(true);
    var sira = Promise.resolve();
    bol(hedef, this.ayarlar.paketBoyutu).forEach(function (p) {
      sira = sira.then(function () {
        if (!self.aktifMi) return;
        p.forEach(function (el) { el.dataset.utDurum = 'bekliyor'; });
        return self._cevir(p.map(function (el) { return el.innerText.trim(); })).then(function (r) {
          p.forEach(function (el, i) {
            if (!r.ceviriler[i]) { delete el.dataset.utDurum; return; }
            el.dataset.utDurum = 'tamam';
            var d = document.createElement('div');
            d.className = 'ut-ceviri-kutusu';
            d.setAttribute('translate', 'no');
            d.lang = self.seciliDil.iso;
            if (SAG_SOL[self.seciliDil.kod]) d.dir = 'rtl';
            d.innerText = String(r.ceviriler[i]).trim();
            el.insertAdjacentElement('afterend', d);
          });
        }, function () { p.forEach(function (el) { delete el.dataset.utDurum; }); self._bildir(self.ayarlar.metinler.hata); });
      });
    });
    return sira.then(function () { self._yukleniyor(false); });
  };

  // ---------- servisler ----------
  P._cevir = function (metinler) {
    var a = this.ayarlar;
    if (a.servis === 'gemini') return this._gemini(metinler);
    if (a.servis === 'ucretsiz') return this._ucretsiz(metinler);
    return this._sunucu(metinler);
  };

  P._sunucu = function (metinler) {
    var a = this.ayarlar;
    return fetch(a.backendUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: Object.assign({ 'Content-Type': 'application/json' }, a.basliklar),
      body: JSON.stringify({ metinler: metinler, kaynak: this.kaynak.iso, hedef: this.seciliDil.iso, hedef_dil: this.seciliDil.kod })
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (d) { return { ceviriler: d.ceviriler || [], kota: !!d.kota }; });
  };

  P._gemini = function (metinler) {
    var a = this.ayarlar, hedef = this.seciliDil.ad, kaynak = this.kaynak.ad;
    var url = 'https://generativelanguage.googleapis.com/v1beta/models/' + encodeURIComponent(a.geminiModel) + ':generateContent?key=' + encodeURIComponent(a.apiKey);
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        contents: [{ parts: [{ text: 'Translate each string in this JSON array from ' + kaynak + ' to ' + hedef + '. These are user-interface texts of a web application. Return ONLY a JSON array of the same length and order, with no explanation.\n\n' + JSON.stringify(metinler) }] }],
        generationConfig: { responseMimeType: 'application/json', temperature: 0 }
      })
    }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) {
        var t = d.candidates[0].content.parts[0].text, j = JSON.parse(t);
        return { ceviriler: Array.isArray(j) && j.length === metinler.length ? j : [] };
      });
  };

  P._ucretsiz = function (metinler) {
    var cift = this.kaynak.iso + '|' + this.seciliDil.iso, kota = false;
    var is = metinler.map(function (m) {
      var url = 'https://api.mymemory.translated.net/get?q=' + encodeURIComponent(m) + '&langpair=' + encodeURIComponent(cift);
      return fetch(url).then(function (r) { return r.json(); }).then(function (d) {
        if (d.quotaFinished) { kota = true; return null; }
        return mymemorySec(d) || '';
      }).catch(function () { return null; });
    });
    return Promise.all(is).then(function (c) { return { ceviriler: c, kota: kota }; });
  };

  // MyMemory çoğu zaman topluluk çevirisi döndürür; makine çevirisini ya da kaliteli eşleşmeyi seçer, yoksa çevirmez.
  function mymemorySec(d) {
    var m = (d && d.matches) || [];
    var mt = m.find(function (x) { return /machine translation/i.test(x.reference || ''); });
    if (mt) return mt.translation;
    var iyi = m.find(function (x) { return Number(x.quality) >= 60; });
    return iyi ? iyi.translation : null;
  }
  UniversalTranslator.mymemorySec = mymemorySec;

  // ---------- panel ----------
  P._bildir = function (m) {
    if (this.ayarlar.bildir) return this.ayarlar.bildir(m);
    var b = document.getElementById('ut-btn');
    if (b) { b.title = m; b.classList.add('ut-uyari'); setTimeout(function () { b.classList.remove('ut-uyari'); }, 2500); }
  };

  P._dugme = function () {
    var b = document.getElementById('ut-btn'), m = this.ayarlar.metinler;
    if (!b) return;
    b.textContent = this.aktifMi ? m.orijinal : m.cevir;
    b.setAttribute('aria-pressed', this.aktifMi ? 'true' : 'false');
    var p = document.getElementById('ut-panel');
    if (p) p.classList.toggle('ut-acik', this.aktifMi);
  };

  P._yukleniyor = function (y) {
    var b = document.getElementById('ut-btn');
    if (!b) return;
    if (y) { b.textContent = this.ayarlar.metinler.cevriliyor; b.setAttribute('aria-busy', 'true'); }
    else { b.removeAttribute('aria-busy'); this._dugme(); }
  };

  P._stil = function () {
    if (document.getElementById('ut-styles')) return;
    var a = this.ayarlar, st = document.createElement('style');
    st.id = 'ut-styles';
    st.textContent =
      '#ut-panel{position:fixed;right:16px;bottom:16px;z-index:' + a.zIndex + ';display:flex;align-items:center;gap:6px;' +
      'background:#fff;color:#15132e;border:1px solid rgb(21 19 46/.14);padding:6px;border-radius:999px;box-shadow:0 8px 24px rgb(21 19 46/.18);' +
      'font:600 13px/1.2 system-ui,-apple-system,"Segoe UI",sans-serif}' +
      '#ut-panel .ut-kure{display:grid;place-items:center;width:30px;height:30px;color:' + a.renk + '}' +
      '#ut-panel select{border:1px solid rgb(21 19 46/.18);background:#fff;color:inherit;font:inherit;' +
      'height:32px;padding:0 6px;border-radius:999px;cursor:pointer;max-width:150px}' +
      '#ut-btn{height:32px;padding:0 14px;border:0;border-radius:999px;background:' + a.renk + ';color:#fff;font:inherit;cursor:pointer;white-space:nowrap}' +
      '#ut-panel.ut-acik #ut-btn{background:#0f7b4f}' +
      '#ut-btn[aria-busy=true]{opacity:.75;cursor:progress}' +
      '#ut-btn.ut-uyari{background:#b42318}' +
      '#ut-panel :focus-visible{outline:2px solid ' + a.renk + ';outline-offset:2px}' +
      '@media (max-width:600px){#ut-panel{right:10px;bottom:10px}#ut-panel select{max-width:110px;height:40px}#ut-btn{height:40px}}' +
      '@media (prefers-color-scheme:dark){#ut-panel{background:#1d1b33;color:#f4f3ff;border-color:rgb(255 255 255/.16)}#ut-panel select{background:#1d1b33;border-color:rgb(255 255 255/.2)}}' +
      '.ut-ceviri-kutusu{color:#1e3a8a;background:#eef2ff;padding:8px 12px;margin:6px 0 12px;border-left:4px solid ' + a.renk + ';border-radius:4px;font-size:.95em;line-height:1.55}' +
      '.ut-gizli{display:none!important}';
    document.head.appendChild(st);
  };

  P._panel = function () {
    var self = this, p = document.createElement('div');
    p.id = 'ut-panel';
    p.setAttribute('translate', 'no');
    p.setAttribute('role', 'group');
    p.setAttribute('aria-label', this.ayarlar.metinler.dil);
    var kure = document.createElement('span');
    kure.className = 'ut-kure';
    kure.setAttribute('aria-hidden', 'true');
    kure.innerHTML = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15 15 0 0 1 0 20M12 2a15 15 0 0 0 0 20"/></svg>';
    var sec = document.createElement('select');
    sec.id = 'ut-dil';
    sec.setAttribute('aria-label', this.ayarlar.metinler.dil);
    DILLER.forEach(function (d) {
      if (d.kod === self.kaynak.kod) return;
      var o = document.createElement('option');
      o.value = d.kod; o.textContent = d.ad;
      if (d.kod === self.seciliDil.kod) o.selected = true;
      sec.appendChild(o);
    });
    var b = document.createElement('button');
    b.id = 'ut-btn'; b.type = 'button';
    p.appendChild(kure); p.appendChild(sec); p.appendChild(b);
    document.body.appendChild(p);
    b.addEventListener('click', function () { self.toggle(); });
    sec.addEventListener('change', function (e) {
      self.dilDegistir(e.target.value);
      if (!self.aktifMi) self.ac();
    });
    this._dugme();
  };

  return UniversalTranslator;
}));
