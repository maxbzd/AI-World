"""Directed local service lifecycle on the verified #155 CLI used in #179; never a natural frequency."""
from collections import defaultdict
import argparse,json,subprocess,sqlite3
from pathlib import Path
from endurance import copy_db,hfile,reader,require,rows_hash,write

def check(root,exe,seed):
    root.mkdir(mode=0o700);db=root/'created.sqlite'
    def cmd(*args,reject=None):
        r=subprocess.run([str(exe),*map(str,args)],capture_output=True,text=True,timeout=120)
        if reject:
            require(r.returncode!=0 and any(w in r.stderr for w in reject),'unexpected response: '+r.stderr[-200:]);return r.returncode
        require(r.returncode==0,r.stderr[-300:]);return r.stdout
    cmd('new','--catalog','empty','--db',db,'--seed',seed,'--residents',32)
    def call(q,ref=None):
        out=cmd('founding','--db',db,'--json',json.dumps(q),reject=ref)
        return out if ref else json.loads(out)
    def view(w):return call({'method':'view','actor':w})
    def act(w,p,op,ref=None,**fields):
        v=view(w);return call(dict(method='act',scope=v['scope'],actor=w,product=p,expected_revision=v['revision'],
            expected_minute=v['now_minute'],request_id=f"186:{v['revision']}:{w}:{op}",op=dict(kind=op,**fields)),ref)
    def sig():
        with reader(db) as c:
            return {k:rows_hash(c.execute(f'SELECT * FROM {k} ORDER BY {order}'))
                    for k,order in [('events','seq'),('meta','key'),('founding_150_data','seq')]}
    groups=defaultdict(list)
    for w in range(1,33):
        try:v=view(w)
        except ValueError as ex:
            if 'unavailable' not in str(ex):raise
            continue
        if v['cash_minor']>1000:groups[v['city']].append(w)
    owner,lead,buyer=max(groups.values(),key=len)[:3]
    pid=act(owner,0,'start',form='cooperative',service='distinct',price_minor=101,title='Учебный каталог')['product']
    act(owner,pid,'invite',resident=lead,bps=3333,duty='build');act(lead,pid,'accept')
    act(owner,pid,'work');act(owner,pid,'work');act(lead,pid,'work')
    act(owner,pid,'nominate',resident=lead);take=act(lead,pid,'take_lead')['seq']
    src_sig=sig();orig=db; copy_db(orig,root/'restored.sqlite');db=root/'restored.sqlite';require(sig()==src_sig,'handover backup changed')
    act(owner,pid,'leave'); before=sig(); act(lead,pid,'ready',['prototype unavailable']); require(sig()==before,'rejected release mutated world')
    db=orig; copy_db(orig,root/'released.sqlite');db=root/'released.sqlite'
    ready=act(lead,pid,'ready')['seq'];leave=act(owner,pid,'leave')['seq'];money=view(buyer)['cash_minor']
    buy=act(buyer,pid,'buy')['seq'];require(view(buyer)['cash_minor']==money-101,'wrong purchase')
    def use(ref=None):
        v=view(buyer);return call(dict(method='use',scope=v['scope'],actor=buyer,product=pid,data=[1,1,2]),ref)
    require(use()=={'service':'distinct','result':2},'service not working')
    before=sig();act(owner,pid,'close',['product unavailable']);require(sig()==before,'denial changed state')
    close=act(lead,pid,'close')['seq'];before=sig()
    use(['service unavailable']);require(sig()==before,'closed access changed state')
    cmd('report','--db',db,'--sample',0)
    copy_db(db,root/'reopened.sqlite');db=root/'reopened.sqlite';use(['service unavailable'])
    require(sig()==before,'reopen changed closed service')
    db=orig;require(sig()==src_sig,'original changed')
    out={'scope':'operator-directed local product, not a web page or natural site turnover','seed':seed,'binary':hfile(exe),'founder':owner,'successor':lead,'buyer':buyer,
        'product':pid,'premature_founder_exit_blocks_release':True,'seq_take_lead_ready_leave_buy_close':[take,ready,leave,buy,close],'paid_minor':101,'live_distinct_result':2,
        'closure_persists_after_restore':True,'old_owner_cannot_close':True,'branch_point_unchanged':True}
    write(root/'result.json',out);print(json.dumps(out))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--binary',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--seed',type=int,default=186214);a=p.parse_args();check(a.output,a.binary.resolve(),a.seed)
