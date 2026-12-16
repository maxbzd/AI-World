import assert from 'node:assert/strict';
import {test} from 'node:test';
import {date, keyFrom, lookup, pointer, read} from '../../../viewer/app/webcheck/archive.mjs';

const world_id = 'sim-107';
const key = {world_id, site_id:12, page_id:19, version:1};
function issue(version) {
  const title = 'Встреча ' + version;
  return {...key, version, title, state:'published', visibility:'public', owner_id:5,
    author:5, source_seq:17 + version*2, published_seq:18 + version*2, at_minute:version,
    route:'/start', content:{title, blocks:[{kind:'text', text:'Анонс'}]}};
}
function source(transform = () => {}, current = 2) {
  let call = 0;
  return async ref => {
    const data = ref.page_id ? issue(ref.version ?? current) : [];
    const result = {world_id, revision:500, minute:9000, data};
    transform(result, ++call, ref);
    return result;
  };
}
const probe = (change, k = key) => read(k, undefined, source(change));
test('stable chronology includes disclosed identity; never redirect', async () => {
  const result = await probe();
  assert.deepEqual(result.history.map(h => h.key.version), [2,1]);
  assert.equal(result.view.data.author, 5);
  assert.deepEqual(pointer(result.view.data), key);
  assert.doesNotMatch(JSON.stringify(result.history), /Анонс|Встреча/);
  assert.match(date(1440), /2 января 2019/);
});
test('bounded pagination across 128 editions', async () => {
  const result = await read({...key,version:48}, undefined, source(undefined,128));
  assert.deepEqual(result.history.map(h => h.key.version), [128,50,49,48,47,46]);
});
test('withdrawn link has no title or alternate', async () => {
  const result = await probe((x, i) => { if (i === 1) x.data = null; });
  assert.equal(result.view.data, null);
  assert.deepEqual(result.history, []);
});
test('no path from re-published issue to withdrawn predecessors', async () => {
  const result = await probe((x, i, ref) => { if (ref.version === 1) x.data = null; }, {...key,version:2});
  assert.deepEqual(result.history.map(x => x.key.version), [2]);
});
test('reject malformed deep links', () => {
  const raw = String(new URLSearchParams(key));
  assert.deepEqual(keyFrom(raw), key);
  for (const value of ['','1.1','001','0','129','1&version=2','1&actor=3','9007199254740993'])
    assert.throws(() => keyFrom(raw.slice(0,-1) + value));
  assert.throws(() => keyFrom('world_id='));
});
for (const [k,value] of Object.entries({visibility:'private', state:'draft', version:2, world_id:'other',
  site_id:4, page_id:8, published_seq:501, source_seq:20, at_minute:9001, author:0, editors:[], title:'other'})) {
  test('reject wrong ' + k, async () => {
    await assert.rejects(probe((x,i) => { if (i === 1) x.data[k] = value; }));
  });
}
test('reject late transition after successful read', async () => {
  await assert.rejects(probe(x => { if (Array.isArray(x.data)) x.revision++; }));
});
test('unknown or private block fields fail closed', async () => {
  for (const block of [{kind:'text',text:'видно',note:'нет'}, {kind:'contacts',resident_id:7},
      {kind:'document',title:'a',text:''}, {kind:'photo',image:{city:'elsewhere',alt:'x'}}, {kind:'other'}]) {
    await assert.rejects(probe((x, i) => { if (i === 1) x.data.content.blocks.push(block); }));
  }
});
test('never expose private card metadata', async () => {
  await assert.rejects(probe((x, i) => {
    if (i === 1) x.data = [{...key, title:'X',state:'draft',visibility:'private',route:'/start',owner_id:5}];
  }, {world_id}));
});
test('unrelated page/post references do not navigate to a public edition', async t => {
  const address = 'club.sim/start';
  const link = {world_id, address, hops:[{domain_id:12, tenure_seq:12, binding_seq:21}],
    destination:{world_id, kind:'page', id:19, version:1, site_id:12}};
  t.mock.method(globalThis, 'fetch', async (path, init) => {
    assert.equal(path, '/api/browser');
    assert.deepEqual(JSON.parse(init.body), {op:'lookup', address});
    assert.equal(init.redirect, 'error');
    return Response.json({world_id,resolution:{state:'open', link}});
  });
  assert.deepEqual(await lookup(world_id, address), key);
  link.destination.kind = 'post';
  await assert.rejects(lookup(world_id, address));
  link.destination.kind = 'page';
  link.destination.world_id = 'other';
  await assert.rejects(lookup(world_id, address));
  await assert.rejects(lookup(world_id, 'wrong'));
});

