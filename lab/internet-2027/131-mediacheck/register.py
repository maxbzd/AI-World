"""Independent #131 projections for controlled single-save acceptance scenarios.

Consumes the engine's SQLite journal READ ONLY. No neighboring checker is imported.
Unsupported/cancelled inputs do not silently count as successful media paths.
"""
from collections import Counter, defaultdict
from contextlib import closing
import json, sqlite3
from pathlib import Path

class Reject(ValueError): pass
def need(ok, why):
    if not ok: raise Reject(why)

def rows(db):
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)) as con:
        con.execute('pragma query_only=on'); con.execute('begin')
        need(con.execute('pragma quick_check').fetchall()==[('ok',)],'sqlite integrity')
        for seq,t,kind,subject,p in con.execute('select seq,t,kind,subject,payload from events order by seq'):
            yield seq,t,kind,subject,json.loads(p)

def shares(fee,cast):
    ids=[c['member'] for c in cast];bps=[c['bps'] for c in cast]
    need(type(fee) is int and fee>=0 and 2<=len(ids)<=5 and len(set(ids))==len(ids) and
         all(type(i) is int and i>0 for i in ids),'cast identities/fee')
    need(all(type(b) is int and 0<=b<=10000 and (not fee or b>0) for b in bps) and
         sum(bps)==(10000 if fee else 0),'declared coauthor shares')
    parts={i:divmod(fee*b,10000) for i,b in zip(ids,bps)}
    amounts={i:v[0] for i,v in parts.items()}
    for i in sorted(ids,key=lambda i:(-parts[i][1],i))[:fee-sum(amounts.values())]: amounts[i]+=1
    return amounts if fee else {}

def artists(events):
    deals={};signs=defaultdict(dict);takes={};released=set();cancelled=set();register=[];minutes=0;busy_until={}
    studios={};admitted={};grants={}
    for seq,t,q,actor,a,r in events:
        k=a['kind'];p=a.get('project');e=r['effect'];moves=e['transfers']
        need(r['seq']==seq and (not moves or k=='release'),'detached transfer')
        if k=='found':
            studios[seq]={'producer':actor,'members':{actor:seq},'invited':set()}
        elif k in ('invite','join','leave'):
            sid=a['studio'];need(sid in studios,'unknown studio');studio=studios[sid];members=studio['members'];invited=studio['invited']
            if k=='invite':
                i=a['member'];need(studio['producer']==actor and i not in members and i not in invited,'invalid invitation');invited.add(i)
            elif k=='join':
                need(actor in invited and actor not in members,'uninvited studio admission');invited.remove(actor);members[actor]=seq
            else:
                need(actor in members,'leave without admission');del members[actor]
                if actor==studio['producer']:studio['producer']=min(members,default=None);invited.clear()
        elif k=='plan':
            d=a['deal'];shares(d['fee_minor'],d['cast']);sid=d['studio'];studio=studios.get(sid)
            need(studio is not None and actor==studio['producer'] and all(c['member'] in studio['members'] for c in d['cast']),'cast not in studio')
            admitted[seq]={c['member']:studio['members'][c['member']] for c in d['cast']};deals[seq]=(actor,d)
        elif k in ('sign','record','release','cancel'):
            need(p in deals and p not in cancelled,'unknown/cancelled project')
            producer,d=deals[p];cast=d['cast'];credits={c['member'] for c in cast}
            active=studios[d['studio']]['members']
            if k=='cancel': cancelled.add(p)
            if k=='sign':
                need(actor in credits and actor not in signs[p],'invalid signing actor')
                need(active.get(actor)==admitted[p][actor] and type(a['after_exit']) is bool and t<=d['slot'] and p not in takes,'invalid signing grant')
                grants[p,actor]=a['after_exit']
                cc=next(c for c in cast if c['member']==actor)
                need(sorted(z['role'] for z in a['parts'])==sorted(cc['roles']),'signature roles')
                signs[p][actor]=seq
            if k=='record':
                need(set(signs[p])==credits and p not in takes and t==d['slot'] and actor==producer,'unsigned/invalid take')
                need(all(active.get(i)==admitted[p][i] for i in credits),'recording after changed admission')
                need(e['mix'] is not None and e['minutes_per_member']==45,'recording duration')
                need(all(busy_until.get(i,-1)<=t for i in credits),'overlapping studio bookings')
                busy_until.update({i:t+45 for i in credits})
                takes[p]=seq;minutes+=45*len(cast)
            if k=='release':
                need(p not in released,'duplicate project payment')
                need(p in takes and d['slot']+45<=t<=d['deadline'],'release clock or take')
                need(all(active.get(i)==admitted[p][i] or grants[p,i] for i in credits),'expired after-exit grant')
                fee=d['fee_minor'];buyer=d['patron'] if fee else producer
                need(actor==buyer,'unrelated payer')
                split=shares(fee,cast);expected=([(buyer,-fee)]+sorted(split.items())) if fee else []
                need([(i['member'],i['amount_minor']) for i in moves]==expected,'wrong coauthor distribution')
                released.add(p);register.append(dict(project=p,signatures=sorted(signs[p].items()),recording=takes[p],release=seq,
                    credits=sorted(credits),signed_shares=sorted((c['member'],c['bps']) for c in cast),
                    cash_postings=expected,recorded_at=d['slot'],released_at=t))
        elif k not in ('found','invite','join','leave'): raise Reject('unsupported artist action')
        if k!='record': need(e['minutes_per_member']==0,'unexpected studio minutes')
    return {'releases':register,'occupied_person_minutes':minutes}

