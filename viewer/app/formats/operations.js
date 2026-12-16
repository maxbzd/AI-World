// The host authenticates the principal, supplies IDs, time and remaining minutes,
// validates commands by №81/83, and persists the resulting event exactly once.
// This reducer has no I/O, timer, history log or own source of IDs.
import { check, id, minute, clean, norm, prices } from './catalog.js';
import { account, edge, service, readable, roomAccess, blocked, has, ruleFor } from './feed.js';

const clamp = n => Math.min(50, Math.max(-50, n));

function makePost(s, app, me, r, postId) {
  const p = r.payload, rule = ruleFor(app,p);
  check(rule && clean(p.text,rule.limit) && clean(p.topic,64), 'format');
  check(id(postId) && !Object.hasOwn(s.posts,postId), 'post-id');
  const actor = me.account_id, expires = rule.ttl === null ? null : s.now + rule.ttl;
  check(expires === null || minute(expires));
  const out = { app_id:app.app_id, account_id:actor, post_id:postId, version:app.version,
    format:p.format, text:p.text, topic:p.topic.trim(), visibility:p.visibility,
    created_minute:s.now, origin_post_id:null, expires_minute:expires };
  if (p.visibility === 'group') {
    check(roomAccess(s,app,p.room_id,actor,true), 'not-a-writer');
    out.room_id = p.room_id;
  } else if (p.visibility === 'private') {
    const recipient = account(s,p.recipient_id);
    check(has(app,'direct') && recipient && recipient.app_id === app.app_id &&
      recipient.account_id !== actor && !blocked(s,p.recipient_id,actor), 'recipient');
    if (has(app,'consent')) {
      const consent = s.consent?.[edge(p.recipient_id,actor)];
      check(consent?.approved === true && id(consent.ttl) && consent.ttl <= rule.ttl, 'consent');
      out.expires_minute = s.now + consent.ttl;
      out.permission_id = consent.permission_id;
    }
    out.recipient_id = p.recipient_id;
  }
  if (p.format === 'channel' && has(app,'channel')) {
    check(me.publisher === true, 'channel-right');
  }
  if (p.format === 'thread' || p.format === 'photo' || p.format.endsWith('_video')) {
    const video = p.format.endsWith('_video');
    const min = p.format === 'photo' ? 1 : 2;
    check(Array.isArray(p.scenes) && p.scenes.length >= min && p.scenes.length <= 12 &&
      p.scenes.every(x => clean(x,200)), 'scenes');
    out.scenes = [...p.scenes];
    if (video) {
      const short = p.format === 'short_video';
      check(clean(p.title,120) && id(p.duration_minutes) &&
        (short ? p.duration_minutes <= 3 : p.duration_minutes >= 4 && p.duration_minutes <= 240),
        'duration');
      out.title = p.title;
      out.duration_minutes = p.duration_minutes;
      if (p.series !== undefined || p.episode !== undefined) {
        check(!short && has(app,'playlist') && clean(p.series,80) && id(p.episode), 'playlist');
        check(!Object.values(s.posts).some(o => o.account_id === actor && o.series &&
          norm(o.series) === norm(p.series) && o.episode === p.episode), 'episode');
        out.series = p.series.trim();
        out.episode = p.episode;
      }
      if (p.live_at !== undefined) {
        check(!short && has(app,'live') && minute(p.live_at) && p.live_at >= s.now &&
          minute(p.live_at + p.duration_minutes), 'broadcast');
        out.live_at = p.live_at;
      }
    }
  }
  if (p.tier !== undefined) {
    check(has(app,'support') && p.format === 'channel' && id(p.tier) && p.tier <= 3,'tier');
    out.tier = p.tier;
  }
  if (p.song !== undefined) {
    check(has(app,'music') && clean(p.song,100), 'music');
    out.song = p.song;
  }
  if (p.allow_keep === true) {
    check(has(app,'keepsake'));
    out.allow_keep = true;
  }
  if (r.kind !== 'publish') {
    const source = s.posts[r.target_id];
    check(r.target_kind === 'post' && source?.post_id === r.target_id && readable(s,app,actor,source) &&
      (source.live_at === undefined || source.live_at <= s.now) &&
      source.visibility === 'public' && !source.tier && ruleFor(app,source).repost &&
      account(s,source.account_id).visibility === 'public', 'source');
    check((r.kind === 'quote' && has(app,'quote') && p.format === 'short_text') ||
      (r.kind === 'video_reply' && has(app,'video_reply') &&
        p.format === 'short_video' && source.format === 'short_video') ||
      (r.kind === 'repost' && p.format === source.format &&
        p.visibility === 'public'), 'source-format');
    out.origin_post_id = source.post_id;
  } else {
    check(r.target_kind === 'account' && r.target_id === actor && p.origin_post_id == null,'author');
  }
  out.prices = prices(rule,out);
  return out;
}

