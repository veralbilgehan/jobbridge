"""ceviri/UniversalTranslator.js dosyasını index.html içine gömer (işaretler arasını yeniler).
Modülü değiştirdikten sonra çalıştırın:  python ceviri/gom.py"""
import os, re
kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sayfa = os.path.join(kok, 'index.html')
modul = open(os.path.join(kok, 'ceviri', 'UniversalTranslator.js'), encoding='utf-8').read()
h = open(sayfa, encoding='utf-8').read()
BAS, SON = '<!-- UT-BASLA -->', '<!-- UT-BITIS -->'
blok = (BAS + '\n<script>\n' + modul.strip() + '\n</script>\n<script>\n'
        "// Sayfa çevirisi: sağ alttaki düğme. Sunucu sürümünde çeviri /api/cevir üzerinden yapılır (anahtar sunucuda kalır).\n"
        "// Yalnız bu sayfanın kodunda geçen yazılar çevrilir: kişi, firma, şehir gibi kayıt bilgileri çeviri servisine gönderilmez.\n"
        "(()=>{const b=document.body.cloneNode(true);b.querySelectorAll('#ana,#agac,#oturum,#durum,#cekmece,script').forEach(e=>e.replaceChildren());\n"
        "const kaynak=[...document.scripts].map(s=>s.textContent).join('\\n')+b.innerHTML;\n"
        "window.cevirici=new UniversalTranslator({servis:window.JB?'sunucu':'ucretsiz',backendUrl:'/api/cevir',basliklar:{'X-JB':'1'},\n"
        "  kaynakDil:'TR',varsayilanDil:'EN',renk:'#1c0ba4',zIndex:14,izinli:y=>kaynak.includes(y),bildir:m=>{try{tost(m)}catch(_){}}}).baslat()})();\n"
        '</script>\n' + SON)
if BAS in h:
    h = re.sub(re.escape(BAS) + '.*?' + re.escape(SON), lambda _: blok, h, flags=re.S)
else:
    h = h.replace('</body>', blok + '\n</body>', 1)
open(sayfa, 'w', encoding='utf-8', newline='').write(h)
print('gömüldü:', len(modul), 'karakter')
