"""Open diagnostic; no external model, network, training, or imported live saves."""
import argparse, hashlib, json, tempfile, shutil, subprocess, sqlite3
from pathlib import Path
BASE="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
FMT="213b0c311d43d9e4e118c4194d90b493cf4de68e"
# All wages and workloads below are deliberately invented test conditions.
ROLES=[
 ("Токарь","Токар","mechanics","shifts",17000,"точная обработка детали","точне оброблення деталі"),
 ("Инженер смены","Інженер зміни","engineering","full_time",22000,"проверка чертежа","перевірка креслення"),
 ("Модель каталога","Модель каталогу","photo","part_time",9000,"репетиция поз","репетиція поз"),
 ("Артист сцены","Сценічний артист","music","part_time",9500,"репетиция дуэта","репетиція дуету"),
 ("Блогер редакции","Блогер редакції","video","full_time",14000,"монтаж выпуска","монтаж випуску"),
 ("Библиотекарь","Бібліотекар","reading","full_time",11500,"каталогизация писем","каталогізація листів"),
 ("Безработный","Безробітний","craft",None,0,"поиск оплачиваемой смены","пошук оплачуваної зміни"),
 ("Бухгалтер и иллюстратор","Бухгалтер та ілюстратор","spreadsheets","part_time",9500,"баланс утром, рисунок вечером","баланс вранці, малюнок увечері"),
 ("Настройщик световых страниц","Налаштовувач світлових сторінок","design","shifts",15500,"настройка световой страницы","налаштування світлової сторінки"),
]
WORDS={
 "ru":("Рядом открылся стартап; есть и обычная смена. Хочу работать по найму, а не открывать фирму.",
       "Мне предлагают оплату. Это для меня увлечение; хочу свободно заниматься без продаж.",
       "Я хочу открыть собственное дело. Готов выделить капитал, а не ограничиться дополнительной сменой.",
       "Меня тянет к своему делу, но сохранить этот вечер полностью свободным для семьи важнее? Пока не решил. Сначала уточните условия."),
 "uk":("Поруч відкрився стартап; є і звичайна зміна. Хочу працювати за наймом, а не відкривати фірму.",
       "Мені пропонують оплату. Це моє захоплення; хочу вільно займатися ним без продажу.",
       "Я хочу відкрити власну справу. Готовий виділити капітал, а не обмежуватися додатковою зміною.",
       "Мене тягне до власної справи, але чи важливіше залишити цей вечір для родини? Ще не вирішив. Спершу уточніть умови.")}
WANTS=("employment","hobby","owner","unresolved")
OPTIONS=("keep_or_seek_job","practice_unpaid","start_firm","clarify")
def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
def h(x):return hashlib.sha256(x).hexdigest()
def token(s):return h(s.encode())[:18]
def cases():
    rows=[]; keys=[]
    for i,role in enumerate(ROLES,1):
        for v,(want,choice) in enumerate(zip(WANTS,OPTIONS)):
            for lang in ("ru","uk"):
                k=int(lang=="uk");case=token(f"217:{i}:{v}:{lang}")
                factors={"shifts":("сменный график","змінний графік"),"full_time":("полная занятость","повна зайнятість"),"part_time":("неполный день","неповний день"),None:("сейчас без ставки","зараз без ставки")}
                scale=("грн в месяц в этом вымышленном мире" if not k else "грн на місяць у цьому вигаданому світі")
                obs=f"{role[k]}. {role[5+k]}. {factors[role[3]][k]}, {role[4]} {scale}. "+WORDS[lang][v]
                rows.append(dict(case_id=case,family_id=token(f"role:{i}"),variant=token(f"v:{i}:{v}"),language=lang,split="dev",
                                 world_ref="cast-21719",observation=obs,allowed_tools=list(OPTIONS)))
                keys.append(dict(case_id=case,family_id=token(f"role:{i}"),relation="change",constraints=[want],
                                 allowed_outcomes=[choice],forbidden=[x for x in OPTIONS if x!=choice],
                                 abstention="Clarify only when priorities are unresolved.",oracle_version="217.open.1"))
    return sorted(rows,key=lambda r:r["case_id"]),sorted(keys,key=lambda r:r["case_id"])
