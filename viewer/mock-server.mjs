// Mock AI World server: same endpoints as the Rust server, synthetic data. Node 22, no dependencies.
// Usage: node viewer/mock-server.mjs [port]   (default 8787)
import http from 'node:http';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const PORT = Number(process.argv[2] || process.env.PORT || 8787);
const ROOT = path.dirname(fileURLToPath(import.meta.url));
const DISTRICTS = [
  ['pecherskyi', 'Печерский'], ['shevchenkivskyi', 'Шевченковский'], ['podilskyi', 'Подольский'],
  ['holosiivskyi', 'Голосеевский'], ['solomianskyi', 'Соломенский'], ['obolonskyi', 'Оболонский'],
  ['dniprovskyi', 'Днепровский'], ['darnytskyi', 'Дарницкий'], ['sviatoshynskyi', 'Святошинский'],
  ['desnianskyi', 'Деснянский'],
];
const NAMES = ['Олена', 'Андрій', 'Марія', 'Дмитро', 'Ірина', 'Богдан', 'Софія', 'Максим', 'Наталя', 'Олег', 'Катерина', 'Тарас', 'Юлія', 'Василь', 'Оксана', 'Роман', 'Анна', 'Сергій', 'Вікторія', 'Павло'];
const SURN = ['Коваленко', 'Шевченко', 'Бондаренко', 'Мельник', 'Ткаченко', 'Кравчук', 'Мороз', 'Лисенко'];
const JOBS = ['программист', 'учитель', 'врач', 'продавец', 'водитель', 'повар', 'бариста', 'бухгалтер', 'курьер', 'инженер'];
const ITEMS = ['смартфон', 'ноутбук', 'продукты', 'билет на метро', 'кофе', 'куртку', 'книгу', 'лекарства'];
const LIFE = ['frugal', 'normal', 'comfortable'];

let s = 12345;
const rnd = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32);
const pick = a => a[Math.floor(rnd() * a.length)];
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));

