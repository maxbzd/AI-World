// Recipes are inert JSON. Nothing here looks up a provider or runs user code.
export const DAY = 1440;
export const id = x => Number.isSafeInteger(x) && x > 0;
export const minute = x => Number.isSafeInteger(x) && x >= 0;
export const norm = s => s.normalize('NFKC').toLowerCase().trim();
export const clean = (s, max) => typeof s === 'string' && s.trim() && [...s].length <= max;
export function check(test, reason = 'invalid') {
  if (!test) throw new RangeError(reason);
}

function freeze(root) {
  for (const value of Object.values(root)) if (value && typeof value === 'object') freeze(value);
  return Object.freeze(root);
}

// Game-minute prices, not estimates of what real people spend on real services.
// Visibility lifetime (ttl) is independent from eligibility for the fresh feed.
const rule = (format, label, prepare, read, freshDays, search, repost, options = {}) =>
  ({ format, label, prepare, read, fresh: freshDays * DAY, ttl: null, search, repost,
     scopes: ['public', 'followers'], limit: 800, ...options });
export const RULES = freeze({
  bulletin: rule('short_text', 'Заметка', 4, 1, 2, true, true, { limit: 280 }),
  chain: rule('thread', 'Цепочка', 8, 2, 3, true, true),
  note: rule('short_text', 'Реплика', 5, 2, 3, true, false, { limit: 500 }),
  conversation: rule('thread', 'Разговор', 12, 3, 5, true, false),
  album: rule('photo', 'Альбом', 18, 2, 7, true, true),
  day: rule('story', 'История', 6, 1, 1, false, false, { ttl: DAY }),
  reel: rule('short_video', 'Reels', 21, 1, 4, true, true),
  reelReply: rule('short_video', 'Ролик', 24, 1, 5, true, true),
  snippet: rule('short_video', 'Shorts', 27, 1, 7, true, true),
  episode: rule('long_video', 'Выпуск', 70, 2, 14, true, true, { limit: 2000 }),
  broadcast: rule('channel', 'Рассылка', 15, 3, 5, true, true),
  chat: rule('short_text', 'Беседа', 3, 1, 2, false, false, { scopes: ['private', 'group'] }),
  room: rule('short_text', 'Комната', 2, 1, 1, false, false, { scopes: ['group'] }),
  flash: rule('short_text', 'Однократная записка', 2, 1, 1, false, false,
              { scopes: ['private'], ttl: 60 }),
  letter: rule('channel', 'Письмо', 30, 6, 7, true, false),
});

export const PRIMARY = freeze([
  { app_id: 1, service_key: 'x', name: 'X (Twitter)', aliases: ['Twitter'],
    slots: ['bulletin', 'chain'], features: ['quote'], layout: 'wire', ranking: 'fresh' },
  { app_id: 2, service_key: 'threads', name: 'Threads',
    slots: ['note', 'conversation'], features: ['reply'], layout: 'branch', ranking: 'friends' },
  { app_id: 3, service_key: 'instagram', name: 'Instagram',
    slots: ['album', 'day', 'reel'], features: ['grid', 'pin'], layout: 'grid', ranking: 'friends' },
  { app_id: 4, service_key: 'tiktok', name: 'TikTok',
    slots: ['reelReply'], features: ['video_reply'], layout: 'portrait', ranking: 'interest' },
  { app_id: 5, service_key: 'youtube', name: 'YouTube', aliases: ['YouTube Shorts'],
    slots: ['snippet', 'episode'], features: ['playlist', 'live'], layout: 'theatre', ranking: 'interest' },
  { app_id: 6, service_key: 'telegram', name: 'Telegram',
    slots: ['chat', 'broadcast'], features: ['channel', 'direct', 'groups', 'forward'],
    layout: 'paper', ranking: 'fresh' },
  { app_id: 7, service_key: 'discord', name: 'Discord',
    slots: ['room'], features: ['rooms', 'voice'], layout: 'hall', ranking: 'invite' },
]);

