// Run against the unmodified module extracted by SHA from PR #78. No network needed.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
const [path,projection]=process.argv.slice(2), bytes=readFileSync(path);
const sha=createHash('sha1').update('blob '+bytes.length+'\0').update(bytes).digest('hex');
assert.equal(sha,'7617f7697e265adcb1fef4e77034e007c601c1f0');
const {catalog,EXPANSIONS,findServices,prices}=await import(pathToFileURL(resolve(path)));
const catalog84=catalog({definitions:EXPANSIONS});
const clubs=JSON.parse(readFileSync(projection)).view.clubs;
const witness=[];
for(const name of ['facebook','vk']){
 const [local]=clubs.filter(c=>c.surface===name);
 assert.ok(local?.member);const app=catalog84.find(a=>a.service_key===local.surface);
 assert.equal(app.status,'prototype');assert.ok(app.features.includes('groups')&&app.features.includes('event'));
 assert.deepEqual(findServices(catalog84,name),[]);
 const rule=app.rules.find(r=>r.scopes.includes('group'));
 assert.ok(rule);assert.equal(rule.repost,false);assert.ok(!rule.scopes.includes('public'));
 witness.push({service_key:name,club:local.id,catalog_id:app.app_id,status:app.status,group_format:rule.format,fixture_quote:prices(rule,{text:'Встреча в парке'})});
}
console.log(JSON.stringify({catalog_commit:'556107e7084f6d724e47879422b252af8f212c35',blob:sha,witness,scope:'native club projection vs #84 catalog only, no #94 or joined feed'}));
