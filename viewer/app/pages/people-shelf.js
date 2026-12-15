// Saved membership, not a saved predicate. No cross-world lookup by seed:
// a copied world can contain the very same seed, people and starting date.
export const scope = w => typeof w?.world_id === 'string' && w.world_id.trim() ? w.world_id : null;
export const MAX_LISTS = 24;
const validId = id => Number.isSafeInteger(id) && id > 0;
export const validName = name => typeof name === 'string' && !!name.trim() &&
  name.length <= 48 && !/[\p{Cc}\u202a-\u202e\u2066-\u2069]/u.test(name);
const validLists = lists => Array.isArray(lists) && lists.length <= MAX_LISTS &&
  lists.every(x => validName(x?.label) && Array.isArray(x.ids) && x.ids.length &&
    x.ids.every(validId) && new Set(x.ids).size === x.ids.length) &&
  new Set(lists.map(x => x.label)).size === lists.length;

export function shelf(worldId, storage = () => localStorage) {
  const key = worldId && 'aiw.people.v1:' + worldId;
  let saved;
  const result = { key, lists: [], error: '' };
  if (!key) return { ...result, error: 'Нет ID мира: локальные подборки недоступны.' };
  try {
    saved = storage().getItem(key);
    if (saved !== null) {
      const data = JSON.parse(saved);
      if (!validLists(data)) throw Error();
      result.lists = data;
    }
  } catch {
    return { ...result, error: 'Не удалось прочесть подборки. Проверьте хранилище браузера.' };
  }
  result.write = lists => {
    if (!validLists(lists)) return 'Проверьте название, состав и количество подборок.';
    try {
      const db = storage();
      if (db.getItem(key) !== saved) return 'Подборки изменились в другом окне. Обновите страницу.';
      const next = JSON.stringify(lists);
      db.setItem(key, next);
      if (db.getItem(key) !== next) return 'Не удалось подтвердить сохранение.';
      saved = next;
      result.lists = lists;
      return '';
    } catch {
      return 'Не удалось записать подборки. Проверьте доступ и свободное место.';
    }
  };
  return result;
}