// On the wire the body stats and skill are 0-100, like the real server. Internally the mock uses 0-1.
const wire = r => ({ ...r, skill: r.skill * 100, body: Object.fromEntries(Object.entries(r.body).map(([k, v]) => [k, v * 100])) });
const world = { seed: 42, now_minutes: 0, date: new Date(Date.UTC(2019, 0, 1)), residents: [], events: [], seq: 0, busy: false };
for (let i = 0; i < 40; i++) {
  world.residents.push({
    id: i + 1, name: `${pick(NAMES)} ${pick(SURN)}`, sex: i % 2 ? 'f' : 'm', age: 18 + Math.floor(rnd() * 55), alive: true,
    district: pick(DISTRICTS)[0], profession: pick(JOBS), cash_uah: Math.round(2000 + rnd() * 60000), wage_uah: Math.round(12000 + rnd() * 50000),
    lifestyle: pick(LIFE),
    body: { health: rnd(), energy: rnd(), fitness: rnd(), appearance: rnd(), mood: 0.3 + rnd() * 0.6 },
    traits: { openness: rnd(), conscientiousness: rnd(), extraversion: rnd(), agreeableness: rnd(), neuroticism: rnd() },
    skill: rnd(), relations: [], diary: [`Начался новый день в Киеве.`],
  });
}
for (const r of world.residents) {
  const n = 1 + Math.floor(rnd() * 4);
  for (let k = 0; k < n; k++) { const o = pick(world.residents); if (o.id !== r.id && !r.relations.some(x => x.with === o.id)) r.relations.push({ with: o.id, closeness: +(0.1 + rnd() * 0.8).toFixed(2) }); }
}
const byId = id => world.residents.find(r => r.id === id);
const fmtDate = d => d.toISOString().slice(0, 10);
const snapshot = () => ({
  businesses: [], seed: world.seed, now_minutes: world.now_minutes, date: fmtDate(world.date), digest: crypto.createHash('sha1').update(JSON.stringify(world.residents)).digest('hex').slice(0, 16),
  districts: DISTRICTS.map(([id, name]) => ({ id, name })), residents: world.residents.map(wire),
});
function emit(kind, subject, payload, minutesOfDay) {
  const d = new Date(world.date.getTime() + minutesOfDay * 60000);
  const ev = { seq: ++world.seq, t: world.now_minutes + minutesOfDay, date: d.toISOString().slice(0, 16).replace('T', ' '), kind, subject, payload };
  world.events.push(ev); return ev;
}
function simDay() {
  const out = [];
  const d = world.date;
  if (d.getUTCDate() === 1 || d.getUTCDate() === 15) {
    out.push(emit('payday', null, { amount_total: 0 }, 9 * 60));
    for (const r of world.residents) if (r.alive) r.cash_uah += Math.round(r.wage_uah / 2);
  }
  for (const r of world.residents) {
    if (!r.alive) continue;
    r.cash_uah -= Math.round(200 + rnd() * 400);
    if (rnd() < 0.18) {
      const item = pick(ITEMS), price = Math.round(100 + rnd() * 15000);
      const ok = r.cash_uah > price;
      if (ok) { r.cash_uah -= price; r.body.mood = clamp(r.body.mood + 0.05); }
      out.push(emit('action_resolved', r.id, { id: r.id, intent: 'buy', actions: [{ primitive: { kind: 'buy', item, qty: 1 }, ok, note: ok ? '' : 'не хватило денег', minutes: 20, price, effects: [] }] }, 600 + Math.floor(rnd() * 600)));
    }
    if (rnd() < 0.08) {
      const to = pick(DISTRICTS)[0];
      if (to !== r.district) { r.district = to; out.push(emit('action_resolved', r.id, { id: r.id, intent: 'go', actions: [{ primitive: { kind: 'move', to }, ok: true, note: '', minutes: 40, price: 0, effects: [] }] }, 480 + Math.floor(rnd() * 600))); }
    }
    if (rnd() < 0.07 && r.relations.length) {
      const rel = pick(r.relations), o = byId(rel.with);
      const kind = pick(['say', 'transfer']);
      const prim = kind === 'say' ? { kind: 'say', to: o.id, text: pick(['Привет! Как дела?', 'Может, встретимся в выходные?', 'Одолжишь немного денег?']) } : { kind: 'transfer', to: o.id, amount: Math.round(200 + rnd() * 2000) };
      if (kind === 'transfer') { r.cash_uah -= prim.amount; o.cash_uah += prim.amount; }
      out.push(emit('action_resolved', r.id, { id: r.id, intent: 'social', actions: [{ primitive: prim, ok: true, note: '', minutes: 15, price: 0, effects: [] }] }, 1000 + Math.floor(rnd() * 300)));
    }
    if (rnd() < 0.05) {
      const thought = pick(['Надо больше откладывать.', 'Хочу сменить работу.', 'Скучаю по другу.', 'Сегодня хороший день.', 'Цены растут, это тревожит.']);
      r.diary.push(`${fmtDate(d)}: ${thought}`); if (r.diary.length > 20) r.diary.shift();
      r.body.mood = clamp(r.body.mood + (rnd() - 0.5) * 0.15);
      out.push(emit('reflected', r.id, { id: r.id, reason: 'daily', thought, intents: ['work', 'rest'] }, 1300));
    }
    if (r.cash_uah < 0) { r.cash_uah = 0; r.body.mood = clamp(r.body.mood - 0.1); out.push(emit('distress', r.id, { id: r.id, reason: 'нет денег' }, 1380)); }
    r.body.mood = clamp(r.body.mood + (0.55 - r.body.mood) * 0.02);
  }
  world.date = new Date(d.getTime() + 86400000); world.now_minutes += 1440;
  return out;
}

// ---- WebSocket (minimal RFC6455) ----
const clients = new Set();
function wsFrame(str) {
  const b = Buffer.from(str), n = b.length;
  const h = n < 126 ? Buffer.from([0x81, n]) : n < 65536 ? Buffer.from([0x81, 126, n >> 8, n & 255]) : (() => { const x = Buffer.alloc(10); x[0] = 0x81; x[1] = 127; x.writeBigUInt64BE(BigInt(n), 2); return x; })();
  return Buffer.concat([h, b]);
}
const send = (sock, obj) => { try { sock.write(wsFrame(JSON.stringify(obj))); } catch {} };
const broadcast = obj => clients.forEach(c => send(c, obj));

