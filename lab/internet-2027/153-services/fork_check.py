"""Check actual R6 fork, previous-binary refusal and identical file replaced at the same path."""
import json,os,pathlib,shutil,subprocess,sys,tempfile,time
if not __debug__: raise SystemExit("assertions required")
stock,engine,services,played=map(lambda p:pathlib.Path(p).resolve(),sys.argv[1:])
def run(*args,req=None):
    return subprocess.run(list(map(str,args)),env={**os.environ,'AIWORLD_SERVICES':'1'},capture_output=True,text=True,input=json.dumps(req))
def desk(db):
    p=run(services,'--db',db,'--actor',2,'desk');assert p.returncode==0,p.stderr;return json.loads(p.stdout)
with tempfile.TemporaryDirectory() as td:
    p=pathlib.Path(td);fork=p/'copy.db';slot=p/'slot.db';replacement=p/'new.db'
    x=run(stock,'report','--db',played,'--sample',0);assert x.returncode and 'service_transfer_v1' in x.stderr
    x=run(engine,'fork','--db',played,'--out',fork);assert x.returncode==0,x.stderr
    a=desk(played);b=desk(fork);assert a['world_id']!=b['world_id'] and a['revision']==b['revision'] and not a['cards'] and not b['cards']
    shutil.copyfile(fork,slot)
    before=desk(slot);request=dict(world_id=before['world_id'],actor=2,expected_revision=before['revision'],expected_minute=before['now'],request_id='replacement',op={'op':'endpoint','label':'Не применять'})
    time.sleep(.02);shutil.copyfile(fork,replacement);os.replace(replacement,slot)
    bad=run(services,'--db',slot,'--actor',2,'god','--confirm',req=request);assert bad.returncode and 'WrongContext' in bad.stderr
    after=desk(slot);assert before['world_id']!=after['world_id'] and before['revision']==after['revision']
    print(json.dumps(dict(stock_rejected_new_event=True,native_fork_reopened=True,fork_revision=b['revision'],fork_visible_cards=len(b['cards']),same_path_refused=True,same_path_revision=after['revision'])))