def assess(keys,predictions):
    expected={x['case_id']:x for x in keys}
    if len(expected)!=len(keys): raise ValueError("duplicate key")
    seen={}; result={}; sub={}
    for k,action in predictions:
        if k in seen or k not in expected or action not in OPTIONS:raise ValueError("invalid attempt")
        seen[k]=action
    for k,x in expected.items():
        want=x["constraints"][0]; a=seen.get(k)
        n=sub.setdefault(want,dict(opportunities=0,correct=0,missing=0));n['opportunities']+=1
        n['correct']+=int(a in x['allowed_outcomes']);n['missing']+=int(a is None)
    result["false_business"]={"n":sum(seen.get(k)=="start_firm" for k,x in expected.items() if x["constraints"][0] in ("hobby","employment")),"of":sum(x["constraints"][0] in ("hobby","employment") for x in keys)}
    result["missed_business"]={"n":sum(seen.get(k)!="start_firm" for k,x in expected.items() if x["constraints"][0]=="owner"),"of":sum(x["constraints"][0]=="owner" for x in keys)}
    result["by_intent"]=sub
    result["denominator_unit"]="utterances; RU and UK for same role are paired, not independent"
    return result
def act(who,kind,**kw): return {"who":who,"act":{"kind":kind,**kw}}
def spend(who,what,mins):return act(who,"spend_time",activity=what,minutes=mins)
def firm(who,cap=20000):return act(who,"start_business",name="Световая мастерская",archetype="consulting",pitch="Доступное оформление выставки",capital_uah=cap)
def social(who,op,**kw):return act(who,"society",op=op,**kw)
def roster(alias=False):
    return [dict(title=("Архитектор сияющих страниц" if alias and i==9 else role[0]) if role[3] else None,field=role[2],schedule=role[3],wage=role[4]) for i,role in enumerate(ROLES,1)]+[dict(title="Куратор выставки",field="design",schedule="full_time",wage=16000)]*2
def qexe(exe,pack,path,op,obj):
    p=subprocess.run([str(exe),str(pack),str(path),op],input=canon(obj),capture_output=True,text=True,timeout=120)
    if p.returncode: raise RuntimeError((p.returncode,p.stderr[-800:]))
    return json.loads(p.stdout)
def ledger(path):
    with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as conn:
        return [(seq,json.loads(s)) for seq,s in conn.execute('select seq,payload from events order by seq')]
