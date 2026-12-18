"""Corrupt only newly created temporary copies of the explicit synthetic trace, never its source."""
import argparse,copy,json,pathlib,sqlite3,subprocess,tempfile
p=argparse.ArgumentParser();p.add_argument("candidate");p.add_argument("world");a=p.parse_args()
bin=str(pathlib.Path(a.candidate).resolve());uri=pathlib.Path(a.world).resolve().as_uri()+"?mode=ro"
with sqlite3.connect(uri,uri=True) as con:
    rows=[(seq,t,json.loads(v)) for seq,t,v in con.execute("select seq,t,payload from events where kind='action_resolved' order by seq")]; cases=[]
    for step in ["origin","published","heard","adopt"]:
        got=next(((seq,t,ev) for seq,t,ev in rows if len(ev["actions"])==1 and ev["actions"][0].get("culture",{}).get("step")==step),None)
        if not got: continue
        seq,t,e=got
        cases+= [(step+":"+k,sql,v) for k,sql,v in [
            ("wrong-index","update events set kind=? where seq=?",("reflected",seq)),
            ("wrong-actor-index","update events set subject=? where seq=?",(9999,seq)),
            ("shift-time","update events set t=? where seq=?",(t+73,seq))] if not (step=="published" and k=="shift-time")]
        def edited(label,fn):
            ev=copy.deepcopy(e);fn(ev["actions"][0]);cases.append((step+":"+label,"update events set payload=? where seq=?",(json.dumps(ev,ensure_ascii=False,separators=(",",":")),seq)))
        if step in ["origin","published"]:edited("wrong-root",lambda x:x["culture"]["form"].update(root=2))
        if step=="heard":edited("wrong-speaker",lambda x:x["culture"]["contact"].update(**{"from":9999}));edited("extra-minute",lambda x:x.update(minutes=x["minutes"]+1))
        if step=="adopt":edited("wrong-practice",lambda x:x["culture"]["new"].update(subject="finance"));edited("false-exposure",lambda x:x["culture"].update(heard=1))
    original=subprocess.run([bin,"culture","--db",a.world,"--resident","2"],capture_output=True)
    assert original.returncode==0,original.stderr
    for label,sql,args in cases:
        with tempfile.TemporaryDirectory() as td:
            out=str(pathlib.Path(td)/"broken.sqlite")
            with sqlite3.connect(out) as dest:con.backup(dest);dest.execute(sql,args)
            r=subprocess.run([bin,"culture","--db",out,"--resident","2"],capture_output=True)
            if r.returncode==0: raise AssertionError(label+" silently accepted")
            print(label,"refused",flush=True)
    print("total",len(cases))