test('reject regressions in edition time even with increasing seq', async () => {
  await assert.rejects(probe((x,i) => { if (i === 1) x.data.at_minute = 3; }));
});
test('require identical content for repeated latest edition at one revision', async () => {
  await assert.rejects(probe((x,i) => {
    if (i === 2) x.data.content.blocks[0].text = 'Несовпадение';
  }, {...key,version:2}));
});
test('ID of a real site is allocated no later than its page', async () => {
  await assert.rejects(probe(x => { if (x.data?.site_id) x.data.site_id = 40; }, {...key,site_id:40}));
});
test('boundary date is derived from the actual R6 epoch', () => {
  assert.match(date(4197598560), /31 декабря 9999/);
});

test('the entire schedule must fit the R6 calendar', async () => {
  const add = start => x => {
    if (x.data?.content) x.data.content.blocks.push({kind:'schedule', title:'Занятие',
      start_minute:start,duration_minutes:60});
  };
  await probe(add(4197598500));
  await assert.rejects(probe(add(4197598501)));
});
test('enforce the 32 KiB content limit in UTF-8, not characters', async () => {
  const add = n => x => {
    if (x.data?.content) x.data.content.blocks = Array.from({length:n},
      () => ({kind:'document', title:'Графика', text:'Б'.repeat(8000)}));
  };
  await probe(add(2));
  await assert.rejects(probe(add(3)));
});

test('a readable public edition and its directory card may omit both identities', async () => {
  function redact(x) {
    for (const p of Array.isArray(x.data) ? x.data : [x.data]) {
      delete p.owner_id;
      delete p.author;
    }
  }
  const result = await probe(redact);
  assert.equal(result.view.data.content.blocks[0].text, 'Анонс');
  assert.equal(Object.hasOwn(result.view.data,'owner_id'), false);
  const list = await read({world_id}, undefined, async ref => {
    const data = ref.after ? [] : [{...key, title:'Анонс', state:'published', visibility:'public', route:'/start'}];
    return {world_id, revision:500, minute:9000, data};
  });
  assert.equal(list.view.data.length, 1);
});
test('do not infer a coeditor from publication or allow unattributed contacts', async () => {
  const result = await probe(x => { if (x.data?.author) delete x.data.author; });
  assert.equal(result.view.data.owner_id, 5);
  assert.equal(Object.hasOwn(result.view.data,'author'), false);
  for (const change of [
    x => { x.author = 7; },
    x => { delete x.owner_id; },
    x => { x.owner_id = null; },
    x => { x.owner_id = 4294967296; },
    x => { delete x.owner_id; delete x.author; x.content.blocks.push({kind:'contacts',resident_id:5}); },
    x => { delete x.author; x.profile = 7; },
  ]) await assert.rejects(probe((x,i) => { if (i===1) change(x.data); }));
});

test('a redacted contact-only edition does not hide other approved pinned versions', async () => {
  const skip = (x, _, ref) => { if (ref.version === 2) x.data = null; };
  const withGap = await read(key, undefined, source(skip,3));
  assert.deepEqual(withGap.history.map(x => x.key.version), [3,1]);
  const withoutTip = await probe((x, _, ref) => {
    if (ref.page_id && ref.version === undefined) x.data = null;
  });
  assert.deepEqual(withoutTip.history.map(x => x.key.version), [1]);
});