// Copy-on-write one table at a time. No mutation of the host's input on rejection.
function put(s, table, key, value) {
  return { ...s, [table]: { ...s[table], [key]:value } };
}
function learn(s, viewer, author, score) {
  const key = edge(viewer,author);
  return put(s,'preferences',key,clamp((s.preferences[key] ?? 0) + score));
}

function act(s, context, r, me, app, other) {
  const viewer = me.account_id;
  if (['publish','quote','video_reply','repost'].includes(r.kind)) {
    const post = makePost(s,app,me,r,context.post_id);
    let next = put(s,'posts',post.post_id,post);
    let cost = post.prices.prepare;
    if (r.kind === 'video_reply' || r.kind === 'quote') {
      const src = s.posts[r.target_id], key = edge(viewer,src.post_id);
      if (src.account_id !== viewer) {
        next = learn(next,viewer,src.account_id,18);
        if (!Object.hasOwn(s.seen,key)) {
          check(id(src.prices?.read), 'cost-unknown');
          cost += src.prices.read;
          next = put(next,'seen',key,r.kind);
        }
      }
    }
    return { next, cost, post };
  }
  if (r.kind === 'voice') {
    check(has(app,'voice') && r.target_kind === 'room' &&
      roomAccess(s,app,r.target_id,viewer,true), 'room');
    const { partner, duration } = r.payload;
    const peer = account(s,partner);
    check(peer && peer.app_id === app.app_id && peer.owner_id !== me.owner_id &&
      !blocked(s,viewer,partner) && roomAccess(s,app,r.target_id,partner,true) &&
      id(duration) && duration <= 120 && minute(s.now + duration) &&
      s.voiceInvites[edge(partner,viewer)] === r.target_id, 'invitation');
    for (const person of [me,peer]) {
      check((s.busy[person.owner_id] ?? 0) <= s.now &&
        s.freeUntil[person.owner_id] >= s.now + duration &&
        s.minutes[person.owner_id] >= duration, 'busy');
    }
    let next = put(s,'minutes',peer.owner_id,s.minutes[peer.owner_id]-duration);
    next = put(next,'voiceInvites',edge(partner,viewer),null);
    next = put(next,'busy',peer.owner_id,s.now + duration);
    return { next:put(next,'busy',me.owner_id,s.now + duration), cost:duration, peer:peer.owner_id };
  }
  if (['read','skip','finish','forward','pin'].includes(r.kind)) {
    const p = s.posts[r.target_id];
    check(r.target_kind === 'post' && p?.post_id === r.target_id && readable(s,app,viewer,p), 'unavailable');
    if (r.kind === 'pin') {
      check(has(app,'pin') && p.account_id === viewer && p.expires_minute === null,'pin');
      return { next:put(s,'pins',viewer,p.post_id), cost:1 };
    }
    if (r.kind === 'forward') {
      const to = r.payload.recipient_id;
      check(has(app,'forward') && account(s,to)?.app_id === app.app_id &&
        to !== viewer && !blocked(s,to,viewer), 'recipient');
      // The link is available even after revocation. Its body is resolved at open time.
      return { next:put(s,'linksSent',context.event_id,
        { from:viewer, to, post_id:p.post_id, app_id:app.app_id }), cost:1 };
    }
    check(p.account_id !== viewer && (p.live_at === undefined || s.now >= p.live_at), 'self-or-future');
    check(id(p.prices?.read), 'cost-unknown');
    const video = p.format.endsWith('_video');
    check(video ? r.kind !== 'read' : r.kind === 'read', 'reading');
    const key = edge(viewer,p.post_id);
    check(!Object.hasOwn(s.seen,key),'already-seen');
    const signal = r.kind === 'skip' ? -25 : r.kind === 'finish' ? 12 : 5;
    const next = learn(put(s,'seen',key,r.kind),viewer,p.account_id,signal);
    return { next, cost:r.kind === 'skip' ? 1 : p.prices.read };
  }
  check(typeof other === 'function', 'unsupported');
  return other(s,context,r,me,app);
}

