import test from 'node:test';
import assert from 'node:assert/strict';
import { catalog, PRIMARY, EXPANSIONS, RULES, findServices, prices } from '../../../viewer/app/formats/catalog.js';

test('stable service keys, names, aliases, chronology and one channel', () => {
  const apps = catalog();
  assert.equal(apps.length, 7);
  assert.deepEqual(apps.map(a => a.service_key), ['x','threads','instagram','tiktok','youtube','telegram','discord']);
  assert.deepEqual(findServices(apps, '  TWITTER  ').map(x => x.app_id), [1]);
  assert.equal(findServices(apps,'YouTube Shorts')[0].app_id, 5);
  assert.notEqual(apps[1].app_id, apps[2].app_id);
  assert.equal(apps[4].rules.length, 2);
  assert.deepEqual(catalog({mode:'empty'}), []);
  const timeline = {x:0, youtube:5, discord:20};
  assert.deepEqual(catalog({mode:'chronology', at:5, timeline}).map(x=>x.app_id),[1,5]);
  const renamed = catalog({definitions:[{...PRIMARY[0], name:'Поток', version:2}]});
  assert.equal(findServices(renamed, 'Twitter')[0].service_key, 'x');
  assert.equal(renamed[0].app_id, 1);
  assert.throws(()=>apps[0].features.push('live'));
});

test('closed vocab, no guessed modes, duplicate IDs or ambiguous types', () => {
  const x = PRIMARY[0];
  assert.throws(()=>catalog({definitions:[{...x,app_id:8}]})); // №81 historical context
  for (const bad of [{slots:['constructor']}, {slots:['bulletin','note']}, {slots:['album']},
    {owner_kind:'business'}, {app_id:2**53}, {features:['eval']}, {name:''}]) {
    assert.throws(()=>catalog({definitions:[{...x,...bad}]}));
  }
  for (const extra of [{...x, app_id:9}, {...x, service_key:'other'}]) {
    assert.throws(()=>catalog({definitions:[...PRIMARY,extra]}));
  }
  const all = catalog({definitions:[...PRIMARY, ...EXPANSIONS]});
  assert.equal(all.length,21);
  assert.equal(findServices(all,'').length,7);
  for (const app of all) for (const r of app.rules) {
    const {read,prepare}=prices(r,{text:'Текст'});
    assert.ok(read > 0 && prepare > 0 && Number.isInteger(read) && Number.isInteger(prepare));
    assert.ok(r.ttl===null || r.ttl>0);
    assert.equal(typeof r.repost,'boolean');
    assert.equal(typeof r.search,'boolean');
  }
  assert.equal(RULES.day.ttl,1440);
});
