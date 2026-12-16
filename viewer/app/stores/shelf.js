import { cityName } from '../core/dict.js';
import { productName } from './names.js';

// One immutable quote per confirmation. Never turn a delayed response into a new order.
const el = id => document.getElementById(id);
const params = new URL(location.href).searchParams;
const world = params.get('world_id');
const actor = Number(params.get('actor'));
const mode = el('mode'), form = el('form'), fields = form.elements;
const names = {workshop: 'У продавца', amazon: 'Amazon', etsy: 'Etsy', rozetka: 'Rozetka', ebay: 'eBay'};
const failure = {
  stale:'Мир изменился. Сверьте цену и остаток ещё раз.',
  reserved:'Одна штука закреплена за ставкой.', sold_out:'Партию уже разобрали.',
  insufficient:'Не хватает игровых денег.', bid_too_low:'Ставку уже перебили.',
  auction_closed:'Торги закончены.', no_award:'Выкуп сейчас недоступен.',
  price_changed:'Цена изменилась. Проверьте витрину.', duplicate:'Этот вариант уже был в продаже. Укажите другой.',
  not_local:'Самовывоз доступен только в городе магазина.', conflict:'Запрос уже использован для другого действия.',
  invalid:'Проверьте поля. В варианте допустимы буквы, числа, пробел и знаки - + . / ×.',
  limit:'Достигнут предел тиража, цены или каталога.', unavailable:'Магазин или действие недоступны.',
};
const price = n => (n / 100).toLocaleString('ru-RU', {minimumFractionDigits:2, maximumFractionDigits:2})+' ₴';
const minor = input => Math.round(input.valueAsNumber * 100);
const date = minute => new Date(Date.UTC(2019, 0, 1) + minute * 60000).toLocaleString('ru-RU', {
  timeZone:'UTC', day:'numeric', month:'long', year:'numeric', hour:'2-digit', minute:'2-digit',
});
let catalog = null, god = false, generation = 0, sending = false, pending = null, comparing = false;
const marked = new Set();
const node = (type, text = '', cls = '') => {
  const tag = document.createElement(type);
  tag.textContent = text;
  if (cls) tag.className = cls;
  return tag;
};
function button(label, fn, cls) {
  const b = node('button', label, cls);
  b.type = 'button';
  b.addEventListener('click', fn);
  return b;
}
function notice(message, error=false) {
  el('notice').textContent = message;
  el('notice').classList.toggle('error', error);
}
const headers = {'Content-Type':'application/json', 'X-AIWorld':'1', 'X-Stores-Actor':String(actor)};
async function api(path, body) {
  const res = await fetch('/api/stores'+path, {
    ...(body ? {method:'POST', headers, body:JSON.stringify(body)} : {}),
    cache:'no-store', signal:AbortSignal.timeout(15000),
  });
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}
function hideShelf() {
  el('shelf').hidden = el('sell').hidden = mode.hidden = true;
  el('cards').replaceChildren();
  el('comparison').replaceChildren();
  el('edition').close();
  el('confirm').close();
  fields.source.replaceChildren();
  catalog = null;
}
async function refresh(message='', error=false) {
  if (sending) return;
  const ticket = ++generation;
  hideShelf();
  notice('Загрузка витрины…');
  try {
    const next = god ? await api('/desk', {world_id:world}) :
      await api('?world_id='+encodeURIComponent(world));
    if (ticket !== generation) return;
    if (next.world_id !== world || next.currency !== 'UAH' || !Array.isArray(next.offers)) throw new Error();
    catalog = next;
    const seller = el('shop').value;
    const shops = new Map(next.offers.map(x => [x.business_id, x.business]));
    el('shop').replaceChildren(new Option('Все фирмы',''),
      ...Array.from(shops, ([id,name]) => new Option(name+' №'+id,String(id))));
    if (shops.has(Number(seller))) el('shop').value = seller;
    el('date').textContent = date(catalog.now_minute)+' · ход мира';
    el('scope').textContent = god ?
      'Режим Бога за жителя №'+actor+' · Игровые наличные, получение сразу. Без заказа и комиссии.' :
      'Только наблюдение. Все магазины, условия и платежи вымышлены.';
    mode.hidden = !Number.isSafeInteger(actor) || actor < 1;
    mode.textContent = god ? 'Завершить вмешательство' : 'Режим Бога · №'+actor;
    el('sell').hidden = !god || !next.products.length;
    el('shelf').hidden = false;
    for (const id of marked) if (!next.offers.some(x => x.lot_id === id)) marked.delete(id);
    notice(message || (god && !next.products.length ? 'Для продажи нужна открытая фирма со штучным товаром.' :
      next.more_products ? 'Показаны первые 64 доступных товара фирмы.' : ''), error);
    render();
  } catch {
    if (ticket !== generation) return;
    hideShelf();
    god = false;
    el('scope').textContent = 'Действия недоступны';
    notice((message ? message+' ' : '')+'Не удалось открыть витрину. Проверьте мир или дождитесь конца хода.', true);
  }
}