function rejected(s,reason) {
  return { next:s, event:null, result:{accepted:false,reason,event_ids:[], revision:s.revision,
    cost_minutes:0, amount_minor:0} };
}

/**
 * Pure planning. Caller commits only *after* the same input is confirmed (see applyConfirmed).
 * context.previous must be a lookup of the request ID in the host journal (null if new).
 * Never retain an extra copy of message bodies in an idempotency table here.
 */
export function plan(s, context, r, other) {
  try {
    check(s.enabled === true && clean(s.world_id,128) && context.world_id === s.world_id && r?.world_id === s.world_id, 'world');
    const viewer = context.account_id, me = account(s,viewer);
    check(me && me.account_id === r.actor_account_id && minute(me.owner_id) && me.owner_id === context.resident_id &&
      me.owner_kind === 'resident', 'principal');
    const app = service(s,me.app_id);
    check(app && minute(s.revision) && clean(r.request_id,100), 'service');
    const previous = context.previous;
    check(previous === null || previous?.receipt, 'lookup');
    if (previous) {
      check(previous.request === JSON.stringify(r), 'request-conflict');
      return { next:s, event:null, result:structuredClone(previous.receipt) };
    }
    check(id(r.target_id) && typeof r.kind === 'string' && r.payload &&
      typeof r.payload === 'object' && !Array.isArray(r.payload));
    check(s.revision === r.expected_revision && id(s.revision + 1) && s.now >= (s.lastMinute ?? 0) &&
      id(context.event_id) && context.event_id > (s.lastEvent ?? 0), 'revision');
    check((s.busy[me.owner_id] ?? 0) <= s.now, 'busy');
    const {next, cost, post, peer} = act(s,context,r,me,app,other);
    const available = s.minutes[me.owner_id];
    check(minute(available) && minute(cost) && available >= cost,'budget');
    const result = {accepted:true,reason:null,event_ids:[context.event_id],revision:s.revision+1,
      cost_minutes:cost, amount_minor:0};
    const event = { event_id:context.event_id, at_minute:s.now, app_id:app.app_id,
      actor_account_id:viewer, kind:r.kind, target_kind:r.target_kind, target_id:r.target_id,
      parent_id:r.kind === 'reply' ? r.payload.parent_id : null,
      origin_post_id:post?.origin_post_id ?? null, text:post?.text ??
        (['comment','reply'].includes(r.kind) ? r.payload.text : null),
      visibility:post?.visibility ?? (['forward','share','read','skip','finish','keep','vote','pin'].includes(r.kind) ? 'private' :
        r.target_kind === 'post' ? s.posts[r.target_id]?.visibility ?? null : null) };
    if (post) event.post_id = post.post_id;
    if (peer) event.co_debit = {resident_id:peer, cost_minutes:cost};
    const updated = put(next,'minutes',me.owner_id,available-cost);
    return { next:{...updated,revision:result.revision,lastEvent:context.event_id,lastMinute:s.now}, event,result };
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
    return rejected(s,error.message);
  }
}

export function applyConfirmed(s, context, r, confirmation, other) {
  const action = plan(s,context,r,other);
  if (!action.event) return action;
  // Bind the entire typed intent, including non-text fields and the cost.
  if (!confirmation || JSON.stringify([action.event,action.result,r]) !==
      JSON.stringify([confirmation.event,confirmation.result,confirmation.request])) {
    return rejected(s,'confirmation');
  }
  return action;
}
