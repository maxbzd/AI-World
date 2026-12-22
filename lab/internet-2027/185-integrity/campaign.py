"""Create only temporary synthetic worlds; never takes an existing world as input."""
from __future__ import annotations
from collections import Counter
import argparse, copy, hashlib, importlib.util, json, os
from pathlib import Path
import sqlite3, subprocess, sys, tempfile, time
from contextlib import closing

HERE=Path(__file__).resolve().parent
AUDITOR=HERE.parents[2]/'scripts/integrity185.py'
spec=importlib.util.spec_from_file_location('check',AUDITOR)
check=importlib.util.module_from_spec(spec);spec.loader.exec_module(check)


def spawn(*args,expected=0):
    p=subprocess.run([str(x) for x in args],capture_output=True,text=True)
    if p.returncode!=expected:
        raise RuntimeError(f'{Path(args[0]).name} {str(args[1])[:40]} returned {p.returncode}, expected {expected}: {p.stderr[-500:]} {p.stdout[-350:]}')
    return p.stdout


def game_json(*a):
    return json.loads(spawn(*a))


def bag(fix,db):
    s=game_json(fix,'state',db)
    return {**{'resident:'+k:v for k,v in s['balances'].items()},**{'company:'+k:v for k,v in s['firms'].items()}}


def backup(src,dst):
    if dst.exists():raise RuntimeError('destination already exists')
    with closing(sqlite3.connect(src.resolve().as_uri()+'?mode=ro',uri=True)) as a, closing(sqlite3.connect(dst)) as b:
        a.backup(b)


def save_witness(w,path):path.write_text(json.dumps(w))


def readout(db,w,td,expected):
    p=td/'witness.json';save_witness(w,p)
    return game_json_expected(expected,sys.executable,AUDITOR,db,'--witness',p)


def game_json_expected(expected,*a):return json.loads(spawn(*a,expected=expected))


def compare(db,w):
    """Two weaker baselines on exactly the same logical input as the full audit."""
    predicted=Counter();zero=True
    with closing(check.read_copy(db)) as c:
        for raw, in c.execute("select payload from events where seq>? and kind='licensing170' order by seq",(w['start_seq'],)):
            legs=json.loads(raw)['record']['transfers'];zero &= sum(x['minor'] for x in legs)==0
            for x in legs:predicted[check.account(x['account'])]+=x['minor']
    terminal=w['steps'][-1]['observed']
    return zero,all(predicted[k]==terminal[k]-v for k,v in w['opening'].items())


def change(db,seq,func,at=None):
    with closing(sqlite3.connect(db)) as c, c:
        (s,)=c.execute('select payload from events where seq=?',(seq,)).fetchone()
        e=json.loads(s);func(e['record'])
        c.execute('update events set payload=? where seq=?',(json.dumps(e),seq))
        if at is not None:c.execute('update events set t=? where seq=?',(at,seq))