function ask(target, action, explanation) {
  if (!catalog || !god || sending) return;
  const req = {world_id:world, actor, target, request_id:crypto.randomUUID(),
    expected_revision:catalog.revision, expected_minute:catalog.now_minute, action};
  el('explain').textContent = 'За жителя №'+actor+'. '+explanation;
  el('commit').onclick = () => submit(req);
  el('confirm').showModal();
}
async function submit(req) {
  if (sending) return;
  sending = true;
  ++generation;
  hideShelf();
  el('refresh').disabled = true;
  el('retry').hidden = true;
  pending = req;
  notice('Проверяем запись…');
  let message, error;
  try {
    const out = await api('', req);
    if (out.accepted && out.event_refs?.length === 1) {
      message = (out.reason === 'replayed' ? 'Уже записано' : 'Записано')+' · событие №'+out.event_refs[0]+
        (out.amount_minor ? ' · сумма покупки '+price(out.amount_minor) : '');
      error = false;
    } else if (out.accepted === false) {
      message = failure[out.reason] || 'Операция отклонена.';
      error = true;
    } else throw new Error();
    pending = null;
  } catch {
    notice('Ответ не получен. Не повторяйте покупку заново. Проверьте ту же квитанцию.', true);
    el('retry').hidden = false;
    return;
  } finally {
    sending = false;
    el('refresh').disabled = Boolean(pending);
  }
  await refresh(message, error);
  el('notice').focus();
}

