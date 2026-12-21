"""Independent physical-action recount; exact source IDs, not game summary names."""
import json,pathlib,sqlite3,sys
def open_snapshot(path):
  # Static exported fixture only. Immutable mode must never silently ignore a pending WAL.
  p=pathlib.Path(path).resolve();journal=pathlib.Path(str(p)+"-wal")
  if not p.is_file() or (journal.exists() and journal.stat().st_size):
    raise ValueError("expected a closed and checkpointed copy, not a live/unflushed save")
  return sqlite3.connect(p.as_uri()+"?mode=ro&immutable=1",uri=True)
def scan(path):
  db=open_snapshot(path)
  practice={};heard={};adopt=[];roots=[];published={};groups={};members={};warnings=[]
  for seq,t,k,data in db.execute("select seq,t,kind,payload from events order by seq"):
    e=json.loads(data);assert e['type']==k
    for a in e.get('actions',[]):
      actor=e['id'];p=a['primitive'];m=a.get('culture')
      for who,d in a['effects'] if a['ok'] else []:
        if d['type'] in ('group_create','group_join'):members.setdefault(who,set()).add(d['id'])
        if d['type']=='group_leave':members.setdefault(who,set()).discard(d['id'])
      if not m:continue
      assert a['ok'];step=m['step']
      if step in ('adopt','origin'):
        f=m.get('new',m.get('form'))
        actual=[d['record'] for who,d in a['effects'] if who==actor and d['type']=='life' and d['record']['change']=='session']
        assert len(actual)==1 and actual[0]['skill'] and actual[0]['entry']['minutes']==a['minutes']==90
        assert p['kind']=='leisure' and p['activity']=='practice' and p['subject']==f['subject']==actual[0]['entry']['subject']
        if step=='origin':assert seq==f['root'] and actor==f['founder'];roots.append((seq,actor))
        else:
          done,c=heard[m['heard']];assert c==m['old'] and c['to']==actor and done<t and f['root']==c['form']['root']
          assert (p['activity'],p['subject'])!=(m['instead']['activity'],m['instead']['subject'])
          adopt.append(dict(seq=seq,actor=actor,root=f['root'],founder=f['founder'],via=c['channel']['via'],at=t,old=c['form']['register'],new=f['register'],from_actor=c['from']))
        practice[seq]=(actor,t+a['minutes'],f)
      elif step=='published':
        assert p['kind']=='post' and m['seq']==seq and any(d['type']=='post' and d['id']==m['post'] and d['text']==p['text'] for _,d in a['effects'])
        published[m['post']]=seq
      elif step=='heard':
        c=m['contact'];source,end,f=practice[c['carrier']]
        assert end<t and source==c['from'] and f['root']==c['form']['root']
        ch=c['channel']
        if ch['via']=='public_reading':assert a['follow_origin']['post']==ch['post'] in published
        else:
          assert p['kind']=='meet' and {actor,p['who']}=={source,c['to']}
          assert all(any(who==i and d['type']=='relation' and d['with']==j and d['d']>0 for who,d in a['effects']) for i,j in [(actor,p['who']),(p['who'],actor)])
          if ch['via']=='group_meeting':assert ch['group'] in members[actor]&members[p['who']]
        heard[seq]=(t+a['minutes'],c)
  return adopt,roots
if __name__=='__main__':
 for s in sys.argv[1:]:
  p=pathlib.Path(s);a,roots=scan(p);ctrl,_=scan(p.with_suffix('.no-contact.sqlite'));target={r for r,who in roots if who in [1,4]}
  assert not any(v['root'] in target for v in ctrl)
  print(json.dumps(dict(world=p.name,supported=a,no_contact_roots=0)),flush=True)