def trial(seed,bin,fix,td,days,storage=None,checker=None,trade=None):
    db=td/'world.sqlite';spawn(bin,'new','--db',db,'--seed',seed,'--residents','16')
    spawn(bin,'run','--db',db,'--days',days,'--mind','mock')
    untested=game_json_expected(2,sys.executable,AUDITOR,db)
    roles=game_json(fix,'stage',db)
    a,b,c,d,f=(roles[k] for k in ('author','operator','team','other','publisher'))
    def cli(actor,body,fail=False):
        out=spawn(bin,'licensing','--db',db,'--enable','--actor',actor,'--json',json.dumps(body),expected=1 if fail else 0)
        return None if fail else json.loads(out)
    def desk(i):return cli(i,{'mode':'desk'})
    init=cli(a,{'mode':'init'}); now=init['minute'];begin=desk(a)['revision']
    h=hashlib.sha256()
    with closing(check.read_copy(db)) as cn:
        for row in cn.execute('select seq,t,kind,subject,payload from events order by seq'):check.prefix_update(h,row)
    w=dict(schema='integrity185.witness/1',now=now,seed=seed,start_seq=begin,world=init['world'],prefix_sha256=h.hexdigest(),opening=bag(fix,db),steps=[])
    def make(i,key,op):
        obs=desk(i);return dict(key=key,minute=obs['minute'],expected=obs['revision'],world=obs['world'],op=op)
    def put(i,key,op):
        # Capture the client's input before the game ever processes it.
        cmd=make(i,key,op);step=dict(actor=i,request=copy.deepcopy(cmd))
        out=cli(i,{'mode':'submit','request':cmd})
        if out['duplicate']:raise AssertionError('unexpected duplicate')
        step['observed']=bag(fix,db)  # actual strict replay in a new process first
        with closing(check.read_copy(db)) as cc:
            raw=cc.execute('select payload from events where seq=?',(out['receipt']['seq'],)).fetchone()[0]
            step['record_sha256']=hashlib.sha256(raw.encode()).hexdigest()
            w['seal']=cc.execute("select value from meta where key='licensing170-seal'").fetchone()[0]
        w['steps'].append(step)
        return out['receipt']['seq'],cmd
    sv={'operator':b,'key':'district'};term=dict(work=1,source=None,service=sv,rights=['show'],start=now,end=now+100,price_minor=12345,
        author_bp=5000,team=[{'resident':c,'bp':3333}],publisher={'bp':1667,'account':{'company':f}})
    g,_=put(a,'grant',{'op':'grant','terms':term})
    use=lambda s:{'op':'use','grant':g,'service':sv,'right':'show','usage':s}
    s1,cmd=put(b,'pay-1',use('show-1'))
    if not cli(b,{'mode':'submit','request':cmd})['duplicate']:raise AssertionError('same request failed to be idempotent')
    mid=td/'pending.sqlite';backup(db,mid);midw=copy.deepcopy(w);midw['end_seq']=s1
    midok=readout(mid,midw,td,0)
    if (midok['refundable_minor'],midok['refundable_sales'])!=(12345,1):raise AssertionError(midok)
    # Wrong service must not cause a new access event or transfer.
    count=desk(b)['revision'];money=bag(fix,db)
    cli(b,{'mode':'submit','request':make(b,'wrong-service',use('never')|{'service':sv|{'key':'other'}})},True)
    if (count,money)!=(desk(b)['revision'],bag(fix,db)):raise AssertionError('refusal changed the game')
    s2,_=put(b,'pay-2',use('show-2'))
    # The native economy may leave a recipient below zero before this window.
    # Two sales do NOT imply a refund is affordable. Predict from actual wallets
    # and the independently hand-calculated distribution; never inject funding.
    wallets=bag(fix,db)
    owed={f'resident:{a}':6172,f'resident:{c}':4115,f'company:{f}':2058}
    short={k:{'available':wallets[k],'refund_due':v} for k,v in owed.items() if wallets[k]<v}
    refund={'op':'refund','sale':s1}
    if short:
        rr=desk(b)['revision'];cmd=make(b,'refund-1',refund)
        denied=subprocess.run([str(bin),'licensing','--db',str(db),'--enable','--actor',str(b),'--json',json.dumps({'mode':'submit','request':cmd})],capture_output=True,text=True)
        if denied.returncode==0 or 'insufficient original wallet' not in denied.stderr:raise AssertionError('unexpected refusal outcome')
        if bag(fix,db)!=wallets or desk(b)['revision']!=rr:raise AssertionError('partial debit on refused refund')
        rf=None
    else:
        rf,_=put(b,'refund-1',refund)
    rev,_=put(a,'revoke',{'op':'revoke','grant':g})
    w['end_seq']=rev;after=td/'reopened.sqlite';backup(db,after)
    # Fresh OS processes for every engine and audit step. Verify base save was not written.
    with open(db,'rb') as src:retained=(hashlib.file_digest(src,'sha256').hexdigest(),os.stat(db).st_size)
    t0=time.monotonic_ns();original=readout(db,w,td,0);ms=(time.monotonic_ns()-t0)/1e6
    restored=readout(after,w,td,0)
    if original!=restored or bag(fix,after)!=w['steps'][-1]['observed']:raise AssertionError('reopen changed evidence')
    expected_open=2 if short else 1
    if (original['refundable_minor'],original['refundable_sales'])!=(expected_open*12345,expected_open):raise AssertionError(original)
    dependencies={}
    if storage:
        # Real #181 archive open + mandatory strict replay + checked restore in another process.
        ar=td/'private.r6';re=td/'archive-restored.sqlite'
        args=('--checker',checker,'--pack','data/world/kyiv-2019')
        saved=game_json(sys.executable,storage,'create',after,ar,*args)
        reopened=game_json(sys.executable,storage,'restore',ar,re,'--sha256',saved['archive_sha256'],*args)
        if readout(re,w,td,0)!=original or bag(fix,re)!=w['steps'][-1]['observed']:raise AssertionError('restore mismatch')
        dependencies['storage181']={'checked_archive':True,'rows':reopened['replay']['events'],'world_digest':reopened['replay']['world_digest']}
    if trade:
        separate=game_json_expected(2,sys.executable,trade,after)
        dependencies['trade147']='no qualified trade evidence; exit 2'
    results=[]
    def mutant(label,fn,reason):
        target=td/(label+'.sqlite');backup(db,target);wit=copy.deepcopy(w);fn(target,wit)
        zero,end=compare(target,wit);r=readout(target,wit,td,1)
        if r['reason']!=reason:raise AssertionError((label,reason,r))
        results.append({'case':label,'reason':reason,'at_seq':r.get('at_seq'),'basis_seq':r.get('basis_seq'),
                        'zero_sum_detected':not zero,'terminal_wallets_detected':not end})
    def amount(path,seq):
        def edit(r):
            r['transfers'][1]['minor']+=1;r['transfers'][2]['minor']-=1
        change(path,seq,edit)
    mutant('amount',lambda p,w:amount(p,s1),'wrong_allocation')
    mutant('owner',lambda p,w:change(p,g,lambda r:r.update(actor=d)),'wrong_actor')
    def termshift(path,w):
        past=term['end'];w['steps'][1]['request']['minute']=past
        change(path,s1,lambda r:r['input'].update(minute=past),past)
    mutant('deadline',termshift,'expired_or_early')
    mutant('reference',lambda p,w:change(p,s1,lambda r:r['input']['op'].update(grant=g+100)),'unknown_grant_id')
    mutant('context',lambda p,w:change(p,s1,lambda r:r['input']['op']['service'].update(key='different')),'access_context')
    mutant('repeat',lambda p,w:change(p,s2,lambda r:r['input']['op'].update(usage='show-1')),'duplicate_payment')
    def offset(p,w):
        amount(p,s1)
        def inverse(r):r['transfers'][1]['minor']-=1;r['transfers'][2]['minor']+=1
        change(p,s2 if rf is None else rf,inverse)
    mutant('compensated',offset,'wrong_allocation')
    def hidden(p,w):
        # No change to any posted legs; only one actual independently observed wallet is wrong.
        key='resident:'+str(c);w['steps'][1]['observed'][key]+=1
    mutant('intermediate_wallet',hidden,'wallet_disagreement')
    mutant('changed_receipt_checksum',lambda p,w:change(p,s1,lambda r:r.update(checksum=0)),'record_image_changed')
    def damage_seal(p,w):
        with closing(sqlite3.connect(p)) as cn, cn:cn.execute("update meta set value='damaged' where key='licensing170-seal'")
    mutant('changed_book_seal',damage_seal,'unsealed_end')
    def damage_clock(p,w):
        with closing(sqlite3.connect(p)) as cn, cn:cn.execute("update meta set value='999999' where key='now'")
    mutant('changed_clock',damage_clock,'world_clock_disagreement')
    mutant('wrong_world',lambda p,w:w.update(world='0'*32+'-'+'1'*16),'wrong_world')
    def truncate(p,w):
        with closing(sqlite3.connect(p)) as conn, conn:conn.execute('delete from events where seq=?',(rev,))
    mutant('truncation',truncate,'truncated_window')
    with open(db,'rb') as src:
        if retained!=(hashlib.file_digest(src,'sha256').hexdigest(),os.stat(db).st_size):raise AssertionError('audit modified input')
    return dict(seed=seed,days_before_staging=days,scope='assigned native R6 licensing window; not autonomous trade',
                refund={'outcome':'refused_insufficient' if short else 'paid','shortfalls':short},dependencies=dependencies,stock_control=untested,verified=original,verified_reopened=restored==original,denial_unchanged=True,
                replay_idempotent=True,msec_cli=round(ms,3),mid_refundable_minor=midok['refundable_minor'],mutants=results)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--game',type=Path,required=True);p.add_argument('--fixture',type=Path,required=True)
    p.add_argument('--repo',type=Path,required=True,help='pinned #170 checkout containing the pack');p.add_argument('--seed',type=int,action='append',required=True)
    p.add_argument('--storage',type=Path,help='optional pinned #181 scripts/storage181.py');p.add_argument('--checker',type=Path,help='strict #170+#181 checker');p.add_argument('--trade',type=Path,help='optional #147 scripts/tradecheck.py')
    p.add_argument('--days',type=int,default=7);p.add_argument('--work-parent',type=Path)
    a=p.parse_args();bin=a.game.resolve();fix=a.fixture.resolve();parent=a.work_parent.resolve() if a.work_parent else None
    storage=a.storage.resolve() if a.storage else None; checker=a.checker.resolve() if a.checker else None; trade=a.trade.resolve() if a.trade else None
    if bool(storage)!=bool(checker):p.error('use --storage and --checker together')
    os.chdir(a.repo.resolve())
    for seed in a.seed:
        with tempfile.TemporaryDirectory(prefix='synthetic185-',dir=parent) as d:
            print(json.dumps(trial(seed,bin,fix,Path(d),a.days,storage,checker,trade),sort_keys=True),flush=True)


if __name__=='__main__':main()