function renderAuction(card, x) {
  const a = x.auction, c = x.controls;
  const panel = node('div', '', 'bid');
  card.append(panel);
  panel.append(node('b', 'eBay · '+({
    open:'Торги до '+date(a.end_minute), awarded:'Выкуп до '+date(a.claim_until),
    expired:'Выкуп просрочен', sold:'Распродано', closed:'Без ставок', claimed:'Выкуплено',
  })[a.state]));
  if (a.highest_minor) panel.append(node('p','Ставка '+price(a.highest_minor)));
  if (a.state === 'open') panel.append(node('p','Торги за одну штуку. Выкуп в течение суток.'));
  if (!c || c.owner) return;
  if (c.winner) {
    panel.append(button('Выкупить за '+price(a.highest_minor),
      () => buy(x, 'ebay', a.highest_minor), 'gold'));
  }
  if (a.state !== 'open') return;
  if (c.leading) {
    panel.append(node('p','Ваша ставка лидирует.'), button('Отозвать ставку', () =>
      ask(x.lot_id, {kind:'cancel_bid'}, 'Отозвать ставку на «'+x.variant+'»? Место освободится, предыдущие ставки не возвращаются.')));
  } else if (a.min_bid_minor !== null) {
    const row = node('div','','actions'), label = node('label','Ваша ставка, ₴');
    const input = node('input');
    Object.assign(input, {type:'number', required:true, min:a.min_bid_minor/100,
      max:10000000, step:0.01, value:(a.min_bid_minor/100).toFixed(2)});
    label.append(input);
    row.append(label, button('Поставить', () => {
      if (input.reportValidity()) ask(x.lot_id, {kind:'bid',amount_minor:minor(input)},
        'Ставка '+price(minor(input))+' за «'+x.variant+'». Деньги пока не списываются. Если победите, выкупите за сутки после торгов.');
    }));
    panel.append(row);
  }
}
function buy(x, key, amount) {
  ask(x.lot_id, {kind:'buy',service_key:key,price_minor:amount},
    names[key]+': «' + productName(x.product) + ' / '+x.variant+'» у фирмы №'+x.business_id+
    '. Списать '+price(amount)+' и получить одну штуку сейчас?');
}
function card(x, compact=false, least=0) {
  const article = node('article'), c = x.controls;
  const top = node('div','','bar');
  top.append(node('small',cityName(x.city)+' · партия №'+x.lot_id,'badge'),
    node('span', x.available ? 'Свободно: '+x.available : (x.remaining ? 'Под ставкой' : 'Продано'), x.available?'stock':''));
  const shop = button(x.business+' · фирма №'+x.business_id, () => {
    el('shop').value = String(x.business_id);
    el('channel').value = 'workshop';
    el('max').value = el('search').value = '';
    el('available').checked = false;
    comparing = false;
    render();
    el('shop').focus();
  }, 'shop');
  article.append(top, node('h2',productName(x.product)), node('p',x.variant,'variant'), shop,
    node('small','Артикул '+x.business_id+' / '+x.product_id));
  const row=node('div','','bar');
  const listed = el('channel').value === 'ebay' && !compact;
  const amount = listed ? x.auction.min_bid_minor ?? x.auction.highest_minor ?? x.price_minor : x.price_minor;
  const lead = listed && x.auction.min_bid_minor !== null ? 'от ' : '';
  row.append(node('strong',lead+price(amount),'price'));
  if (!compact) {
    const picked = marked.has(x.lot_id);
    article.classList.toggle('picked', picked);
    const mark = button(picked ? 'Убрать' : 'К сравнению', () => {
      if (picked) marked.delete(x.lot_id);
      else marked.add(x.lot_id);
      render();
      el('mark-'+x.lot_id)?.focus();
    });
    mark.id = 'mark-'+x.lot_id;
    mark.disabled = !picked && marked.size >= 3;
    mark.setAttribute('aria-pressed',String(picked));
    row.append(mark);
  }
  article.append(row);
  const channels=node('div','','channels');
  for (const key of x.channels) channels.append(node('span',names[key]));
  article.append(channels);
  if (compact) {
    if (x.auction) article.append(node('p','eBay: '+(x.auction.highest_minor ? price(x.auction.highest_minor) : 'Нет ставок')));
    const gap = x.price_minor-least;
    article.append(node('p', gap ? 'Дороже на '+price(gap) : 'Минимальная цена в сравнении', 'delta'));
    return article;
  }
  const filter = el('channel').value;
  if (c?.owner) {
    const withdraw = button('Снять с продажи', () => ask(x.lot_id,{kind:'withdraw'},
      'Закрыть партию №'+x.lot_id+' «'+x.variant+'»? Повторно использовать это название варианта нельзя.'));
    withdraw.disabled = x.remaining > x.available;
    article.append(withdraw);
  } else if (c && x.available && filter !== 'ebay') {
    const panel = node('div','','actions');
    const select = node('select');
    select.setAttribute('aria-label','Канал покупки · партия '+x.lot_id);
    for (const key of x.channels.filter(k => k !== 'ebay' && (!filter || filter === k))) {
      const local = key !== 'rozetka' || c.pickup_local;
      const option = new Option(names[key]+(local ? '' : ' · другой город'),key);
      option.disabled = !local;
      select.add(option);
    }
    const purchase = button('Купить', () => buy(x, select.value, x.price_minor), 'gold');
    purchase.disabled = !select.value || select.selectedOptions[0].disabled;
    panel.append(select,purchase);
    article.append(panel);
  }
  if (x.auction) renderAuction(article,x);
  return article;
}