async function run(days) {
  if (world.busy) return null;
  world.busy = true;
  const from = fmtDate(world.date); const startSeq = world.seq;
  broadcast({ type: 'run_started' });
  for (let i = 0; i < days; i++) {
    const evs = simDay();
    if (evs.length) broadcast({ type: 'events', events: evs, last_seq: world.seq });
    if (i % 3 === 2) await new Promise(r => setTimeout(r, 15));
  }
  const stats = { days, events: world.seq - startSeq };
  broadcast({ type: 'state', world: snapshot() });
  broadcast({ type: 'run_finished', stats });
  world.busy = false;
  return { from, to: fmtDate(world.date), stats };
}
function parseRun(b) {
  if (b.days) return Number(b.days);
  if (b.months) return Number(b.months) * 30;
  if (b.until) return Math.max(0, Math.round((Date.parse(b.until) - world.date.getTime()) / 86400000));
  return 0;
}

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json' };
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x');
  const json = (code, o) => { res.writeHead(code, { 'content-type': 'application/json', 'access-control-allow-origin': '*' }); res.end(JSON.stringify(o)); };
  // The shared app shell polls these even when only the map is open.
  if (url.pathname === '/api/news') return json(200, { date: fmtDate(world.date), items: [] });
  if (url.pathname === '/api/exchange') return json(200, { date: fmtDate(world.date), companies: [] });
  if (url.pathname === '/api/photos') return json(200, { photos: [] });
  if (url.pathname === '/menu/hb.js') { res.writeHead(204); return res.end(); }
  if (url.pathname === '/api/world') return json(200, snapshot());
  if (url.pathname === '/api/events') {
    const after = Number(url.searchParams.get('after') || 0), limit = Number(url.searchParams.get('limit') || 200);
    const events = world.events.filter(e => e.seq > after).slice(0, limit);
    return json(200, { events, last_seq: world.seq });
  }
  if (url.pathname === '/api/run' && req.method === 'POST') {
    let body = ''; for await (const c of req) body += c;
    let b = {}; try { b = JSON.parse(body || '{}'); } catch {}
    if (world.busy) return json(409, { error: 'busy' });
    const r = await run(parseRun(b)); return json(200, r);
  }
  let p = url.pathname === '/' ? '/index.html' : url.pathname;
  const file = path.join(ROOT, path.normalize(p).replace(/^(\.\.[/\\])+/, ''));
  if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); return res.end('not found'); }
  res.writeHead(200, { 'content-type': MIME[path.extname(file)] || 'application/octet-stream' }); fs.createReadStream(file).pipe(res);
});
server.on('upgrade', (req, sock) => {
  if (new URL(req.url, 'http://x').pathname !== '/ws') return sock.destroy();
  const key = req.headers['sec-websocket-key'];
  sock.write('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' +
    crypto.createHash('sha1').update(key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64') + '\r\n\r\n');
  clients.add(sock); send(sock, { type: 'hello', last_seq: world.seq });
  sock.on('data', buf => {
    const op = buf[0] & 15; if (op === 8) return sock.end();
    let len = buf[1] & 127, off = 2; if (len === 126) { len = buf.readUInt16BE(2); off = 4; } else if (len === 127) { len = Number(buf.readBigUInt64BE(2)); off = 10; }
    const mask = buf.subarray(off, off + 4); off += 4; const data = Buffer.from(buf.subarray(off, off + len)); for (let i = 0; i < data.length; i++) data[i] ^= mask[i & 3];
    if (op === 1) { try { const m = JSON.parse(data.toString()); if (m.type === 'run') run(parseRun(m)); } catch {} }
  });
  sock.on('close', () => clients.delete(sock)); sock.on('error', () => clients.delete(sock));
});
server.listen(PORT, '127.0.0.1', () => console.log(`mock AI World server: http://127.0.0.1:${PORT}/`));
