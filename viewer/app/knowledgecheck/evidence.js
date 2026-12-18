// Minimal, offline R6 owner projection. References are for checking a frozen
// extract, never authorization to request another page or alter a world.
(() => {
  'use strict';
  const check = ok => { if (!ok) throw new Error('Несовместимый или неполный снимок'); };
  const id = v => Number.isSafeInteger(v) && v > 0;
  const time = v => Number.isSafeInteger(v) && v >= 0;
  const fields = (o, keys) => {
    const expected = keys.split(' ');
    check(o && typeof o === 'object' && !Array.isArray(o)
      && expected.length === Object.keys(o).length && expected.every(k => Object.hasOwn(o, k)));
  };
  const equals = (a, b) => Array.isArray(a) && a.length === b.length && a.every((x, i) => x === b[i]);
  const targetFields = 'world_id kind id version source_seq author at_minute';
  function same(a, b) {
    fields(a, targetFields);
    return b && targetFields.split(' ').every(k => a[k] === b[k]);
  }

  function verify(d) {
    const own = Object.hasOwn(d, 'personal');
    fields(d, 'format world_id scope now revision posts' + (own ? ' personal' : ''));
    check(d.format === 'knowledgecheck/1' && typeof d.world_id === 'string'
      && /^[\w.-]{1,96}$/.test(d.world_id) && typeof d.scope === 'string'
      && /^[a-f0-9]{32}$/.test(d.scope) && time(d.now) && id(d.revision)
      && Array.isArray(d.posts) && d.posts.length <= 400);
    const posts = new Map(), taken = new Set(), latest = new Map();
    function mark(seq, at) {
      check(id(seq) && seq <= d.revision && !taken.has(seq) && time(at) && at <= d.now);
      taken.add(seq);
    }
    function resolve(t) {
      const p = posts.get(t.id);
      check(p && same(t, p.target));
      return p;
    }
    // One native R6 ActionResolved can carry up to four primitives. A batch
    // shares its sequence, actor and minute; the post ID distinguishes its targets.
    const batches = new Map();
    for (const p of d.posts) {
      fields(p, 'target text topic link');
      const t = p.target;
      fields(t, targetFields);
      check(id(t.id) && !posts.has(t.id) && id(t.author) && t.kind === 'post'
        && t.version === 1 && t.world_id === d.world_id
        && typeof p.text === 'string' && p.text.length <= 1024
        && typeof p.topic === 'string' && p.topic.length <= 128);
      const group=batches.get(t.source_seq);
      if (!group) {
        mark(t.source_seq, t.at_minute);
        batches.set(t.source_seq, {author:t.author, at:t.at_minute, ids:[t.id]});
      } else {
        check(group.author===t.author && group.at===t.at_minute && group.ids.length<4);
        group.ids.push(t.id);
      }
      posts.set(t.id, p);
    }
    for (const {ids} of batches.values()) {
      // Judge allocates consecutive IDs, even if other primitives intervene;
      // the public retention window may clip the start of a batch.
      check(Math.max(...ids)-Math.min(...ids)===ids.length-1);
    }
    const linked = d.posts.filter(p => p.link !== null)
      .sort((a,b) => a.link.attributed_seq - b.link.attributed_seq);
    for (const {target:t, link:l} of linked) {
      fields(l, 'target origin attributed_seq attributed_minute claim root edition supports');
      check(same(l.target, t) && typeof l.supports === 'boolean'
        && l.attributed_seq > t.source_seq && l.attributed_minute >= t.at_minute);
      mark(l.attributed_seq, l.attributed_minute);
      const o = l.origin;
      if (o.relation === 'primary') {
        fields(o,'relation subject supports');
        check(id(o.subject) && l.claim === t.id && l.root === t.id && l.edition === t.id
          && l.supports === o.supports);
      } else {
        const isWitness = o.relation === 'witness';
        const parent = resolve(isWitness ? o.claim : o.parent).link;
        check(parent && l.claim === parent.claim && parent.attributed_seq < t.source_seq
          && parent.attributed_minute <= t.at_minute);
        if (isWitness) {
          fields(o, 'relation claim supports');
          check(parent.origin.relation === 'primary' && t.author !== parent.target.author
            && l.root === t.id && l.edition === t.id && l.supports === o.supports);
        } else if (o.relation === 'correction') {
          fields(o, 'relation parent supports');
          check(parent.target.author === t.author && l.root === parent.root && l.edition === t.id
            && latest.get(l.root) === parent.target.id && l.supports !== parent.supports
            && l.supports === o.supports);
        } else {
          fields(o, 'relation parent');
          check(['quote','retelling'].includes(o.relation) && l.root === parent.root
            && l.edition === parent.edition && l.supports === parent.supports);
        }
      }
      if (l.edition === t.id) latest.set(l.root, t.id);
    }
    const actor = own ? d.personal.actor : null;
    const actions = [], archive = [], best = new Map(), read = new Set();
    function stance(claim) {
      const support = [...(best.get(claim)?.values() || [])].sort((a,b) => a.link.root - b.link.root);
      const yes = support.filter(x => x.link.supports).length, n = support.length;
      return {choice: n === 0 ? 'unread' : yes*2 === n ? 'verify' : yes*2 > n ? 'follow' : 'decline',
        index: n ? Math.floor((yes + 1)*100/(n + 2)) : null, for_count:yes, against_count:n-yes,
        source_refs: support.map(x => x.seq)};
    }
    if (own) {
      const x = d.personal;
      fields(x, 'actor actions archive');
      check(id(actor) && Array.isArray(x.actions) && x.actions.length <= 4096
        && Array.isArray(x.archive) && x.archive.length <= 400);
      let end = 0, last = 0;
      const decided = new Map();
      for (const a of x.actions) {
        fields(a,'seq at actor kind target cost refs opinion followed');
        mark(a.seq, a.at);
        const p = resolve(a.target), l = p.link;
        check(l && l.attributed_seq < a.seq && l.attributed_minute <= a.at && a.actor === actor
          && a.seq > last && a.at >= end && id(a.cost) && a.at + a.cost <= d.now);
        last = a.seq;
        end = a.at + a.cost;
        if (a.kind === 'read') {
          check(a.cost === 2 && !read.has(p.target.id) && equals(a.refs,[l.attributed_seq])
            && a.followed === null && a.opinion === null);
          read.add(p.target.id);
          if (!best.has(l.claim)) best.set(l.claim, new Map());
          const roots = best.get(l.claim);
          const prev = roots.get(l.root);
          // A late quotation does not roll a correction back.
          if (!prev || posts.get(prev.link.edition).link.attributed_seq < posts.get(l.edition).link.attributed_seq)
            roots.set(l.root, {link:l, seq:a.seq});
        } else {
          const expected = stance(l.claim);
          check(a.kind === 'decide' && l.origin.relation === 'primary' && expected.choice !== 'unread');
          fields(a.opinion,'choice index for_count against_count source_refs');
          check(['choice','index','for_count','against_count'].every(k=>a.opinion[k]===expected[k])
            && equals(a.refs, expected.source_refs) && equals(a.opinion.source_refs, expected.source_refs)
            && !equals(decided.get(l.claim), a.refs));
          decided.set(l.claim, a.refs);
          check(expected.choice === 'follow' ? a.cost === 2 && a.followed === l.origin.subject
            && a.followed !== actor : a.cost === 1 && a.followed === null);
        }
        actions.push({...a, claim:l.claim});
      }
      for (const a of x.archive) {
        fields(a,'seq at author post source_seq published');
        mark(a.seq,a.at);
        const t = posts.get(a.post)?.target;
        check(t && t.source_seq === a.source_seq && t.author === a.author && t.author !== actor
          && t.at_minute === a.published && a.seq > a.source_seq && a.at >= a.published);
        archive.push(a);
      }
    }
    return {scope:d.scope, world:d.world_id, revision:d.revision, minute:d.now,
      posts, actor, actions, archive, resolve, stance};
  }
  globalThis.Knowledge115 = Object.freeze({verify});
})();
