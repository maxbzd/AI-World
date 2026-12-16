// A pending marker contains a random key, the original view and a checksum;
// never persist the note, names or amounts. Nothing here sends a request.
const hex = bytes => Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
const valid = ctx => typeof ctx?.scope === 'string' && ctx.scope &&
  Number.isSafeInteger(ctx.revision) && Number.isSafeInteger(ctx.minute) &&
  typeof ctx.digest === 'string' && ctx.digest;

export async function prepareConfirmation(scope, context, command) {
  if (!command.ops.some(o => ['add_cash', 'set_cash', 'shock'].includes(o.op))) return null;
  if (!valid(context) || scope !== context.scope) {
    throw new Error('Сохранение сменилось или игра не поддерживает подтверждения. Откройте мир заново.');
  }
  const slot = 'aiworld.god.pending.v1:' + scope;
  const hash = hex(new Uint8Array(await crypto.subtle.digest(
    'SHA-256', new TextEncoder().encode(JSON.stringify(command)))));
  const raw = localStorage.getItem(slot);
  const saved = raw === null ? null : JSON.parse(raw);
  const same = raw !== null && saved?.hash === hash;
  if (same && (!valid(saved.key) || saved.key.scope !== scope || !/^[0-9a-f]{32}$/.test(saved.key.id))) {
    throw new Error('Не удалось прочесть предыдущее подтверждение. Проверьте журнал.');
  }
  let marker;
  return {
    pending: raw !== null,
    same,
    // Reserve only after the player's explicit choice; check for a different
    // confirmation made in another tab while the review was open.
    reserve(fresh) {
      if (localStorage.getItem(slot) !== raw) throw new Error('Подтверждение изменилось в другом окне.');
      const key = same && !fresh ? saved.key :
        { ...context, id: hex(crypto.getRandomValues(new Uint8Array(16))) };
      marker = JSON.stringify({ key, hash });
      localStorage.setItem(slot, marker);
      if (localStorage.getItem(slot) !== marker) throw new Error('Не удалось сохранить подтверждение.');
      return { confirmation: key, command };
    },
    acknowledge() {
      if (localStorage.getItem(slot) === marker) localStorage.removeItem(slot);
    }
  };
}
