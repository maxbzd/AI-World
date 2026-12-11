// СОЦСЕТЬ: лента постов, блогеры, вирусные записи (порт social.js).
import { esc, nf, count, plural, shortDate, dayMonth, ls } from '../core/util.js';
import { R, resident, residentName, bus } from '../core/store.js';
import { route, setParams } from '../core/router.js';
import { SX, loadHistory, viralityIndex } from '../core/social.js';
import { avatar } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';

const when = d => { const m = /^(\d{4})-(\d\d)-(\d\d)(?:[ T](\d\d:\d\d))?/.exec(d || ''); return m ? `${dayMonth(d)}${m[4] ? ' · ' + m[4] : ''}` : ''; };

export default function mount(host) {
  const page = createPage(host);
  let shown = 40, viralOnly = false, seen = new Set(), first = true;

  function render() {
    const w = R.world.value;
    if (!w) { host.innerHTML = `<div class="page">${pageHead('Соцсеть', 'Загружаю…')}${R.world.error ? errorBox(R.world, 'мир') : skeletonRows(6)}</div>`; return; }
    const author = route.params.a != null ? Number(route.params.a) : null;
    const isViral = viralityIndex();
    let list = [...SX.posts.values()].sort((a, b) => b.id - a.id);
    if (author != null) list = list.filter(p => p.author === author);
    const viralN = list.filter(isViral).length;
    if (viralOnly) list = list.filter(isViral);
    const bloggers = w.residents.filter(r => r.alive !== false && (r.followers || 0) > 0).sort((a, b) => b.followers - a.followers).slice(0, 8);
    const totalF = w.residents.reduce((s, r) => s + (r.followers || 0), 0);
    const h = SX.history;
    const topics = new Map(); for (const p of SX.posts.values()) if (p.topic) topics.set(p.topic, (topics.get(p.topic) || 0) + 1);
    const hot = [...topics].sort((a, b) => b[1] - a[1]).slice(0, 8);
    const keep = document.getElementById('view').scrollTop;
    host.innerHTML = `<div class="page">
      ${pageHead('Соцсеть', `${count(SX.posts.size, 'пост', 'поста', 'постов')} · ${count(totalF, 'подписчик', 'подписчика', 'подписчиков')} у жителей`, `${h.state === 'loading' ? `<span class="hist-bar"><span class="spinner"></span>загружаю историю…</span>` : ''}`)}
      <div class="soc-layout">
        <div>
          ${author != null ? `<div class="chips" style="margin-bottom:var(--s-3)"><span class="chip gold lg">Посты: ${esc(residentName(author))}<button data-clear aria-label="Показать всех" style="margin-left:6px;display:inline-flex">${icon('close')}</button></span></div>` : ''}
          ${viralN ? `<div class="filters"><button class="chip lg${viralOnly ? ' on' : ''}" id="sx-viral">🔥 ${viralN} ${plural(viralN, 'вирусный', 'вирусных', 'вирусных')}${viralOnly ? ' ✕' : ''}</button><span class="count-line">вирусный = лайков в 4 раза больше обычного у автора</span></div>` : ''}
          ${list.length ? list.slice(0, shown).map(p => {
            const r = resident(p.author), vir = isViral(p), name = p.author_name || residentName(p.author), fresh = !first && !seen.has(p.id);
            return `<article class="card sx-post${vir ? ' viral' : ''}${fresh ? ' fresh' : ''}">
              <div class="sx-ph">${avatar(name, 40, r ? r.alive !== false : true)}<div class="who"><button class="ent" data-r="${p.author}" style="font-weight:600">${esc(name)}</button><small>${r ? nf(r.followers || 0) + ' ' + plural(r.followers || 0, 'подписчик', 'подписчика', 'подписчиков') : ''}${p.topic ? ` · <span class="gold">#${esc(p.topic.replace(/\s+/g, '_'))}</span>` : ''}</small></div><time>${esc(when(p.when || p.date))}</time></div>
              <p class="sx-text">${esc(p.text)}</p>
              <div class="sx-metrics"><span class="m-like">${icon('heart')}${nf(p.likes || 0)}</span><span>${icon('comment')}${nf(p.comments || 0)}</span>${p.newFollowers ? `<span class="pos">${icon('user')}+${nf(p.newFollowers)}</span>` : ''}${vir ? '<span class="chip gold">🔥 вирусный</span>' : ''}</div></article>`;
          }).join('') : emptyState('social', author != null ? 'У этого жителя нет постов' : 'Пока тихо', author != null ? 'Он пока ничего не публиковал.' : 'Здесь появятся посты жителей, как только они начнут публиковать. Прокрутите время вперёд.')}
          ${list.length > shown ? `<div class="load-more"><button class="btn" id="sx-more">Показать ещё</button></div>` : ''}
        </div>
        <aside class="stack">
          <div class="card"><div class="card-h"><h3>Блогеры</h3><span class="sub">по подписчикам</span></div><div class="card-b" style="padding-top:8px">${bloggers.map((r, i) => `<button class="blogger" data-r="${r.id}">${avatar(r.name, 34)}<span class="grow"><b class="ellipsis" style="display:block;font-weight:550">${esc(r.name)}</b><small class="dim">${i === 0 ? '★ ' : ''}${nf(r.followers)} ${plural(r.followers, 'подписчик', 'подписчика', 'подписчиков')}</small></span></button>`).join('') || '<div class="dim">Пока нет блогеров.</div>'}</div></div>
          ${hot.length ? `<div class="card"><div class="card-h"><h3>Темы</h3></div><div class="card-b"><div class="chips">${hot.map(([t, n]) => `<span class="chip">#${esc(t.replace(/\s+/g, '_'))} <span class="cnt">${n}</span></span>`).join('')}</div></div></div>` : ''}
        </aside>
      </div></div>`;
    document.getElementById('view').scrollTop = keep;
    for (const p of SX.posts.values()) seen.add(p.id); first = false;
    host.querySelector('#sx-viral')?.addEventListener('click', () => { viralOnly = !viralOnly; render(); });
    host.querySelector('#sx-more')?.addEventListener('click', () => { shown += 40; render(); });
    host.querySelector('[data-clear]')?.addEventListener('click', () => setParams({}));
  }
  let lastA = route.params.a;
  page.watch([R.world, 'social'], render);
  page.cleanup(bus.on('route', () => { if (route.params.a !== lastA) { lastA = route.params.a; shown = 40; render(); } }));
  R.world.ensure(); loadHistory();
  return page;
}
void when; void shortDate; void bus; void ls;
