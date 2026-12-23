"""Offline reader of the frozen readiness register. No service, account, or game DB access."""
import argparse, json, re, hashlib
from pathlib import Path
BASE='5f3e190d7498f94ad6a0635a7e2181822f46b224'
LEDGER='f630e3c86e95b976dfa5bd20855b176216b404b1'
ROOT='https://github.com/maxbzd/AI-World'
HERE=Path(__file__).resolve().parent
EXACT='Изолированно проверено'
def guard(x,why):
    if not x: raise ValueError(why)
def validate(doc):
    guard(doc['base']==BASE and doc['ledger']==LEDGER and doc['integrated'] is False,'wrong source or scope')
    rows=doc['rows']
    guard([r['id'] for r in rows]==list(range(92,192)),'incomplete, reordered, or duplicate numbers')
    for r in rows:
        n=r['id']
        guard(len(r['title'])>4 and all(isinstance(r[k],str) and r[k].strip() for k in ['status','checks','limits']),'missing scope or evidence')
        guard(re.fullmatch(r'(0[1-9]|1[0-2])/'+str(n)+r'\.md',r['spec']),'foreign specification')
        if r['pr'] is None:
            guard(n==191 and r['sha'] is None and r['head'] is None and r['status']!=EXACT,'missing evidence')
        else:
            guard(type(r['pr']) is int and r['pr']>0 and all(re.fullmatch('[a-f0-9]{40}',r[k]) for k in ['sha','head']),'invalid pin')
        guard(r['status']!=EXACT or r['checks']!='—','empty isolated evidence')
    guard(len(set(r['pr'] for r in rows))==len(rows),'duplicate PR')
    # A valid-looking SHA/status can still be from a different row. Detect accidental edits to this frozen snapshot.
    fingerprint=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    guard(fingerprint=='e712f8fdb9a95d5d1b5d0314a14d1ec4103d51ff91c671e14f0f7b1c424e8b19','snapshot drift: rebuild from the pinned ledger and independently check PR refs')
    return rows
def lines(doc):
    rows=validate(doc)
    yield '# Карта: 100 задач года'
    yield ''
    yield f'На [снимке журнала]({ROOT}/blob/{LEDGER}/docs/internet-2027/STATUS.md) проверены отдельно **{sum(r["status"]==EXACT for r in rows)}/100**. Это не сто установленных функций. Заголовок — **цель**, не обещание. Коммит измерений и более поздний HEAD PR не взаимозаменяемы. В общей игре ни одна из этих веток автоматически не включена.'
    for r in rows:
        n=r['id']
        if n==92 or rows[n-93]['spec'][:2]!=r['spec'][:2]:
            yield '';yield '## Месяц '+r['spec'][:2];yield ''
        yield f'**[№{n} · {r["title"]}]({ROOT}/blob/{BASE}/docs/internet-2027/{r["spec"]})** · {r["status"]}'
        if r['pr'] is not None:
            yield f'[Draft #{r["pr"]}]({ROOT}/pull/{r["pr"]}) · [коммит записи]({ROOT}/commit/{r["sha"]})'+(' · HEAD на дату сверки отличается; не переносить результат на него.' if r['sha']!=r['head'] else '.')
        yield 'Свидетельство из журнала: '+r['checks']+'. Ограничение: '+r['limits']+'.';yield ''
def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('query',nargs='?');a.add_argument('--map',action='store_true');a.add_argument('--verify',action='store_true')
    v=a.parse_args();doc=json.loads((HERE/'readiness.json').read_text());rows=validate(doc)
    if v.map:print('\n'.join(lines(doc)))
    elif v.verify:
        expected='\n'.join(lines(doc))+'\n'
        guard(expected==(HERE/'MAP.md').read_text(),'rendered map inconsistent');print('100 unique tasks; register renders exactly; annual candidate: not verified')
    elif v.query is not None:
        q=v.query.strip().casefold().removeprefix('№').strip()
        if not q:a.error('Введите номер или слово из карты.')
        # The guide calls the fictional communities «клубы»; their registered
        # title uses «скрытые сообщества». Keep the alias tied to that one task.
        aliases={'клуб':164,'клубы':164}
        selected=[r for r in rows if (r['id']==int(q) if q.isdecimal() else
                   r['id']==aliases[q] if q in aliases else q in r['title'].casefold())]
        if not selected:raise SystemExit('Нет такого задания; ничего не запускается.')
        for r in selected: print(f'№{r["id"]}: {r["title"]}\n{r["status"]}. {r["checks"]}\nОграничение: {r["limits"]}\n'+(f'{ROOT}/commit/{r["sha"]}' if r['sha'] else 'Проверенной версии нет.'))
    else:a.print_help()
if __name__=='__main__':main()