def music(events,works,published):
    catalog={};playlists={};removed={};starts={};used=set();played=[];withdraw=[];daily=Counter();pending={}
    for seq,t,q,actor,a,r in events:
        k=a['kind'];eff=r['effect'];tag=eff['effect']
        if k=='release':
            key=(actor,a['song'])
            need(tag=='published' and key in works and works[key][0]=='song' and
                 0<works[key][1]<published.get(key,0)<seq,'absent native work/publication')
            catalog[seq]=(actor,a['song'],a['service'])
        elif k=='playlist':
            refs=a['releases']
            need(tag=='collected' and refs and len(set(refs))==len(refs) and
                 all(v in catalog and v not in removed for v in refs),'invalid playlist')
            need(type(a['public']) is bool and len({catalog[i][2] for i in refs})==1,'playlist visibility/service')
            playlists[seq]=(actor,refs,a['public'])
        elif k=='remove':
            rid=a['target'];obj=catalog.get(rid) or playlists.get(rid)
            need(tag=='removed' and obj and obj[0]==actor and rid not in removed,'unrelated withdrawal')
            removed[rid]=seq;withdraw.append(dict(ref=rid,seq=seq,at=t))
        elif k=='start':
            release=a['release'];pl=a.get('playlist')
            need(tag=='reserved' and release in catalog and release not in removed and 1<=a['limit_minutes']<=3 and
                 eff['until_minute']==t+a['limit_minutes'],'invalid music reservation')
            if pl is not None:
                need(pl in playlists and pl not in removed and release in playlists[pl][1],'unrelated playlist')
                need(playlists[pl][2] or playlists[pl][0]==actor,'private playlist access')
            need(actor not in pending,'overlapping music reservations');pending[actor]=seq
            starts[seq]=(actor,t,release,pl,a['limit_minutes'])
        elif k=='close':
            st=a['start'];need(st in starts and st not in used,'duplicate or detached listening payment')
            who,begin,rid,pl,limit=starts[st];used.add(st);author,song,service=catalog[rid];v=eff['result']
            need(pending.pop(actor,None)==st,'invalid listener reservation')
            need(actor==who and tag=='closed' and (v['start'],v['release'],v['playlist'],v['artist'],v['song'],v['service'])==
                 (st,rid,pl,author,song,service),'misattributed listen')
            need(v['end']=='complete','non-completion in this positive path')
            need(not a['cancel'] and rid not in removed and (pl is None or pl not in removed) and
                 author!=who and limit==3 and begin+3<=t<begin+3+1440 and v['cost_minutes']==3,'short/removed/cancelled listen')
            curator=playlists[pl][0] if pl is not None else None
            if curator in (actor,author): curator=None
            c=int(curator is not None)
            need((v['payment_seq'],v['currency'],v['fee_minor'],v['amount_minor'],v['author_minor'],v['curator'],v['curator_minor'])
                 ==(seq,'UAH',0,5,5-c,curator,c),'mismatched listen payment')
            daily[who,begin//1440]+=3;need(daily[who,begin//1440]<=12,'music calendar quota')
            played.append(dict(work=[author,song],source=works[author,song][1],publication=published[author,song],release=rid,
                         playlist=pl,listener=who,start=st,paid_seq=seq,minutes=3,payment_minor=5,at=t))
        else: raise Reject('unsupported music action')
    return dict(listened=played,withdrawn=withdraw,playlists=sorted(playlists))

def cinema(events):
    titles={};licenses={};windows={};starts={};used=set();progress=Counter();paid=set();register=[];pending={}
    for seq,t,q,actor,a,r in events:
        k=a['kind'];v=r['receipt'];need(v['seq']==seq,'receipt sequence')
        need(type(v['amount_minor']) is int and 0<=v['amount_minor']<=1_000_000,'invalid receipt amount')
        link=v['link'];title=link['title_id'];target=(actor,title)
        if k=='release':
            need(title==seq and a['minutes']>0 and a['service']==link['service'],'invalid title')
            titles[seq]=(actor,a['work_id'],a['minutes'])
        need(title in titles and (v['author'],v['work_id'])==titles[title][:2],'wrong film/author')
        if k in ('license','release'):
            key=(title,a['service'])
            need(actor==v['author'] and (link['license_seq'],link['service'])==(seq,a['service']),'license creator')
            if k=='license': need(a['title_id']==title and a.get('previous')==licenses.get(key),'stale license')
            w=a['window']
            if w is not None:
                need(type(w['price_minor']) is int and 0<=w['price_minor']<=1_000_000,'invalid license price')
                need(type(w['premiere']) is int and type(w['until']) is int and t<=w['premiere']<w['until'],'invalid license window')
            else:need(k=='license','release without window')
            licenses[key]=seq;windows[seq]=w
        if k in ('start','confirm','review'):
            lic=link['license_seq'];w=windows.get(lic)
            need(lic==licenses.get((title,link['service'])) and w and w['premiere']<=t<w['until'],'inactive grant')
        amount=0;cost=0;completed=False
        if k=='start':
            need(type(a['quoted_minor']) is int and 0<=a['quoted_minor']<=1_000_000,'invalid ticket quote')
            mins=a['minutes'];need(a['link']==link and a['quoted_minor']==w['price_minor'] and 0<mins<=titles[title][2]-progress[target],'start link/length')
            need(actor not in pending,'overlapping cinema reservations');pending[actor]=seq
            starts[seq]=(actor,t,link,mins,a['quoted_minor']);cost=mins
        elif k=='confirm':
            s=a['start_seq'];need(s in starts and s not in used,'duplicate or detached confirmation')
            who,at,source,mins,quote=starts[s]
            need(who==actor and link==source and t>=at+mins,'clip cannot establish elapsed full watch')
            need(pending.pop(actor,None)==s,'unrelated cinema reservation')
            used.add(s);progress[target]+=mins;need(progress[target]<=titles[title][2],'excess watch time');completed=progress[target]==titles[title][2]
            if completed:
                need(target not in paid,'duplicate ticket');paid.add(target);amount=quote
            register.append(dict(title=title,viewer=actor,start=s,confirm=seq,completed=completed,
                                 minutes=mins,position=progress[target],payment_minor=amount))
        elif k=='review': need(target in paid and a['link']==link,'review before completion')
        elif k not in ('release','license'): raise Reject('clip or unsupported cinema action')
        need((v['position'],v['completed'],v['cost_minutes'],v['amount_minor'])==
             (progress[target],completed,cost,amount),'receipt not supported by watched minutes/fee')
    return dict(views=register)

TAGS={'artists_v1','music','cinema_v1'}
def audit(db,mode):
    group=[];seen=set();world=None;works={};published={};seed=None
    for expected,(seq,t,tag,subject,p) in enumerate(rows(db),1):
        need(seq==expected,'gapped sequence')
        if tag=='world_created':
            need(seed is None,'multiple world roots');seed=p['seed']
        if tag=='action_resolved':
            for act in p['actions']:
                if act['ok']:
                    for actor,e in act['effects']:
                        if e['type']=='start_work': works[(actor,e['work']['id'])]=e['work']['kind'],seq
        elif tag=='work_monthly' and p.get('finished_quality') is not None:
            published.setdefault((p['id'],p['work']),seq)
        if tag in TAGS or p.get('type') in TAGS: need(p.get('type')==tag,'event header')
        if tag!=mode: continue
        r=p['record'];q=r['request'];stamp=q.get('stamp',q);wid=stamp['world_id']
        if mode=='cinema_v1' and q['action']['kind']=='release':
            ref=(q['actor'],q['action']['work_id'])
            need(ref in works and works[ref][0]=='film' and 0<works[ref][1]<published.get(ref,0)<seq,'native published film required')
        if 'stamp' in q: need(stamp['seed']==seed,'studio seed mismatch')
        if world is None: world=wid
        need(bool(wid) and wid==world and r['payload_version']==1 and stamp['expected_minute']==t and
             stamp['expected_revision']==seq-1,'world/revision/clock/version mismatch')
        key=q['request_id'];need(bool(key) and key not in seen,'duplicate request');seen.add(key)
        need(p['type']==tag and subject is None,'event header')
        group.append((seq,t,q,q['actor'],q['action'],r))
    need(group and seed is not None,'no events of selected type or world root')
    if mode=='artists_v1': result=artists(group);need(result['releases'],'no studio release')
    elif mode=='music': result=music(group,works,published);need(any(w['ref']==p['release'] and w['seq']>p['paid_seq'] for p in result['listened'] for w in result['withdrawn']),'paid material not subsequently removed')
    elif mode=='cinema_v1': result=cinema(group);need(any(v['completed'] for v in result['views']),'no full film')
    else: raise Reject('unknown mode')
    return {'world_id':world,'seed':seed,'scope':mode,'events':len(group),'register':result}
