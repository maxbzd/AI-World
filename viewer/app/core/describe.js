// События симуляции -> короткие русские фразы (порт из viewer/app.js и social.js).
import { thoughtRu } from './intent-ru.js';
import { resident, residentName, isFemale, gender, businessName, world } from './store.js';
import { nf, short, count, plural } from './util.js';
import { distName } from './dict.js';

const money = minor => `${nf(minor / 100)} грн`;
const grn = n => `${nf(n)} грн`;
const first = id => residentName(id).split(' ')[0];
const vb = (id, m, f) => gender(resident(id), m, f);
const dn = id => world()?._dist.get(id) || distName(id);

const REASONS = { 'the owner gave up under market pressure': 'владелец сдался под давлением рынка', 'ran out of money': 'закончились деньги' };
export const reasonRu = r => REASONS[r] || r || 'причина не указана';

/** Эффекты одного действия (сообщения, посты, бизнес). */
function effects(a) {
  const out = [];
  const effs = a.effects || [];
  for (const [rid, ef] of effs) {
    const who = first(rid);
    switch (ef.type) {
      case 'message': out.push({ text: `${who} → ${first(ef.to)}: «${short(ef.text, 90)}»`, kind: 'chat', subject: rid }); break;
      case 'post': {
        const bits = [];
        if (ef.likes) bits.push(count(ef.likes, 'лайк', 'лайка', 'лайков'));
        if (ef.new_followers) bits.push(`+${count(ef.new_followers, 'подписчик', 'подписчика', 'подписчиков')}`);
        out.push({ text: `${who} ${vb(rid, 'опубликовал', 'опубликовала')} пост: «${short(ef.text, 80)}»${bits.length ? ` (${bits.join(', ')})` : ''}`, kind: 'post', subject: rid });
        break;
      }
      case 'follow': out.push({ text: `${who} ${vb(rid, 'подписался', 'подписалась')} на ${first(ef.target)}`, kind: 'social', subject: rid }); break;
      case 'found_business': out.push({ text: `${who} ${vb(rid, 'основал', 'основала')} бизнес «${ef.name}»${ef.capital_minor ? ` (капитал ${money(ef.capital_minor)})` : ''}`, kind: 'biz', subject: rid }); break;
      case 'employ': out.push({ text: `${who} ${vb(rid, 'устроился', 'устроилась')} в «${businessName(ef.business)}»${ef.wage_minor ? ` (${money(ef.wage_minor)} в месяц)` : ''}`, kind: 'work', subject: rid }); break;
      case 'stake': {
        const cash = effs.find(([, e]) => e.type === 'business_cash' && e.id === ef.business);
        out.push({ text: `${who} ${vb(rid, 'вложил', 'вложила')} ${cash ? money(cash[1].amount) + ' ' : ''}в «${businessName(ef.business)}» (доля ${(ef.pct * 100).toFixed(1).replace('.', ',')}%)`, kind: 'invest', subject: rid });
        break;
      }
      case 'funding_ask':
        if (a.primitive?.kind === 'seek_funding') out.push({ text: `${who} ищет инвестора для «${businessName(ef.id)}»: ${money(ef.amount_minor)} за ${Math.round(ef.equity_pct <= 1 ? ef.equity_pct * 100 : ef.equity_pct)}%`, kind: 'invest', subject: rid });
        break;
      case 'close_biz': out.push({ text: `${who} ${vb(rid, 'закрыл', 'закрыла')} бизнес «${businessName(ef.id ?? ef.business)}»`, kind: 'bad', subject: rid }); break;
      default:
    }
  }
  return out;
}

