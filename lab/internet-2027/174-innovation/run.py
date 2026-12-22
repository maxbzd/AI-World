"""Native CLI paired comparison. Uses only disposable synthetic worlds; no network."""
import argparse, collections, hashlib, json, os, pathlib, sqlite3, subprocess, tempfile, time
p=argparse.ArgumentParser()
p.add_argument("cli",type=pathlib.Path)
p.add_argument("--seed",type=int,required=True)
p.add_argument("--days",type=int,default=112)
p.add_argument("--residents",type=int,default=32)
p.add_argument("--stock",type=pathlib.Path, help="also compare the unmodified native binary")
a=p.parse_args()
binpath=a.cli.resolve()
base_env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")}
def cli(binary,mode,*args):
  return subprocess.run([str(binary),*map(str,args)],env={**base_env,"AIWORLD_INNOVATION":mode},check=True,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout
def measure(path):
  h=hashlib.sha256(); m=collections.Counter(); gains=[]; before=[]; first=None; refs=[]
  with sqlite3.connect(path) as db:
    for seq,t,kind,subject,raw in db.execute("select seq,t,kind,subject,payload from events order by seq"):
      h.update(json.dumps([seq,t,kind,subject,raw],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
      m['events']+=1
      if kind!='action_resolved':continue
      for act in json.loads(raw)['actions']:
        i=act.get('innovation')
        if i:
          m[i['op']]+=1
          if first is None:first=[seq,t,subject,i]
          if len(refs)<8:refs.append([seq,t,subject,i['op'],i.get('owner')])
        for who,d in act['effects']:
          rec=d.get("record",{})
          if d.get("type")=='cash' and who==subject and i:m['cash_delta_minor']+=d['amount']
          if rec.get('change')!='session' or not (e:=rec.get('entry')):continue
          if e['activity'] in ('book','video','practice'):
            m['learning_minutes']+=e['minutes']; m['learning_sessions']+=1; gains.append(e['change'])
            if e['change']<=0: m['nonpositive']+=1
          if i and i['op']=='use':before.append(e['change'])
  return dict(metrics=m,proficiency_change_sum=round(sum(gains),5),receipt_gains=[round(x,5) for x in before],first=first,refs=refs,hash=h.hexdigest())
with tempfile.TemporaryDirectory(prefix='innovation174-') as temp:
  root=pathlib.Path(temp); birth=root/'created.sqlite'
  cli(binpath,'off','new','--db',birth,'--seed',a.seed,'--residents',a.residents)
  jobs=[('off',False),('renamed',False),('self-help',False),('tool',False),('tool',True)]
  if a.stock: jobs.append(('stock',False))
  out={}
  for mode,split in jobs:
    label=mode+('-restart' if split else ''); db=root/f'{label}.sqlite'; used=a.stock.resolve() if mode=='stock' else binpath
    cli(used,'off','fork','--db',birth,'--out',db)
    started=time.monotonic()
    for days in ([a.days//2,a.days-a.days//2] if split else [a.days]):
      cli(used,mode,'run','--db',db,'--days',days,'--parallel',0,'--mind','mock')
    dur=time.monotonic()-started; report=cli(used,'off','report','--db',db,'--sample',0)
    projection=next((json.loads(l.split(': ',1)[1]) for l in report.splitlines() if l.startswith('Местные методики: ')),[])
    out[label]={**measure(db),'projection':projection,'seconds':round(dur,3)}
    db.unlink()
  print(json.dumps({'seed':a.seed,'residents':a.residents,'days':a.days,'sha256':hashlib.sha256(binpath.read_bytes()).hexdigest(),'cases':out},ensure_ascii=False))
  assert out['off']['hash']==out['renamed']['hash']
  if a.stock:assert out['stock']['hash']==out['off']['hash']
  assert out['tool']['projection']==out['tool-restart']['projection']
  assert out['tool']['hash']==out['tool-restart']['hash']
