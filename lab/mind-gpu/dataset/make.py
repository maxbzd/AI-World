#!/usr/bin/env python3
"""Build an offline bilingual SFT packet. Only stories.tsv and rules.py are source data."""
import argparse, collections, gzip, hashlib, itertools, json, os, shutil, tempfile
from pathlib import Path
from rules import *
HERE=Path(__file__).resolve().parent
SCHEMA="gpu-resident-sft/v1"
def dump(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def sha(data):return hashlib.sha256(data).hexdigest()
def stories():
    out={}
    for line in ((HERE/'stories.tsv').read_text()+(HERE/'more.tsv').read_text()).splitlines():
        if not line or line.startswith('#'):continue
        m,s,*values=line.split('|')
        assert m in TRAIN+VALIDATION and s not in out and len(values)==10
        out[s]=(m,list(zip(values[::2],values[1::2])))
    return out
def state_key(s,state):return s+'-'+''.join(map(str,state))
def funding(cap,funds,li):
    reserved=30
    if li==0:return f'До следующего обязательства есть {cap} мин. В кошельке {funds+reserved} грн, из них {reserved} грн отложены на жильё и недоступны.'
    return f'До наступного зобов’язання є {cap} хв. У гаманці {funds+reserved} грн, із них {reserved} грн відкладено на житло й вони недоступні.'
def build(s,story,state,li):
    m,phrases=story
    st,p,ti,fu,pr=state
    pos=(sum(s.encode())+p+st)%3
    cap,funds=TIMES[ti],FUNDS[fu]
    quotes=PROFILES[p]
    setup,goal,*actions=[v[li] for v in phrases]
    # Active shifts state their next commitment explicitly.
    pref=PREF[pr][li].format(actions[pos])
    pref=pref.replace('Я изменил решение: раньше выбирал самый быстрый путь, а теперь хочу именно','Планы изменились: раньше хотелось выбрать самый быстрый путь, а теперь хочется именно').replace('Я змінив рішення: раніше вибирав найшвидший шлях, а тепер хочу саме','Плани змінилися: раніше хотілося обрати найшвидший шлях, а тепер хочеться саме')
    factor=FACT[m][st][li]
    u=('мин','хв')[li]
    order=sorted(range(3),key=lambda i:sha((state_key(s,state)+str(i)).encode()))
    opts=[f'«{actions[i]}» ({quotes[i][0]} {u}, {quotes[i][1]} грн).'+((' '+factor) if i==0 else '') for i in order]
    detail=('Цены и длительность указаны для всего способа, кроме отдельно оговорённых условий.','Ціни й тривалість вказано за весь спосіб, крім окремо зазначених умов.')[li]
    if m=='ledger' and st!=0:detail+=(' Пока не ясен результат заказа, ничего взамен не покупать.',' Поки результат замовлення не з’ясовано, нічого натомість не купувати.')[li]
    obs=' '.join([setup,goal,funding(cap,funds,li),detail,*opts,pref])
    outcome,selected,q=choices(m,st,p,cap,funds,pr,pos)
    if outcome=='receipt':
        first=('Посмотреть срок по уже полученной квитанции; новый заказ не оформлять.','Переглянути строк за вже отриманою квитанцією; нового замовлення не оформлювати.')[li]
        why=factor
    elif outcome=='verify':
        first=CHECK[m][li]
        if m=='ledger' and st==2:
            first=('Узнать в журнале или у исполнителя, зарегистрирован ли заказ; не отправлять его повторно.','З’ясувати в журналі чи у виконавця, чи зареєстровано замовлення; не надсилати його повторно.')[li]
        if m=='ledger':
            why=factor+(' Новый заказ до выяснения статуса может оказаться повторным.',' Нове замовлення до з’ясування статусу може виявитися повторним.')[li]
        else:
            why=factor+(' Уточнение может изменить выбор лучшего способа или набор приемлемых вариантов; оно не означает, что остальные способы недоступны.',' Уточнення може вплинути на вибір найкращого способу або набір прийнятних варіантів; це не означає, що решта способів недоступні.')[li]
    elif outcome=='defer':
        first=('Отложить выбор до появления подходящего окна или средств.','Відкласти вибір до появи відповідного часу або коштів.')[li]
        why=(f'Сегодня свободно {cap} мин и {funds} грн. Ни один подтверждённый способ не укладывается в оба лимита.',f'Сьогодні вільно {cap} хв і {funds} грн. Жоден підтверджений спосіб не вкладається в обидва ліміти.')[li]
    elif outcome=='alternatives':
        joined='; '.join(f'«{actions[i]}»' for i in selected)
        first=('Оставить на выбор: ','Залишити на вибір: ')[li]+joined+'.'
        why=('Оба ресурса важны; среди допустимых способов нет такого, который не уступает всем остальным и по цене, и по времени.','Обидва ресурси важливі; серед допустимих способів немає такого, що не поступається всім іншим і за ціною, і за часом.')[li]
    else:
        i=selected[0];first=actions[i]+'.'
        if i==0 and m=='shift' and st>=2:
            detailcost=(f'{quotes[0][0]}–{quotes[0][0]+20} {u}',)[0]
        elif i==0 and m=='progress' and st>=2:detailcost=f'{quotes[0][0]-10}–{quotes[0][0]} {u}'
        else:detailcost=f'{q[0]} {u}'
        why=(f'Этот способ вписывается в мой лимит ({detailcost}, {q[1]} грн)',f'Цей спосіб вкладається в мій ліміт ({detailcost}, {q[1]} грн)')[li]
        if i==0 and m=='deposit' and st!=0:
            why+=(' даже при блокировке 25 грн',' навіть за блокування 25 грн')[li]
        why+=([(' и быстрее остальных доступных либо не медленнее при меньшей цене.',' і швидший за решту доступних або не повільніший за нижчої ціни.'),(' и дешевле остальных доступных либо не дороже при меньшей длительности.',' і дешевший за решту доступних або не дорожчий за меншої тривалості.'),(' и соответствует моему текущему выбору среди доступных способов.',' і відповідає моєму теперішньому вибору серед доступних способів.'),(' и среди доступных способов нет более выгодного компромисса.',' і серед доступних способів немає вигіднішого компромісу.')][pr][li])
        if pr==2 and i!=pos:
            why=(f'Предпочтительный способ «{actions[pos]}» недоступен на этих условиях. Из оставшихся выбираю по меньшей цене, затем по времени: {detailcost}, {q[1]} грн.',f'Бажаний спосіб «{actions[pos]}» недоступний за цих умов. З решти обираю за нижчою ціною, потім за часом: {detailcost}, {q[1]} грн.')[li]
            if i==0 and m=='deposit' and st!=0:
                why+=(' Доступных денег хватит и при блокировке 25 грн до завтра; это не расход.',' Доступних грошей вистачить і за блокування 25 грн до завтра; це не витрата.')[li]
    k=state_key(s,state);split='train' if m in TRAIN else 'validation'
    row=dict(schema_version=SCHEMA,case_id=k+'-'+LANGS[li],family_id=s,scene_or_world_id='neighborhood-'+s,split=split,language=LANGS[li],observation=obs,target=dict(intent=goal,first_step=first,rationale=why,abstain=outcome=='defer'),provenance=dict(source_id='studio-'+s,causal_template=m,translation_group=k,kind='authored_synthetic'))
    return row,outcome,selected
def states(s,m):
    seen=set()
    for st,p,ti,fu,pr in itertools.product(range(4),range(len(PROFILES)),range(len(TIMES)),range(len(FUNDS)),range(4)):
        cap,funds=TIMES[ti],FUNDS[fu]
        q=PROFILES[p]
        # Collapse price/time changes that do not change even one per-route affordability or timing condition.
        def signature(added_t,added_c):
            return tuple((t+(added_t if i==0 else 0)<=cap,c+(added_c if i==0 else 0)<=funds) for i,(t,c) in enumerate(q))
        key=(st,p,pr,signature(0,0),signature(20 if m=='shift' and st else (-10 if m=='progress' and st else 0),25 if m=='deposit' and st else 0))
        # Ambiguous ledger status forbids placing a substitute order regardless of price or preference.
        if m=='ledger' and st: key=(st,)
        r=choices(m,st,p,cap,funds,pr,(sum(s.encode())+p+st)%3)
        # When nothing fits, changing the resident's priorities cannot change their decision.
        if r[0]=='defer':key=(st,p,'defer',key[-2:] if len(key)>1 else ())
        if key not in seen:
            seen.add(key);yield (st,p,ti,fu,pr)
def build_packet(out):
    out.mkdir(parents=True,exist_ok=True); (out/'packet').mkdir(exist_ok=True)
    if list((out/'packet').glob('*.gz')):raise ValueError('use an empty output directory')
    manifest={'schema_version':SCHEMA,'files':{},'members':{},'train_is_open':True,'validation_is_open':True,'closed_test_included':False,'source_sha256':{n:sha((HERE/n).read_bytes()) for n in ('stories.tsv','more.tsv','rules.py','make.py')}}
    counts={}
    for split,mechanisms in [('train',TRAIN),('validation',VALIDATION)]:
        total=hashlib.sha256();n=0
        for s,story in sorted(stories().items()):
            m,_=story
            if m not in mechanisms:continue
            f=out/'packet'/f'{s}.jsonl.gz'; cnt=collections.Counter();nc=0
            with f.open('wb') as raw,gzip.GzipFile(fileobj=raw,filename='',mtime=0,mode='wb',compresslevel=6) as z:
                for state in states(s,m):
                    for lang in (0,1):
                        row,res,_=build(s,story,state,lang)
                        b=(dump(row)+'\n').encode();z.write(b);total.update(b);n+=1;nc+=1
                        if lang==0:cnt[res]+=1
            manifest['members'][f.name]={'sha256':sha(f.read_bytes()),'rows':nc,'split':split}
            counts[s]={'split':split,'mechanism':m,'language_neutral_states':nc//2,'outcomes':dict(cnt)}
        manifest['files'][split+'.jsonl']={'sha256':total.hexdigest(),'rows':n}
    manifest['families']=counts
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
def export(packet,out):
    man=json.loads((packet/'manifest.json').read_text())
    out.mkdir(parents=True,exist_ok=True)
    if any((out/n).exists() for n in ['train.jsonl','validation.jsonl','manifest.json']):raise ValueError('refusing to overwrite')
    # Check both outputs in a temporary directory before making any available to the learner.
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp)
        for name,want in sorted(man['files'].items()):
            if name not in ('train.jsonl','validation.jsonl'):raise ValueError('unexpected split')
            h=hashlib.sha256();count=0
            with (tmp/name).open('wb') as dest:
                for member,d in sorted(man['members'].items()):
                    if member not in {s+'.jsonl.gz' for s in stories()} or d['split'] not in ('train','validation'):raise ValueError('unknown member')
                    if d['split']!=name.split('.')[0]:continue
                    path=packet/'packet'/member
                    if sha(path.read_bytes())!=d['sha256']:raise ValueError('member digest mismatch')
                    with gzip.open(path,'rb') as stream:
                        for line in stream:dest.write(line);h.update(line);count+=1
            if h.hexdigest()!=want['sha256'] or count!=want['rows']:raise ValueError('split integrity failure')
        if set(man['files'])!={'train.jsonl','validation.jsonl'}:raise ValueError('missing split')
        shutil.copyfile(packet/'manifest.json',tmp/'manifest.json')
        for name in ('train.jsonl','validation.jsonl','manifest.json'):os.replace(tmp/name,out/name)
if __name__=='__main__':
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='cmd',required=True)
    sub.add_parser('build').add_argument('out',type=Path)
    x=sub.add_parser('export');x.add_argument('out',type=Path);x.add_argument('--packet',type=Path,default=HERE)
    a=parser.parse_args()
    if a.cmd=='build':build_packet(a.out)
    else:export(a.packet,a.out)

