'use strict';
const fail=m=>{throw Error(m)}, requireThat=(v,m)=>v||fail(m);
function strictJSON(text){
 // Reject duplicate object names (including escaped equivalents), unsafe numbers and deep nesting.
 requireThat(text.length<=2097152,'size');let at=0;const ws=()=>{while(/[ \r\n\t]/.test(text[at]||'x'))at++};
 function str(){let j=at++;while(at<text.length){const c=text[at++];if(c==='"')return JSON.parse(text.slice(j,at));if(c==='\\')at++}fail('string')}
 function val(d){ws();requireThat(d<64,'depth');let c=text[at];
 if(c==='"')return str();
 if(c==='{'||c==='['){at++;const ob=c==='{',end=ob?'}':']',a=ob?Object.create(null):[];ws();if(text[at]===end){at++;return a}
 while(at<text.length){if(ob){ws();requireThat(text[at]==='"','object key');let k=str();requireThat(!Object.hasOwn(a,k),'duplicate key');ws();requireThat(text[at++]===':','colon');a[k]=val(d+1)}else a.push(val(d+1));ws();c=text[at++];if(c===end)return a;requireThat(c===',','separator')}fail('truncated')}
 const m=/^(true|false|null|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)/.exec(text.slice(at));requireThat(m,'value');at+=m[0].length;let v=JSON.parse(m[0]);if(typeof v==='number')requireThat(Number.isFinite(v)&&(!Number.isInteger(v)||Number.isSafeInteger(v)),'number');return v}
 const r=val(0);ws();requireThat(at===text.length,'trailing text');return r
}
function fits(s,v){
 if(s.anyOf)return s.anyOf.some(k=>fits(k,v));if(s.enum)return s.enum.includes(v);
 switch(s.type){
 case 'object':return !!v&&typeof v==='object'&&!Array.isArray(v)&&(s.required||[]).every(k=>Object.hasOwn(v,k))&&Object.keys(v).every(k=>Object.hasOwn(s.properties,k)&&fits(s.properties[k],v[k]));
 case 'array':return Array.isArray(v)&&v.length>=(s.minItems||0)&&v.length<=(s.maxItems??5000)&&v.every(x=>fits(s.items,x));
 case 'string':return typeof v==='string'&&Array.from(v).length>=(s.minLength||0)&&Array.from(v).length<=(s.maxLength??100000)&&(!s.pattern||new RegExp(s.pattern).test(v));
 case 'integer':return Number.isSafeInteger(v)&&v>=(s.minimum??-Infinity);
 case 'number':return Number.isFinite(v)&&v>=(s.minimum??-Infinity);
 case 'boolean':return typeof v==='boolean';case 'null':return v===null;default:return false}
}
const pk=r=>JSON.stringify([r.run_id,r.case_id,r.method_id,r.repeat]);
function unique(rows,key,label){let m=new Map;for(const row of rows){let k=key(row);requireThat(!m.has(k),'duplicate '+label);m.set(k,row)}return m}
function check(pkg,schemas,ids){
 requireThat(pkg&&Object.keys(pkg).sort().join(',')==='format,source_sha,tables'&&pkg.format==='aiworld/public-view/1'&&typeof pkg.source_sha==='string'&&/^[a-f0-9]{40}$/.test(pkg.source_sha),'format/revision');
 const t=pkg.tables;requireThat(t&&Object.keys(t).sort().join(',')==='attempts,coverage,plan,public,scores,worlds','tables');
 for(const k of Object.keys(t))requireThat(Array.isArray(t[k])&&t[k].length<=5000&&t[k].every(x=>fits(schemas[k],x)),'schema '+k);
 const pub=unique(t.public,r=>r.case_id,'case'),world=unique(t.worlds,r=>r.world_id,'world'),plan=unique(t.plan,pk,'slot'),scores=unique(t.scores,pk,'score'),idsA=unique(t.attempts,r=>r.attempt_id,'attempt'),main=unique(t.attempts.filter(x=>x.fallback_for===null),pk,'primary'),cover=unique(t.coverage,r=>r.check_id,'coverage'),extra=new Map;
 t.public.forEach(r=>requireThat(r.split==='dev','not open dev'));
 t.worlds.forEach(r=>requireThat(r.parent_id===null||world.has(r.parent_id)&&r.parent_id!==r.world_id,'unknown/self parent'));
 t.coverage.forEach(r=>requireThat(ids.has(r.check_id),'unknown atlas id'));
 const done=new Set;for(const w of world.keys()){let cur=w;const path=new Set;while(cur!==null&&!done.has(cur)){requireThat(!path.has(cur),'world cycle');path.add(cur);cur=world.get(cur).parent_id}for(const k of path)done.add(k)}
 requireThat(new Set(t.plan.map(x=>x.run_id)).size<=1,'mixed runs');
 for(const row of t.coverage)requireThat(row.state==='pass'?row.command&&row.evidence_ref:!Object.values(row).includes(null)||row.limitation,'coverage without evidence/limitation');
 t.plan.forEach(r=>requireThat(pub.has(r.case_id)&&world.has(r.world_id)&&pub.get(r.case_id).world_ref===r.world_id,'unlinked slot'));
 let sums=new Map;for(const a of t.attempts){let k=pk(a),p=plan.get(k);requireThat(p&&p.seed===a.seed,'unlinked attempt');if(a.fallback_for===null){requireThat(a.model_revision===p.revision&&a.actor===p.actor&&a.environment===p.environment&&a.adapter_sha256===p.adapter_sha256,'primary provenance')}else{requireThat(main.get(k)?.attempt_id===a.fallback_for,'wrong fallback');if(!extra.has(k))extra.set(k,[]);extra.get(k).push(a)}
 requireThat(a.status!=='ok'||(a.output&&a.raw_output!==null&&!a.output.abstain),'empty success');requireThat(a.status!=='abstained'||a.output?.abstain===true,'abstention');
 requireThat(a.event_refs.every(ref=>world.get(p.world_id).event_refs.includes(ref)),'event/world mismatch');
 if(['ok','abstained'].includes(a.status)){requireThat(typeof a.raw_output==='string','missing raw');const raw=strictJSON(a.raw_output);const canonical=v=>v===null||typeof v!=='object'?JSON.stringify(v):Array.isArray(v)?'['+v.map(canonical).join(',')+']':'{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+':'+canonical(v[k])).join(',')+'}';requireThat(canonical(raw)===canonical(a.output),'raw/accepted mismatch')}else requireThat(a.output===null,'failure with accepted output');
 const z=(sums.get(a.cost.currency)||0)+a.cost.minor;requireThat(Number.isSafeInteger(z),'cost overflow');sums.set(a.cost.currency,z)}
 for(const [k,s] of scores){let a=main.get(k);requireThat(a&&s.evidence_ref===a.attempt_id,'score not linked to original');requireThat(!s.pass||s.valid&&['ok','abstained'].includes(a.status),'false pass')}
 let missing=plan.size-main.size,errors=[...main.values()].filter(x=>!['ok','abstained'].includes(x.status)).length;
 return {pub,world,plan,scores,main,cover,extra,sums,missing,errors,planned:plan.size,originals:main.size,reserves:idsA.size-main.size,passes:[...scores.values()].filter(x=>x.pass).length,unscored:plan.size-scores.size}
}
if(typeof module!=='undefined')module.exports={strictJSON,fits,check,pk};
