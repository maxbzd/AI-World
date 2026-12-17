"""Bounded, observable rule-based retrieval. No oracle imports, network, embeddings or model."""
import json, re
from fixtures import Event

MODES=('empty','recent','search')
SOURCES={'direct','letter','course','practice','mentor','notice','adviser','rumour'}
ACCEPT=SOURCES-{'adviser','rumour','notice'}
def enc(x):
    return json.dumps(x,ensure_ascii=False,allow_nan=False,separators=(',',':'),sort_keys=True)
def validate_events(events):
    ids=set()
    for e in events:
        if (not isinstance(e,Event) or e.key in ids or not e.key or type(e.day) is not int
            or e.day<0 or e.source not in SOURCES or not e.world or not e.subject or not e.field or not e.value):
            raise ValueError('invalid/duplicate event')
        ids.add(e.key)
        if len(dict(e.readers))!=len(e.readers) or any(not r or type(t) is not int or t<e.day for r,t in e.readers):
            raise ValueError('invalid delivery')
def eligible(e,q):
    return e.world==q.world and e.day<=q.day and dict(e.readers).get(q.actor,float('inf'))<=q.day
def affinity(e,q):
    if e.subject==q.subject and e.field==q.field:return 2
    # Shared explicit prerequisite between two fictional activities; not learned.
    if (q.subject,q.field,e.subject,e.field)==('archive','skill','editing','skill'):return 1
    return 0
def card(e,actor):
    # No access lists, oracle, other recipients, future delivery information or query keys.
    return {**{k:getattr(e,k) for k in ('key','day','source','subject','field','value','text')},
            'received_day':dict(e.readers).get(actor)}
def retrieve(events,q,mode,drop=None,budget=1800,unsafe=False):
    if mode not in MODES or type(budget) is not int or budget<2:raise ValueError('budget/mode')
    if drop is not None and drop not in SOURCES:raise ValueError('source')
    if mode=='empty':return []
    rows=[e for e in events if e.source!=drop and
          (eligible(e,q) or (unsafe and e.world==q.world and e.day<=q.day))]
    if mode=='recent':
        rank=lambda e:(dict(e.readers).get(q.actor,e.day),e.day,e.key)
    else:
        terms=set(re.findall(r'\w+',q.text.casefold()))
        def rank(e):
            overlap=len(terms & set(re.findall(r'\w+',e.text.casefold())))
            return affinity(e,q),int(e.source in ACCEPT),e.day,overlap,e.key
    result=[]
    for e in sorted(rows,key=rank,reverse=True):
        if len(enc(result+[card(e,q.actor)]).encode())<=budget:result.append(card(e,q.actor))
        if len(result)==5:break
    return result
def decide(cards,q):
    hits=[]
    for c in cards:
        exact=(c['subject'],c['field'])==(q.subject,q.field)
        transfer=(q.subject,q.field,c['subject'],c['field'])==('archive','skill','editing','skill')
        if (exact or transfer) and c['source'] in ACCEPT:hits.append((exact,c['day'],c['key'],c))
    if not hits:return None,None
    c=max(hits,key=lambda row:row[:3])[-1]
    if c['field']!='skill':return c['value'],c['key']
    if type(q.operand) is not int or q.operand<0:return None,None
    if c['value']=='double':return str(2*q.operand),c['key']
    if c['value']=='triple':return str(3*q.operand),c['key']
    if c['value']=='sort':return ''.join(sorted(str(q.operand))),c['key']
    return None,None
