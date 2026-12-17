import assert from 'node:assert/strict';
import test from 'node:test';
import {readFile} from 'node:fs/promises';

async function load(file) {
  const bytes = await readFile(new URL('../app/ui/' + file + '.js', import.meta.url));
  return import('data:text/javascript;base64,' + bytes.toString('base64'));
}
const {inspectSpeech} = await load('voice-review');
globalThis.self = {};
const {byPause, unpackVerified} = await load('voice-local-worker');

function picked(text) {
  return inspectSpeech(text).map(x => [x.kind, text.slice(x.start,x.end), x.digits || '']);
}
function suggestions(text) {
  return picked(text).flatMap(([, , digits]) => digits ? [digits] : []);
}

test('UTF-16 selection survives emoji, hyphenated names, accents and corrections', () => {
  const found = picked('☀️ 🧑‍🍳 Её зовут анна-мария. Ей тридцать шесть, нет, сорок шесть лет.');
  assert(found.some(([k,s]) => k === 'name' && s === 'анна-мария'));
  assert(found.some(([k,s]) => k === 'correction' && s === 'нет'));
  assert(found.some(([k,s,n]) => k === 'age' && n === '46' && s === 'сорок шесть'));
  assert.deepEqual(suggestions('Її звати Лук’ян. Йому п’ятдесят дев’ять років.'), ['59']);
});

test('both sides of a negation, no automatic choice of the last number', () => {
  const text = 'Не уезжает. Ему не сорок лет, а пятьдесят.';
  assert.equal(picked(text).filter(([k]) => k === 'neg').length, 2);
  assert.deepEqual(suggestions(text), ['40','50']);
  assert(picked('Не змінюй, ні, я не згодна.').some(([k,s]) => k === 'correction' && s === 'ні'));
  assert(picked('Ему 36,46').some(([k,s,n]) => k === 'ambiguous' && s === '36,46' && !n));
});

test('integer suggestions stay local to complete expressions', () => {
  assert.deepEqual(suggestions('Я получаю семь тысяч двести сорок пять гривен.'), ['7245']);
  assert.deepEqual(suggestions('Оклад дев’ятнадцять тисяч вісімсот гривень.'), ['19800']);
  assert.deepEqual(suggestions('Осталось триста пятьдесят евро, нет, четыреста.'), ['350','400']);
  assert.deepEqual(suggestions('Мені двадцять чотири роки, маю сто двадцять гривень.'), ['24', '120']);
  for (const text of ['Нельзя', '123 450,40 грн', 'от 70 до 90', 'двадцать тридцать',
                      'двадцать 5', '5 тысяч', 'сорок-сорок', 'два с половиной',
                      'ноль пять', 'однажды', 'три миллиона', 'сорок тысяч тысяч']) {
    assert.deepEqual(suggestions(text), [], text);
  }
});

test('pause detection uses only audio, includes the tail, no lost samples or synthetic splits', () => {
  const pcm = new Float32Array(16000 * 6).fill(.08);
  assert.equal(byPause(pcm).length, 1);
  pcm.fill(0,0,8000); pcm.fill(0,80000);
  pcm.fill(0,38000,40320);
  assert.equal(byPause(pcm).length, 1);
  pcm.fill(.003,35000,45000);
  const parts = byPause(pcm);
  assert.equal(parts.length, 2);
  assert.equal(parts[0].length + parts[1].length, pcm.length);
  assert.equal(parts[1].byteOffset, parts[0].byteLength);
  assert(parts[0].length > 35000 && parts[0].length < 45000);
  assert.equal(byPause(new Float32Array(480000)).length, 1);
});

test('frequent pauses cannot multiply ASR without bound', () => {
  const pcm = new Float32Array(16*16000 + 97).fill(.25);
  for (let i=16000; i<pcm.length; i+=32000) pcm.fill(0,i,i+12000);
  const parts = byPause(pcm);
  assert.equal(parts.length, 3);
  assert.equal(parts.reduce((n,p)=>n+p.length,0), pcm.length);
});

test('compact pack retains immutable verified bytes, not disk handles or the large buffer', async () => {
  const bytes = new Uint8Array(9 * 7);
  for (let i=0; i<9; i++) {
    new DataView(bytes.buffer).setUint32(7*i,3,true);
    bytes.set([i,50,90],7*i+4);
  }
  const source = bytes.buffer.slice(0);
  const normal = unpackVerified(bytes.buffer, false);
  const parts = unpackVerified(source, true);
  if (source.transfer) assert.equal(source.byteLength,0);
  for (const key of ['js','wasm']) {
    assert.deepEqual(parts[key],normal[key]);
    assert.equal(parts[key].buffer.byteLength,3);
  }
  for (const [path,value] of parts.files) {
    const actual = new Uint8Array(await new Response(value).arrayBuffer());
    assert.deepEqual(actual,normal.files.get(path));
    assert.equal(value instanceof Blob,path.endsWith('.onnx'));
  }
  assert.throws(()=>unpackVerified(new ArrayBuffer(3),true));
  assert.throws(()=>unpackVerified(new ArrayBuffer(99),true));
});

test('a broken numeral or a stray single capital is not a reliable word boundary', () => {
  for (const s of ['сорок, два', 'сорок. Два', 'шістдесят – три', 'двадцать\nчетыре',
                   'девяносто / пять', 'тридцять: шість']) {
    assert.deepEqual(suggestions(s), [], s);
    assert(picked(s).every(([k])=>k === 'ambiguous'), s);
  }
  assert.deepEqual(suggestions('Не тридцять шість, ні, сорок шість.'), ['36','46']);
  assert(picked('Ї 26 років.').some(([k,s])=>k==='ambiguous' && s==='Ї'));
  assert(picked('Йому сімнадцять.').some(([k,s])=>k==='age' && s==='сімнадцять'));
  assert(!picked('Ему двести гривен.').some(([k])=>k==='age'));
});