/** -> [{text, kind, subject}] ; kind: chat|post|social|biz|work|invest|move|money|bad|good|god|think|sys */
export function describe(ev) {
  const p = ev.payload || {};
  const sid = p.id ?? ev.subject;
  const who = sid != null ? first(sid) : '';
  const r = sid != null ? resident(sid) : null;
  const out = [];
  switch (ev.kind) {
    case 'reflected':
      out.push({ text: p.thought ? `${who} размышляет: «${short(thoughtRu(p.thought,p.intents), 120)}»` : `${who} обдумывает своё положение${p.reason ? ` (${p.reason})` : ''}`, kind: 'think', subject: sid });
      break;
    case 'action_resolved':
      for (const a of p.actions || []) {
        const k = a.primitive || {}, ok = a.ok !== false;
        const fx = ok ? effects(a) : [];
        if (fx.length) { out.push(...fx); continue; }
        if (['society','plan','review','contribute','collaborate','project_reply','stop_project'].includes(k.kind)) {
          out.push({ text: `${who} · ${short(a.note || p.intent || 'Планы', 155)}`, kind: ok ? 'work' : 'bad', subject: sid });
        } else if (k.kind === 'buy') {
          const item = k.item || k.name || k.what || k.good || 'покупку';
          out.push({ text: ok ? `${who} ${gender(r, 'купил', 'купила')} ${item}${a.price ? ' за ' + grn(a.price) : ''}` : `${who} ${gender(r, 'не смог', 'не смогла')} купить ${item}${a.note ? ` (${a.note})` : ''}`, kind: ok ? 'money' : 'bad', subject: sid });
        } else if (k.kind === 'move') {
          const to = k.to ?? k.district ?? k.destination;
          out.push({ text: `${who} ${gender(r, 'отправился', 'отправилась')} ${to ? 'в район ' + dn(to) : 'в другое место'}`, kind: 'move', subject: sid });
        } else if (k.kind === 'say') {
          const to = k.to ?? k.target;
          out.push({ text: `${who}${to != null ? ' → ' + first(to) : ''}: «${short(k.text || k.message || k.content || '…', 120)}»`, kind: 'chat', subject: sid });
        } else if (k.kind === 'transfer') {
          const to = k.to ?? k.target;
          out.push({ text: `${who} ${gender(r, 'перевёл', 'перевела')} ${grn(k.amount ?? a.price ?? 0)}${to != null ? ' → ' + first(to) : ''}`, kind: 'money', subject: sid });
        } else if (k.kind === 'spend_time') {
          out.push({ text: `${who}: ${k.activity || k.what || k.kind_of || a.note || 'занимается делами'}${a.minutes ? ` (${a.minutes} мин)` : ''}`, kind: 'sys', subject: sid });
        }
      }
      break;
    case 'business_closed': out.push({ text: `Бизнес «${businessName(p.id)}» закрылся: ${reasonRu(p.reason)}`, kind: 'bad' }); break;
    case 'creator_income': out.push({ text: `${who} ${vb(sid, 'заработал', 'заработала')} ${money(p.amount_minor)} на блоге${p.followers ? ` (${count(p.followers, 'подписчик', 'подписчика', 'подписчиков')})` : ''}`, kind: 'money', subject: sid }); break;
    case 'god': {
      const tg = Array.isArray(p.targets) ? (p.targets.length > 2 ? `${p.targets.length} жителей` : p.targets.map(first).join(', ')) : 'все жители';
      out.push({ text: `⚡ Бог вмешался: ${tg} · ${(p.ops || []).length} ${plural((p.ops || []).length, 'операция', 'операции', 'операций')}${p.note ? ' — «' + p.note + '»' : ''}`, kind: 'god', subject: Array.isArray(p.targets) && p.targets.length === 1 ? p.targets[0] : undefined });
      break;
    }
    case 'payday': out.push({ text: 'День зарплаты: деньги пришли на счета', kind: 'money' }); break;
    case 'living_costs': out.push({ text: 'Списаны коммунальные и бытовые расходы', kind: 'sys' }); break;
    case 'distress': out.push({ text: `${who} в тяжёлом положении${p.reason ? ': ' + p.reason : ''}`, kind: 'bad', subject: sid }); break;
    case 'died': out.push({ text: `${who} ${gender(r, 'умер', 'умерла')}${p.cause ? ' — ' + p.cause : ''}`, kind: 'bad', subject: sid }); break;
    case 'born': out.push({ text: `В городе ${gender(r, 'родился', 'родилась')} ${p.name || who}`, kind: 'good', subject: sid }); break;
    case 'world_created': out.push({ text: 'Мир создан', kind: 'sys' }); break;
    case 'reseeded': out.push({ text: 'Мир пересоздан с новым зерном', kind: 'sys' }); break;
    case 'quotes': out.push({ text: 'Биржа: обновлены котировки за месяц', kind: 'invest' }); break;
    case 'business_monthly': case 'effects': case 'consumption': case 'case_decided': break;
    default: break;
  }
  return out;
}
export const isFemaleId = id => isFemale(resident(id));
