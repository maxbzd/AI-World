// One-shot handoff; no resident name, text or user URL in the OS browser.
export const enabled = (() => {
  try { return localStorage.getItem('aiw.browser101') !== 'off'; }
  catch { return true; }
})();

let pending;
export function offer(world, post) {
  return enabled && Boolean(world?.world_id) &&
    (post.visibility === undefined || post.visibility === 'public') &&
    world.posts?.some(p => p.id === post.id && p.author === post.author &&
      p.text === post.text && (p.visibility === undefined || p.visibility === 'public'));
}
export function fromPost(world,post) {
  if (!offer(world,post)) return false;
  pending = {world:world.world_id,post:post.id,author:post.author};
  return true;
}
export function consume() {
  const next = pending;
  pending = undefined;
  return next;
}

export function fromShell(world,profile) {
  if (enabled && Number.isInteger(profile) && profile>=0 && profile<4) pending = {world,profile};
}
