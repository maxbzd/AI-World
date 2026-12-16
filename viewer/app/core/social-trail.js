// A public projection. No messages, reflection text, profile information,
// inferences about viewing a post, or links made by matching names/topics.
const id = n => Number.isSafeInteger(n) && n > 0;
const time = n => Number.isSafeInteger(n) && n >= 0;
const pair = (reader, author) => reader + ':' + author;

export class PublicTrail {
  byPost = new Map();
  firstFollow = new Map();
  first = null;
  last = null;
  since = null;
  until = null;

  // History is paged backwards, WS can deliver newer records first.
  ingest(ev) {
    if (!id(ev?.seq) || !time(ev.t)) return false;
    this.first = Math.min(this.first ?? ev.seq, ev.seq);
    this.last = Math.max(this.last ?? ev.seq, ev.seq);
    const date = String(ev.date || '').slice(0,10);
    if (date && (!this.since || date < this.since)) this.since = date;
    if (date && (!this.until || date > this.until)) this.until = date;
    const payload = ev.payload;
    if (ev.kind !== 'action_resolved' || !Array.isArray(payload?.actions)) return false;
    const reader = payload.id;
    if (!id(reader) || reader !== ev.subject) return false;
    let changed = false;
    for (const a of payload.actions) {
      const author = a?.primitive?.who;
      if (a?.ok !== true || a.primitive?.kind !== 'follow' || !id(author) || reader === author ||
          !Array.isArray(a.effects) || a.effects.length !== 1) continue;
      const [who, effect] = a.effects[0] ?? [];
      if (reader !== who || effect?.type !== 'follow' || effect.target !== author) continue;
      const key = pair(reader, author);
      if ((this.firstFollow.get(key) ?? Infinity) <= ev.seq) continue;
      this.firstFollow.set(key, ev.seq); // also excludes earlier ordinary subscriptions
      changed = true;
      const s = a.follow_origin;
      if (payload.actions.length !== 1 || a.minutes !== 2 || a.price != null ||
          !s || !id(s.post) || s.reader !== reader || s.author !== author ||
          !time(s.published) || !time(s.week) || s.published > s.week ||
          s.week - s.published >= 7 * 1440 || ev.t <= s.week || ev.t - s.week >= 1440 ||
          s.decision !== ['follow',reader,author,s.post,s.published,s.week,ev.t].join(':')) continue;
      const group = this.byPost.get(s.post) || new Map();
      group.set(reader, { reader, author, seq:ev.seq, t:ev.t, date:ev.date, published:s.published });
      this.byPost.set(s.post, group);
    }
    return changed;
  }

  confirmed(post, now) {
    if (!id(post?.seq) || !time(post.t) || !time(now) || !post.publicSource) return [];
    return [...(this.byPost.get(post.id)?.values() || [])].filter(r =>
      r.author === post.author && r.published === post.t && r.t <= now &&
      post.seq < r.seq && this.firstFollow.get(pair(r.reader,r.author)) === r.seq
    ).sort((a,b) => a.t - b.t || a.seq - b.seq);
  }

  partial(seen, history) {
    return !this.first || this.first !== 1 || this.last < history.total ||
      seen.size !== this.last || history.state !== 'done';
  }
}

export function publicPost(ev, action, author, effect) {
  return ev.kind === 'action_resolved' && ev.payload?.id === author && ev.subject === author &&
    id(effect.id) && id(author) && action.ok === true && action.primitive?.kind === 'post';
}

// Keep the original history budget but bound each JSON response. Crucially,
// page two of a 5,203-row world must not fetch the newest 4,797 rows again.
export function* historyWindows(head, pages, seen) {
  const lower = Math.max(0, head - pages * 5000);
  for (let end = head; end > lower;) {
    const after = Math.max(lower, end - 1000);
    let needed = false;
    for (let seq = after + 1; seq <= end; seq++) {
      if (!seen.has(seq)) { needed = true; break; }
    }
    yield {after, limit:end-after, needed};
    end = after;
  }
}