// Profile data does not turn the required feature on. Deliberate activation only.
export const EXPANSIONS = freeze([
  ['facebook','Facebook',['bulletin','chat'],['groups','contacts','event'],'Дружба, группа, встреча и явка'],
  ['reddit','Reddit',['conversation','room'],['groups','reply','forum'],'Голоса, модерация и ветки'],
  ['snapchat','Snapchat',['day','flash'],['direct','keepsake'],'Сюжет дня и разрешённое сохранение'],
  ['pinterest','Pinterest',['album'],['board'],'Совместные и личные доски с источником'],
  ['linkedin','LinkedIn',['bulletin'],['contacts','career'],'Опыт, рекомендация, отклик и собеседование'],
  ['twitch','Twitch',['episode','room'],['live','groups','stream'],'Эфир, чат, клип и переход канала'],
  ['whatsapp','WhatsApp',['chat','day'],['groups','direct','call'],'Статус, чат и согласованный звонок'],
  ['signal','Signal',['flash'],['direct','consent'],'Согласие, срок хранения и уведомления'],
  ['viber','Viber',['room'],['groups','notice'],'Местные объявления администратора'],
  ['vk','VK',['bulletin','room'],['groups','music','event'],'Песня и встреча сообщества'],
  ['bluesky','Bluesky',['bulletin'],['curation'],'Импорт публичной подборки без подписок'],
  ['mastodon','Mastodon',['room','bulletin'],['rooms','federation'],'Правила серверов и связи между ними'],
  ['patreon','Patreon',['letter'],['support'],'Уровни доступа и отмена со следующего периода'],
  ['substack','Substack',['letter'],['support','mailing'],'Рассылка, архив и разные права чтения'],
].map(([service_key, name, slots, features, test], index) => ({
  service_key, name, slots, features, test, app_id: 101 + index,
  layout: 'paper', ranking: 'fresh', status: 'prototype',
})));

const allowed = new Set([...PRIMARY, ...EXPANSIONS].flatMap(s => s.features));

/** Compile a versioned, closed vocabulary; callers assign stable IDs. */
export function catalog({ mode = 'modern', at = 0, timeline = {}, definitions = PRIMARY } = {}) {
  check(['modern', 'chronology', 'empty'].includes(mode) && minute(at) && Array.isArray(definitions));
  if (mode === 'empty') return [];
  const ids = new Set(), keys = new Set();
  const result = [];
  for (const d of definitions) {
    const { app_id, service_key, name, slots, features, aliases = [], layout, ranking,
      version = 1, status = 'live', owner_kind = 'system', owner_id = null } = d;
    check(id(app_id) && app_id !== 8 && id(version) && !ids.has(app_id) && !keys.has(service_key), 'identity');
    check(clean(service_key, 64) && /^[a-z][a-z0-9_-]*$/.test(service_key) && clean(name, 80));
    check(['prototype', 'live', 'paused', 'closed'].includes(status) &&
      (owner_kind === 'system' ? owner_id === null : ['resident','business'].includes(owner_kind) && id(owner_id)));
    check(Array.isArray(aliases) && aliases.every(s => clean(s, 80)));
    check(['fresh','interest','friends','invite'].includes(ranking));
    check(['wire','branch','grid','portrait','theatre','paper','hall'].includes(layout));
    check(Array.isArray(features) && features.every(x => allowed.has(x)), 'unsupported');
    check(Array.isArray(slots) && slots.length > 0 && slots.every(x => typeof x === 'string' && Object.hasOwn(RULES, x)), 'slot');
    const rules = slots.map(x => RULES[x]), formats = rules.map(r => r.format);
    const pairs = rules.flatMap(r => r.scopes.map(s => r.format + ':' + s));
    check(new Set(pairs).size === pairs.length, 'ambiguous-format');
    for (const [feature, required] of [['quote','short_text'], ['video_reply','short_video'],
      ['playlist','long_video'], ['live','long_video'], ['channel','channel'], ['board','photo'],
      ['support','channel'], ['voice','short_text']]) {
      check(!features.includes(feature) || formats.includes(required), 'missing-format');
    }
    ids.add(app_id); keys.add(service_key);
    if (mode === 'chronology' && (!Object.hasOwn(timeline, service_key) ||
        !minute(timeline[service_key]) || timeline[service_key] > at)) continue;
    result.push({ app_id, service_key, name, aliases: [...aliases], status, version, owner_kind, owner_id,
      capabilities: ['follow', ...new Set(formats)], rules, features: [...features], layout, ranking });
  }
  return freeze(result);
}

export function findServices(apps, query) {
  const q = norm(query);
  return apps.filter(a => a.status === 'live' &&
    [a.name, a.service_key, ...a.aliases].some(s => norm(s).includes(q)));
}

/** Both costs are whole game minutes; a duration in the game is not a video URL. */
export function prices(rule, p) {
  const extra = Math.floor([...p.text].length / 100);
  const duration = p.duration_minutes ?? 0, shots = p.scenes?.length ?? 0;
  const prepare = rule.prepare + extra * 2 + shots * 3 + duration * 2;
  const read = rule.read + extra + Math.floor(shots / 3) + duration;
  check(id(prepare) && id(read));
  return { prepare, read };
}
