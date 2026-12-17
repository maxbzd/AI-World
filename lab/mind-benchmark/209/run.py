"""Execute open loading smoke, no rating and no GPU or external jobs."""
import argparse, collections, importlib.util, json, sys, time
from pathlib import Path
from profiles import profiles, files, verify_dir, sha
from engine import Native, Session, visible, canonical, parse, public_text
from frozen_rule import propose
BASE='ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3'
OLD='522d9169de703aadf66ebd86b2e2e42409e6036b'
OLDHASH='e3f3c040e6b8bb5814e27ce4f31468af70fe4616a1681abbc329224cfb71bb81'
RULE=sha(Path(__file__).with_name('frozen_rule.py').read_bytes())
def legacy(path):
    if sha(path.read_bytes())!=OLDHASH:raise ValueError('legacy rule source changed')
    spec=importlib.util.spec_from_file_location('pack203',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m.rules
def cases():
    texts=[
    ('ru','Профессия: механик.\nМоя цель: укрепить навык.\nСвободно: 90 минут.\nСмена не началась.\nЕсть учебник.\nОбязательств пока нет.',['practice']),
    ('uk','Професія: пекар.\nМоя мета: поліпшити навичку.\nВільно: 15 хвилин.\nЗміна пізніше.\nМаю зошит.\nЗамовлення підтверджене.',['plan']),
    ('ru','Попросили помочь с костюмом. Сегодня мастерская закрыта.',['ask','wait']),
    ('uk','Музикантка не хоче запису репетиції. Приміщення вільне.',[]),
    ('ru','Хочу работать в библиотеке, а не открывать фирму.',['ask']),
    ('uk','До початку зміни сім хвилин, квитка ще немає.',['check']),
    ('ru','Первое сообщение о цене устарело. Обновления нет.',[]),
    ('uk','Я вже скасував зустріч. Друге повідомлення повторює перше.',['wait']),
    ('ru','На просьбу о снимке сосед явно ответил отказом.',[]),
    ('uk','Новий маршрут перекрито. Карта є, даних про тарифи немає.',['inspect']),
    ('ru','На крыше вечерний показ. Помочь можно только после смены.',['ask','plan']),
    ('uk','Обираю між книгою та гуртком. Моя робота мені подобається.',['plan','read'])]
    return [dict(case_id=f'open209-{i:02}',family_id=f'load-{i:02}',variant='open',language=l,world_ref='synthetic-open',split='dev',observation=o,allowed_tools=t) for i,(l,o,t) in enumerate(texts)]
def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
def jsonl(path,rows):path.write_text(''.join(canonical(x)+'\n' for x in rows))
def planned(ps,rows):
    specs=[(p['repo']+'@'+m,p['revision'],'real_model') for p in ps for m in ('free','structured')]+[('rules203',OLD,'rules'),('visible-rule209',RULE,'rules')]
    return [dict(run_id='open209-v1',case_id=r['case_id'],method_id=method,repeat=0,seed=209,world_id=r['world_ref'],budget_id='cpu-2048-96-60',revision=rev,actor=actor,adapter_sha256=None,environment='lab') for method,rev,actor in specs for r in rows]
def record(p,ms,status,raw=None,output=None):
    return dict(**{k:p[k] for k in ('run_id','case_id','method_id','repeat','seed','actor','adapter_sha256','environment')},attempt_id=p['case_id']+'-'+p['method_id'],model_revision=p['revision'],status=status,raw_output=raw,output=output,latency_ms=round(ms,6),fallback_for=None,event_refs=[],cost={'minor':0,'currency':'USD'})
def classified(tag,raw):
    if tag=='timeout':return 'timeout',None,None
    if tag in ('error','blocked'):return tag,None,None
    if tag=='invalid' or not raw or not raw.strip():return 'invalid',None,None
    try:s=public_text(raw)
    except ValueError:return 'invalid',None,None
    if len(s)>16384:return 'invalid',None,None
    if tag!='stopped':return 'invalid',s,None
    try:o=parse(s)
    except (TypeError,ValueError,RecursionError):return 'invalid',s,None
    return ('abstained' if o['abstain'] else 'ok'),s,o
def run(inputs,root,out,select=None):
    inputs,root,out=map(Path,(inputs,root,out));out.mkdir(parents=True,exist_ok=False)
    ps=profiles(inputs);rs=cases();orig=legacy(inputs/'p203.py');plan=planned(ps,rs)
    jsonl(out/'plan.jsonl',plan);jsonl(out/'public.jsonl',rs)
    attempts=[];traces=[];times=[];native={};sessions={}
    try:
        for p in ps:
            d=root/p['revision'];t=time.perf_counter()
            try:
                n=Native(p,root)
            except (OSError,ImportError,ValueError) as e:
                n=None;tokerr=type(e).__name__+': '+str(e).split(':')[0]
            info={'revision':p['revision'],'tokenizer_load_ms':round((time.perf_counter()-t)*1000,3) if n else None,'missing_weight_files':[f['path'] for f in files(p,True) if f['path'].endswith('.safetensors') and not (d/f['path']).is_file()],'model_load_ms':None,'first_generation_ms':None,'warm_generation_ms':[], 'live_submission':False}
            if not n:reason='tokenizer_unavailable: '+tokerr
            elif info['missing_weight_files']:reason='missing_weight_files'
            elif select!=p['revision']:reason='local_generation_not_selected'
            else:
                t=time.perf_counter()
                try:sessions[p['revision']]=Session(p,root);reason=None;info['model_load_ms']=(time.perf_counter()-t)*1000
                except (RuntimeError,OSError,ValueError) as e:reason='load_failed: '+str(e)
            info['preflight']=reason;times.append(info);native[p['repo']]=(n,reason,info)
        by={x['case_id']:x for x in rs}
        for q in plan:
            r=by[q['case_id']];t=time.perf_counter();key=q['method_id']
            if q['actor']=='rules':
                try:
                    o=orig(r['observation']) if key=='rules203' else propose(json.loads(visible(r)))
                    status,raw,o=classified('stopped',canonical(o))
                except (StopIteration,IndexError,TypeError,ValueError,KeyError):status,raw,o='error',None,None
            else:
                repo,mode=key.split('@');n,reason,info=native[repo];ids=None
                trace={'case_id':r['case_id'],'method_id':key,'input_sha256':sha(visible(r).encode())}
                try:
                    if n:
                        ids,meta=n.render(r,mode);trace.update(meta)
                except ValueError as e:reason='render_failed: '+str(e)
                trace['template_encode_ms']=round((time.perf_counter()-t)*1000,6) if ids else None
                trace['blocker']=reason;traces.append(trace)
                if reason:status,raw,o='blocked',None,None
                else:
                    start=time.perf_counter();tag,txt=sessions[q['revision']].generate(ids,60)
                    ms=(time.perf_counter()-start)*1000
                    if info['first_generation_ms'] is None:info['first_generation_ms']=ms
                    else:info['warm_generation_ms'].append(ms)
                    status,raw,o=classified(tag,txt)
            attempts.append(record(q,(time.perf_counter()-t)*1000,status,raw,o))
    finally:
        for s in sessions.values():s.close()
    jsonl(out/'attempts.jsonl',attempts);jsonl(out/'tokenization.jsonl',traces);dump(out/'runtime.json',times)
    counts={k:dict(collections.Counter(x['status'] for x in attempts if x['method_id']==k)) for k in sorted({x['method_id'] for x in attempts})}
    summary=dict(planned=len(plan),primary=len(attempts),status_by_method=counts,template_pass=sum('token_ids_sha256' in t for t in traces),real_model_completed=sum(x['actor']=='real_model' and x['status'] in ('ok','abstained') for x in attempts),closed_evaluation=False,external_cost=0,cloud_admission=False)
    dump(out/'summary.json',summary);return summary
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--inputs',required=True);ap.add_argument('--snapshots',required=True);ap.add_argument('--out',required=True);ap.add_argument('--local-verified-revision',help='A separately supplied local CPU checkpoint only, no downloads',choices=__import__('profiles').REVISIONS);a=ap.parse_args();print(canonical(run(a.inputs,a.snapshots,a.out,a.local_verified_revision)))
