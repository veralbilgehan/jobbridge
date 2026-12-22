// Excel dosyası üretimi: index.html içindeki gerçek kod çalıştırılır.
const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8').replace(/\r\n/g, '\n');
const bas = html.indexOf('const crcT='), son = html.indexOf('async function excelAktar(');
const { xlsxYap, crc32 } = new Function(html.slice(bas, son) + ';return {xlsxYap,crc32}')();

async function ac(blob) {
  const b = Buffer.from(await blob.arrayBuffer()), D = {};
  let y = b.readUInt32LE(b.length - 6), n = b.readUInt16LE(b.length - 12);
  while (n--) {
    assert.equal(b.readUInt32LE(y), 0x02014b50);
    const crc = b.readUInt32LE(y + 16), boy = b.readUInt32LE(y + 24), a = b.readUInt16LE(y + 28), yer = b.readUInt32LE(y + 42);
    const ad = b.toString('utf8', y + 46, y + 46 + a), v = b.subarray(yer + 30 + b.readUInt16LE(yer + 26), yer + 30 + b.readUInt16LE(yer + 26) + boy);
    assert.equal(b.readUInt32LE(yer), 0x04034b50); assert.equal(crc32(v), crc); if (zlib.crc32) assert.equal(zlib.crc32(v), crc);
    D[ad] = v.toString('utf8'); y += 46 + a;
  }
  return D;
}

test('metin, sayı ve tarih doğru hücre türüyle yazılır; formül çalışmaz', async () => {
  const blob = xlsxYap([['Adaylar', ['Ad', 'Boy', 'Doğum'], [['=HYPERLINK("x") <Şule & Oğuz>', 171, '2000-01-01'], ['', null, '']]]]);
  if (process.env.XLSX_YAZ) fs.writeFileSync(process.env.XLSX_YAZ, Buffer.from(await blob.arrayBuffer()));
  const s = (await ac(blob))['xl/worksheets/sheet1.xml'];
  assert.match(s, /<c r="A2" t="inlineStr"><is><t xml:space="preserve">=HYPERLINK\(&quot;x&quot;\) &lt;Şule &amp; Oğuz&gt;<\/t>/);
  assert.match(s, /<c r="B2"><v>171<\/v>/);
  assert.match(s, /<c r="C2" s="2"><v>36526<\/v>/);
  assert.doesNotMatch(s, /<f>/);
});

test('26 sütundan sonrası ve birden çok sayfa', async () => {
  const D = await ac(xlsxYap([['A', Array(28).fill('b'), []], ['B', ['x'], [['y']]]]));
  assert.match(D['xl/worksheets/sheet1.xml'], /r="Z1"[\s\S]*r="AA1"[\s\S]*r="AB1"/);
  assert.match(D['xl/workbook.xml'], /name="B" sheetId="2"/);
});
