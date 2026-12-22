'use strict';
const form=document.querySelector('#form'), fields=form.elements, out=document.querySelector('#out'), apply=document.querySelector('#apply'), next=document.querySelector('#next');
const id=new URLSearchParams(location.search).get('id');
let version=0, current=null, child=null, busy=false;
function rule(){const values=new FormData(form); return {service:values.get('service'),open:values.get('open')==='true',city:values.get('city')||null,days:Number(values.get('days')),fee_minor:Number(values.get('fee_minor')),ads:values.get('ads')==='true',retention_days:Number(values.get('retention_days')),recommendation_pct:Number(values.get('recommendation_pct'))};}
async function post(endpoint,payload){const r=await fetch('/app/api/worlds/'+encodeURIComponent(id)+'/'+endpoint,{method:'POST',headers:{'Content-Type':'application/json','X-AIWorld':'1'},body:JSON.stringify(payload)});if(!r.ok){const msg=await r.json().catch(()=>({}));throw Error(msg.error||'Не удалось прочитать мир.');}return r.json();}
function invalidate(){++version; current=null; apply.disabled=true;out.textContent='Настройки изменены. Запросите предпросмотр.';}
form.addEventListener('input',invalidate);
async function preview(initial){const v=++version;current=null;apply.disabled=true;out.textContent='Читаю журнал исходного мира…';
try {if(!id)throw Error('Сначала выберите исходный мир.');const p=await post('digital-fork',{rule:rule()});if(v!==version)return;
if(initial){for(const city of p.cities)fields.city.add(new Option(city,city));out.textContent='Выберите правила. Ни один мир ещё не изменён.';return;}
current=p;apply.disabled=false;out.textContent='Предпросмотр: '+(p.rule.city||'все города')+' · '+p.affected+' из '+p.residents+' жителей.\nС '+p.minute+' до '+p.end+' игровой минуты (конец не включён). Ревизия: '+p.revision+'. Источник не изменится.';
}catch(e){if(v===version)out.textContent=e.message;}}
form.onsubmit=e=>{e.preventDefault();if(!busy)preview(false);};apply.onclick=async()=>{if(!current||busy)return;const p=current;busy=true;form.querySelector('fieldset').disabled=true;form.querySelector('#preview').disabled=apply.disabled=true;out.textContent='Сохраняю отдельную развилку…';
try{const result=await post('digital-fork',{rule:p.rule,expected:p.token});child=result.id;form.hidden=true;next.hidden=false;out.textContent='Развилка готова. Играть можно в любой из двух миров.';document.querySelector('#play').focus();}
catch(e){invalidate();out.textContent=e.message+' Запросите новый предпросмотр.';}
finally{busy=false;form.querySelector('fieldset').disabled=false;form.querySelector('#preview').disabled=false;}};
async function launch(target){try {const r=await fetch('/app/api/worlds/'+encodeURIComponent(target)+'/open',{method:'POST',headers:{'X-AIWorld':'1','Content-Type':'application/json'},body:'{}'});if(!r.ok)throw Error('Не удалось открыть мир. Вернитесь в «Мои миры».');location.assign('/');}catch(e){out.textContent=e.message;}}
document.querySelector('#play').onclick=()=>launch(child);document.querySelector('#back').onclick=()=>launch(id);preview(true);