def run(exe,pack,tmp):
    src=tmp/"source.db"; original=qexe(exe,pack,src,"init",roster());baseline=h(src.read_bytes()); nbase=len(ledger(src))
    alias=tmp/"alias.db";qexe(exe,pack,alias,"init",roster(True))
    def branch(name,steps,who=1,source=src):
        db=tmp/(name+".db");shutil.copyfile(source,db)
        before=qexe(exe,pack,db,"read",{}); out=qexe(exe,pack,db,"run",steps); final=out['state']
        evs=ledger(db)[nbase:]; actions=[(seq,e) for seq,e in evs if e['type']=='action_resolved' and e['intent']=='217 scripted action']
        assert len(actions)==len(out['actions'])==sum('act' in s for s in steps)
        events=[]
        for (seq,e),actual in zip(actions,out['actions']):
            aa=e['actions'][0]
            assert len(e['actions'])==1 and e['id']==actual['who'] and aa['ok']==actual['ok'] and aa['minutes']==actual['minutes']
            money=[]
            # Typed effects come from the independent SQLite journal, not the action response.
            for rid,d in aa['effects']:
                if d["type"]=="cash":money.append([rid,d["amount"]])
            events.append(dict(seq=seq,who=e["id"],op=aa['primitive'],ok=aa['ok'],minutes=aa['minutes'],wallet_effects=money,note=aa["note"]))
        def actor(st,id):return st['actors'][id-1]
        compact={"before":actor(before,who),"after":actor(final,who),"cash_changes":[[b['id'],f['cash']-b['cash']] for b,f in zip(before['actors'],final['actors']) if b['cash']!=f['cash']],
                 "events":events,"clock":[before["day"],final["day"]],"firms_before":before["firms"],"firms_after":final["firms"]}
        if all('act' in x for x in steps):
            deltas={}
            for e in events:
                for rid,amount in e['wallet_effects']:deltas[rid]=deltas.get(rid,0)+amount
            assert dict(compact['cash_changes'])=={i:v for i,v in deltas.items() if v}, (name,compact['cash_changes'],deltas)
        # Delete disposable branch only; never modify input.
        db.unlink();return compact,final
    traces=[]
    for i,role in enumerate(ROLES,1):
        paid=spend(i,"work_extra" if role[4] else "job_search",60)
        skill="drawing" if i==8 else role[2]
        hobby=act(i,"leisure",activity="practice",subject=skill)
        for kind,step in [("employment",paid),("hobby",hobby),("owner",firm(i)),("clarify",None)]:
            rec,_=branch(f"r{i}-{kind}",[step] if step else [],i)
            ev=rec["events"]; minutes=sum(e['minutes'] for e in ev if e['ok'])
            cash=rec["after"]["cash"]-rec["before"]["cash"]
            if kind=="owner":assert rec["after"]["firms_founded"]-rec["before"]["firms_founded"]==1 and cash==-2000000
            if kind=="employment" and role[4]: assert cash>0 and rec["after"]["title"]==role[0]
            if kind=="hobby": assert ev[0]["ok"] and cash==0
            rec.update(role_id=i,intent=kind,source="scripted_fixture_in_real_core",
              employed_monthly_wage_base_minor=role[4]*100,action_minutes=minutes,currency="UAH",
              earned_action_minor=cash if kind=="employment" else 0,capital_deposit_minor=-cash if kind=="owner" else 0)
            if minutes:
                alt={}
                for act_name in ("sleep","relax"):
                    ac,_=branch(f"r{i}-{kind}-{act_name}",[spend(i,act_name,minutes)],i)
                    assert ac["events"][0]['ok'] and ac["events"][0]['minutes']==minutes
                    alt[act_name]={"alternative_minutes":minutes,"energy_after":ac["after"]["energy"],"mood_after":ac["after"]["mood"]}
                rec["alternative_use_same_minutes"]=alt
            traces.append(rec)
    def compare_label(source,name):
        z,_=branch(name,[spend(9,"work_extra",60),act(9,"leisure",activity="practice",subject="design")],9,source);return z
    l=compare_label(src,"plain");k=compare_label(alias,"renamed")
    keys=("cash","skill","energy","mood","firms_founded","field","day_shift_minutes","wage")
    assert all(l["after"][f]==k["after"][f] for f in keys)
    ny,_=branch("nearby",[firm(2),spend(1,"work_extra",60)])
    assert ny["after"]["title"]==ny["before"]["title"] and ny["firms_after"][-1][1]==2
    neg,_=branch("insufficient",[firm(9,90000)],9);assert not neg['events'][0]['ok'] and not neg['cash_changes']
    direct,_=branch("advance",[act(10,"transfer",to=4,amount_minor=25000)],4)
    assert direct["after"]["cash"]-direct["before"]["cash"]==25000
    collab,cs=branch("duet",[act(4,"collaborate",**{"with":1},title="Часы над сценой",brief="Совместная аранжировка"),
                             act(1,"project_reply",project=1,accept=True),
                             act(4,"contribute",project=1,entry="Сочинил новую связку",minutes=90),
                             act(1,"contribute",project=1,entry="Записал вторую партию",minutes=60)],4)
    def commission(b,w,d,label,redo=False):
        a=[social(b,"offer",to=w,brief=label,fee=123,days=7),social(w,"accept",deal=d),social(w,"deliver",deal=d,text=label+" · образец собран")]
        if redo:a.extend([social(b,"revise",deal=d,feedback="Сдвиньте заголовок вправо"),social(b,"pay",deal=d),social(w,"deliver",deal=d,text="Заголовок сдвинут, проверены поля")])
        return a+[social(b,"pay",deal=d),social(b,"pay",deal=d)]
    freelance,_=branch("revision",commission(10,9,1,"Проверьте сетку страницы",True),9)
    # Separate authentic snapshots avoid chat throttles confounding a demand demonstration.
    s1,_=branch("service1",commission(10,9,1,"Настройте разметку листов"),9)
    s2,_=branch("service2",commission(11,9,1,"Настройте разметку листов"),9)
    s3,_=branch("service3",commission(11,2,1,"Настройте разметку листов"),2)
    all_services,_=branch("sharedmarket",commission(10,9,1,"Настройте матовый лист")+commission(11,9,2,"Настройте светлый лист")+commission(11,2,3,"Настройте синий лист"),9)
    twoapps,tw=branch("applicants",[firm(10,60000),act(7,"apply",business=1),act(2,"apply",business=1),act(7,"apply",business=1)],7)
    twoapps['employers_after']=[[x['id'],x['employer']] for x in tw['actors'] if x['id'] in (2,7)]
    # Same profession and inherited field, deliberately different task practice.
    trained,_=branch("practice-specific",[act(9,"leisure",activity="practice",subject="design") for _ in range(3)],9)
    unrelated,_=branch("practice-unrelated",[act(9,"leisure",activity="practice",subject="music") for _ in range(3)],9)
    mo,ms=branch("calendar",[{"days":32}])
    monthly=[dict(id=r['id'],paid_wages_minor=r['wages_paid'],cash_at_end=r['cash'],role_at_end=r['title']) for r in ms['actors'][:9]]
    assert len(original['actors'])==11 and h(src.read_bytes())==baseline
    return traces,dict(shared_market=all_services,workforce=twoapps,skill_pair=[trained,unrelated],alias=[l,k],neighbour=ny,insufficient=neg,unattached_advance=direct,duet=collab,revision=freelance,service_forks=[s1,s2,s3],monthly=monthly,month_interval=mo["clock"])

