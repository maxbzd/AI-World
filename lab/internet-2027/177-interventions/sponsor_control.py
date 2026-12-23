"""Assigned high-audience CONTROL; not evidence of naturally emerging sponsorship.
The regular R6 monthly settlement, not the fixture, must emit CreatorIncome.
"""
import sys,tempfile,pathlib,json,sqlite3,subprocess,hashlib
P=pathlib.Path;binary=str(P(sys.argv[1]).resolve())
def call(*args):return subprocess.run([binary,*map(str,args)],check=True,text=True,capture_output=True).stdout
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
with tempfile.TemporaryDirectory(prefix="sponsor177-") as temp:
 root=P(temp);src=root/'s.db';call('new','--db',src,'--seed',17744,'--residents',10)
 call('run','--db',src,'--days',7,'--mind','mock','--parallel',0)
 with sqlite3.connect(src) as c:
    at=int(c.execute("select value from meta where key='now'").fetchone()[0]);last=max((d['id'] for raw, in c.execute('select payload from events') for a in json.loads(raw).get('actions',[]) for _,d in a['effects'] if d['type']=='post'),default=0)
    # The native replay schema, a fictional initialized audience, no extra currency.
    for i in range(1,9):
        event={'type':'effects','id':1,'cause':'assigned high-audience control','effects':[[1,{'type':'post','id':i+last,'text':'Контрольный выпуск','topic':'проверка','likes':8,'comments':1,'new_followers':400}]]}
        c.execute("insert into events(t,kind,subject,payload) values (?,'effects',1,?)",(at,json.dumps(event,ensure_ascii=False)))
 before=sha(src);rows={}
 for name,ads in [('allow',True),('deny',False)]:
    rule={'service':'public','open':True,'city':None,'days':90,'fee_minor':0,'ads':ads,'retention_days':21,'recommendation_pct':100}
    cfg=root/(name+'.json');cfg.write_text(json.dumps(rule));args=['digital-fork','--db',src,'--rule',cfg]
    p=json.loads(call(*args));dest=root/name;call(*args,'--expected',p['token'],'--out-dir',dest)
    db=dest/'world.db';call('run','--db',db,'--days',32,'--mind','mock','--parallel',0)
    with sqlite3.connect(db) as conn:
        rows[name]=[{'seq':s,'minute':t,'minor':json.loads(v)['amount_minor'],'recipient':1} for s,t,v in conn.execute("select seq,t,payload from events where kind='creator_income' and subject=1 order by seq")]
 assert rows['allow'] and not rows['deny'] and sha(src)==before,rows
 P(sys.argv[2]).write_text(json.dumps({'kind':'assigned_positive_control','seed':17744,'source_sha256':before,'binary_sha256':sha(P(binary)),'results':rows},indent=2)+'\n')
