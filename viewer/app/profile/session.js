// Legacy /api/events has no save identifier. A stale Desktop tab must
// never retry a failed read against the new save and label it with old
// names. Bracket the shared load with two fresh, small, ID-bearing reads.
// This guard is local to Social; atomic checks belong in the engine.
import { api } from '../core/api.js';
import { R } from '../core/store.js';
import { loadHistory, SX } from '../core/social.js';
import { emptyState } from '../ui/kit.js';

let boundWorld;
let changed = false;

export function saveGate(page,host,profiles,render) {
  let phase = 'idle', destroyed = false;
  page.cleanup(()=>{destroyed=true;});

  async function matches(id) {
    if (id==null) return true; // Standalone R6 serves a single world.
    const current = (await api.news(1,1))?.overview?.world_id;
    if (!current) throw new Error('unverified save');
    return current===id && R.world.value?.world_id===id;
  }
  async function load(id) {
    phase = 'checking';
    try {
      if (!await matches(id)) changed = true;
      if (destroyed || changed) return;
      await loadHistory();
      if (!await matches(id)) changed = true;
      phase = 'ready';
    } catch {
      phase = 'offline';
    } finally {
      if (!destroyed) render();
    }
  }

  page.on(host,'click',e=>{
    if (e.target.closest('[data-pf-reload]')) {
      // Drop all old entity IDs, WS, pending promises and cached history together.
      history.replaceState({d:0},'', '#/social');
      location.reload();
    } else if (e.target.closest('[data-retry-history]') && phase!=='checking') {
      phase = 'idle';
      render();
    }
  });
  return world=>{
    boundWorld ??= world.world_id;
    if (world.world_id!==boundWorld) changed = true;
    if (phase==='idle' && !changed) load(world.world_id);
    if (phase==='ready' && !changed) return true;
    profiles.cancel();
    let body;
    if (changed) {
      document.querySelector('dialog.sx-source[open]')?.close();
      body = emptyState('alert','Открыт другой мир',
        'Обновите вкладку, чтобы не смешать публикации и имена из разных сохранений.',
        '<button class="btn" data-pf-reload>Обновить мир</button>');
    } else if (phase==='offline') {
      body = emptyState('alert','Мир не подтверждён','Не удалось проверить сохранение.',
        '<button class="btn" data-retry-history>Повторить</button>');
    } else {
      const h=SX.history;
      body = emptyState('social','Читаем историю',
        h.state==='loading' && h.total ? h.loaded+' из '+h.total : 'Проверяем сохранение…');
    }
    host.innerHTML='<div class="page" role="status">'+body+'</div>';
    return false;
  };
}
