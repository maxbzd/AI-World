// Runtime opt-out does not alter the save or register a hidden route.
export const enabled = (() => {
  try { return localStorage.getItem('aiw.internet98') !== 'off'; }
  catch { return true; }
})();

export const ticket = () => crypto.getRandomValues(new Uint32Array(4)).join('-');
let pending = null;

export function fromDossier(scope, resident) {
  pending = { scope, resident, key: ticket() };
  return { n98: pending.key };
}

export function takeDossier(key) {
  const request = pending;
  pending = null;
  return request?.key === key ? request : null;
}
