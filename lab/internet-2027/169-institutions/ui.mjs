// Component-level contracts; does not claim browser, server, or Windows coverage.
import test from 'node:test';
import assert from 'node:assert/strict';
globalThis.location ??= new URL('http://127.0.0.1/');
const {society}=await import('../../../viewer/app/ui/resident-society.js');
const council={group:1,chair:2,name:'Клуб 1',team:[1,2],members:2,yes:0,no:0,required:2};
const row={group:1,version:1,floor:'chair',since:'2019-03-03',phase:'scheduled',proposed_floor:'members',quorum_percent:67,deadline:'2019-04-01 09:15',effective_if_passed:'2019-04-02 09:15',required:2,yes:1,no:0,abstained:1};
const render=(charters,cs=[council])=>society({id:2,society:{reports:[],invitations:[],orders:[],councils:cs},club_charters:charters},'has_councils');
test('old dossiers and unrelated clubs do not gain a charter panel',()=>{
 for(const input of [undefined,[],[{...row,group:7}]])assert.doesNotMatch(render(input),/data-keep="charter-/);
});
test('version, actual right, effective time, turnout and the accessible disclosure',()=>{
 const html=render([row]);
 for(const s of ['<summary>Устав · версия 1</summary>','только организатор','2019-04-02 09:15','воздержались: 1','кворум: 2','ещё не действует','вносить вопросы может любой участник','67%'])assert.ok(html.includes(s),s);
});
test('different failed outcomes remain distinguishable',()=>{
 for(const [phase,label] of [['no_quorum','Нет кворума'],['tie','Ничья'],['rejected','Отклонено']]){
  const html=render([{...row,phase}]);
  assert.ok(html.includes(label));assert.ok(!html.includes('Новые права с'));
 }
});
test('restricted fields are never rendered; displayed date and names are escaped',()=>{
 const html=render([{...row,floor:'members',reason:'PRIVATE',comments:[[1,'PRIVATE']],since:'<raw-date>'}],[{...council,name:'<club-name>'}]);
 assert.ok(!html.includes('PRIVATE'));assert.ok(html.includes('&lt;raw-date&gt;'));assert.ok(html.includes('&lt;club-name&gt;'));assert.ok(html.includes('любой участник'));
});

test('an effective charter does not look like it expired at the earlier voting deadline',()=>{
 const active=render([{...row,phase:'effective',floor:'members'}]);
 assert.ok(active.includes('Действует с 2019-04-02 09:15'));
 assert.ok(active.includes('Голосование завершилось 2019-04-01 09:15'));
 assert.doesNotMatch(active,/Вступило в силу · до/);
 const voting=render([{...row,phase:'voting'}]);
 assert.ok(voting.includes('Голосование до 2019-04-01 09:15'));
 assert.ok(voting.includes('Действует с 2019-03-03'));
});