function render() {
  if (!catalog) return;
  const q = el('search').value.toLocaleLowerCase().trim(), site = el('channel').value;
  const limit = el('max').value === '' ? Infinity : minor(el('max'));
  const amount = x => site === 'ebay' ? x.auction?.min_bid_minor ?? x.auction?.highest_minor ?? x.price_minor : x.price_minor;
  const shop = el('shop').value;
  const offers = catalog.offers.filter(x => (!shop || x.business_id === Number(shop)) &&
    (!site || x.channels.includes(site)) &&
    [x.product,productName(x.product),x.business,x.variant,x.city,cityName(x.city)].join(' ').toLocaleLowerCase().includes(q) &&
    amount(x) <= limit && (!el('available').checked ||
      (site === 'ebay' ? (x.auction?.min_bid_minor || x.controls?.winner) : x.available > 0)))
    .sort((a,b) => amount(a)-amount(b) || a.lot_id-b.lot_id);
  const channelInfo = {amazon:'Amazon · маркетплейс', etsy:'Etsy · ручная работа',
    rozetka:'Rozetka · самовывоз в своём городе', ebay:'eBay · аукционы',
    workshop:'Магазин продавца'}[site];
  el('summary').textContent = (channelInfo ? channelInfo+' · ' : '')+'Партий: '+offers.length+' · сначала дешевле';
  el('compare').disabled = marked.size < 2;
  if (marked.size < 2) comparing = false;
  el('compare').textContent = comparing ? 'Скрыть сравнение' : 'Сравнить · '+marked.size+' из 3';
  el('comparison').hidden = !comparing;
  const picks = catalog.offers.filter(x => marked.has(x.lot_id)).sort((a,b)=>a.price_minor-b.price_minor);
  el('comparison').replaceChildren(...picks.map(x => card(x,true,picks[0].price_minor)));
  el('cards').hidden = comparing;
  if (comparing) {
    el('summary').textContent = 'Сравнение прямых цен · без ставок';
    el('cards').replaceChildren();
    return;
  }
  el('cards').replaceChildren(...offers.map(x => card(x)));
  if (!offers.length) el('cards').append(node('p',catalog.offers.length ?
    'Нет совпадений. Измените фильтры.' : 'Пока нет партий. Откройте досье владельца мастерской и выберите режим Бога, чтобы выставить товар.', 'empty'));
}
function sourceChanged() {
  const x = catalog.products[fields.source.selectedIndex];
  fields.handmade.disabled = !x.workshop;
  fields.handmade.checked = false;
  fields.price.value = (x.suggested_minor/100).toFixed(2);
}
el('sell').onclick = () => {
  form.reset();
  fields.source.replaceChildren(...catalog.products.map(x =>
    new Option(x.business+' №'+x.business_id+' · ' + productName(x.product) + ' №'+x.product_id)));
  sourceChanged();
  el('edition').showModal();
};
fields.source.onchange = sourceChanged;
form.onsubmit = event => {
  event.preventDefault();
  const x=catalog.products[fields.source.selectedIndex];
  const duration = Number(fields.duration.value);
  const edition={business_id:x.business_id,product_id:x.product_id,variant:fields.variant.value.trim(),
    units:fields.units.valueAsNumber,price_minor:minor(fields.price),handmade:fields.handmade.checked,
    bid_end:duration ? catalog.now_minute+duration : null};
  el('edition').close();
  ask(null,{kind:'publish',edition},'Выставить «' + productName(x.product) + ' / '+edition.variant+'», '+edition.units+
    ' шт. по '+price(edition.price_minor)+' у фирмы №'+x.business_id+'?'+
    (duration?' Торги до '+date(edition.bid_end)+'.':''));
};
document.querySelectorAll('[data-close]').forEach(btn => btn.onclick = () => btn.closest('dialog').close());
el('compare').onclick = () => { comparing = !comparing; render(); };
el('filters').oninput = () => { comparing = false; render(); };
el('refresh').onclick = () => refresh();
el('retry').onclick = () => { if (pending) submit(pending); };
mode.onclick = () => { god = !god; refresh(); };
el('back').href = '/#/people?r='+actor;
addEventListener('pageshow', event => { if (event.persisted && !pending) refresh(); });
refresh();
