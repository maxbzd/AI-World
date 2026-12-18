"""Freeze primary and secondary lab observations. Enrichment never rewrites an observed failed run."""
from pathlib import Path
import datetime,json,hashlib,sys
P=Path(__file__).parent
base='ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3'
d=lambda x:json.dumps(x,ensure_ascii=False,indent=2)+'\n'
def seal():
    items=[]
    for f in sorted(P.iterdir()):
        if f.name=='manifest.json' or not f.is_file():continue
        b=f.read_bytes();items.append(dict(path=f.name,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b)))
    inputs=[('baseline '+base,base),('211 schemas','213b0c311d43d9e4e118c4194d90b493cf4de68e'),('195 world isolation','067411e0072087d9456662ba3dcb443602671e4d'),('196 keyed money','eaa11d08dfc8d720d1219d7a4319d592c604e6a3'),('201 joint source patch','546fbfba2aa74ace4287e62b346befdcb820840a')]
    (P/'manifest.json').write_text(d(dict(schema_version='2.0.0',producer='AI World 225',created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),inputs=[dict(source=s,sha=h) for s,h in inputs],files=items,stage='open development',limits='zero payments, no external provider, participants or personal saves; 31 days per arm; one compile job',environment='desktop',command='python -B verify.py; see README for live replay and explicit failure control',scope='synthetic local Desktop and independent pinned module checks; not a human evaluation',blockers=['Windows, physical microphone, user participation and closed UX evaluation unavailable','Locale switching, machine population limit, full year, upgrade/recovery not demonstrated'])))
def emit(primary,secondary):
    x=json.loads((primary/'ux.json').read_text());z=json.loads((secondary/'ux.json').read_text())
    assert x['checks']['onboarding']['state']=='pass'
    x['supplementary_repeat']={'onboarding':z['checks']['onboarding'],'city':z['checks']['city'],'month_dossier':z['checks']['month_dossier'],'month_journals_equal':all(z['checks']['month_arms'][k]['journal_sha256']==x['checks']['month_arms'][k]['journal_sha256'] for k in ('treated','untreated'))}
    (P/'ux.json').write_text(d(x));(P/'captures.html').write_bytes((primary/'captures.html').read_bytes());(P/'chronicles.json').write_bytes((primary/'chronicles.json').read_bytes())
    data=json.loads((P/'chronicles.json').read_text())['weeks']
    out=['# Две истории одного месяца','Обезличенные карточки: только выполненные обычные действия из журнала. Число в скобках означает число записей, а не оценку. Ни награды, ни катастрофы не показываются. Не открывайте технические материалы во время оценки.','']
    for card,weeks in data.items():
        out += ['## Карточка '+card]+[f'- Неделя {i+1} (дни 29–31)' + ': ' + (', '.join(f'{a} ({n})' for a,n in week.items()) or 'в выбранной группе нет зафиксированных занятий') + '.' if i==4 else f'- Неделя {i+1}: '+(', '.join(f'{a} ({n})' for a,n in week.items()) or 'нет зафиксированных занятий')+'.' for i,week in enumerate(weeks)]+['']
    out+=['**Выбор:** за кем хочется продолжить наблюдать: A, B или ни за кем? Почему? Что запомнилось у каждого? Ответов в этой работе не собирали.']
    (P/'cards.md').write_text('\n'.join(out)+'\n')
    evidence={
    '26.1':('inconclusive','ux.json','Local ASR/proposal fixtures; real typed correction required and only selected saved fields compared.'),
    '26.2':('unrun','PROTOCOL.md','A typed name/goal was retained; changing profession and ensuing work decisions was not tested here.'),
    '26.3':('inconclusive','ux.json','Consent/audio plumbing, not noisy bilingual ASR. No physical microphone or recognition quality.'),
    '26.4':('fail','ux.json','Legacy unkeyed base doubles money. Different keyed client revisions reported separately; not a passed base test.'),
    '27.1':('unrun','PROTOCOL.md','Cancel before world start exercised, not canceling a resident decision under deadline.'),
    '27.2':('inconclusive','ux.json','31 days and correct dossier checked; no independently verified moving event or human reconstruction.'),
    '27.3':('blocked','cards.md','Two masked traces ready; people enrolled=0; no preference/winner or memory score.'),
    '27.4':('inconclusive','ux.json','Paired intervention branches differ; no participant attribution; effects not all causal consequences of payment.'),
    '28.1':('inconclusive','ux.json','Within 15 min by scripted route, not an unassisted first-time human. Browser failures retained.'),
    '28.2':('inconclusive','ux.json','390px, 20px root, keyboard focus, Escape and overflow checked; zoom reflow, all descendants and motor accessibility not certified.'),
    '28.3':('unrun','ux.json','Russian document; no matched global control. Speech-language choice is not app locale translation.'),
    '28.4':('blocked','ux.json','Local Linux offline About status only. Windows install/upgrade, OS network isolation and usability untested.'),
    '30.1':('inconclusive','fixes.json','Exact client modules drop A→B→A delayed results; synthetic HTTP versus actual distinct copies; no full browser publication-race matrix.'),
    '30.2':('inconclusive','ux.json','Independent SQLite copies unchanged; no interrupted upgrade, old-version migration or update apply.'),
    '30.3':('unrun','PROTOCOL.md','No full scaling series, p95, memory cap or demographic-dropout measurements.'),
    '30.4':('unrun','PROTOCOL.md','31-day mock arms are not a one-year repeat or model outage benchmark.')}
    lines=[]
    for k,(state,ref,lim) in evidence.items():
        lines.append(json.dumps(dict(check_id=k,scope='AI World atlas '+k+'; see PROTOCOL.md',build_sha=base,state=state,command='python -B verify.py; follow PROTOCOL.md row '+k,evidence_ref=ref,owner='225',limitation=lim),ensure_ascii=False))
    (P/'coverage.jsonl').write_text('\n'.join(lines)+'\n')
if __name__=='__main__':
    if len(sys.argv)==3:emit(Path(sys.argv[1]),Path(sys.argv[2]))
    seal()
