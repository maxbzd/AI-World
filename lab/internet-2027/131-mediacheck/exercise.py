"""Reproduce controlled participants using the *pinned* game CLIs; build instructions in README."""
import argparse, json, hashlib, importlib.util, os, subprocess, sqlite3, sys, shutil
from pathlib import Path
from contextlib import closing, contextmanager
from register import rows,need

HERE=Path(__file__).resolve().parent
def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1<<20),b''): h.update(chunk)
    return h.hexdigest()

def dump(x,p): p.write_text(json.dumps(x,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
def verify(mode,db,fail=None,after=0):
    p=subprocess.run([sys.executable,'-B',str(HERE/'verify.py'),mode,str(db),'--after',str(after)],text=True,capture_output=True)
    need(p.returncode==(2 if fail else 0),f'{mode} unexpected exit {p.returncode}: {p.stdout} {p.stderr}')
    r=json.loads(p.stdout)
    if fail: need(fail in r['reason'],f'incidental rejection: {r}')
    return r
def cmd(argv,*,env=None):
    p=subprocess.run(list(map(str,argv)),text=True,capture_output=True,env=env,timeout=240)
    need(p.returncode==0,p.stderr[:400]);return p.stdout
def pin(path,pinned):
    return cmd(['git','-C',path,'rev-parse','HEAD']).strip()==pinned
@contextmanager
def local_repro(checkout,script,argv):
    cwd=Path.cwd();oldargs=sys.argv[:];oldpath=sys.path[:]
    try:
        os.chdir(checkout);p=next((checkout/'lab/internet-2027').glob('*/'+script))
        # Refuse modified tracked source or scenario scripts.
        need(not cmd(['git','diff','HEAD','--','core','lab','server']).strip(),'modified dependency source')
        sys.path.insert(0,str(p.parent));sys.argv=[str(p),*map(str,argv)]
        modspec=importlib.util.spec_from_file_location('user_route',p)
        m=importlib.util.module_from_spec(modspec);modspec.loader.exec_module(m);yield m
    finally:
        sys.argv=oldargs;sys.path[:]=oldpath;os.chdir(cwd)
def copydb(src,dst):
    need(not dst.exists(),'detached output must be new')
    with closing(sqlite3.connect(src.resolve().as_uri()+'?mode=ro',uri=True)) as a, closing(sqlite3.connect(dst)) as b: a.backup(b)
def altered(src,tmp,name,action,mode,why):
    dst=tmp/(name+'.db');copydb(src,dst)
    with closing(sqlite3.connect(dst)) as c:
        action(c);c.commit()
    before=digest(dst);reason=verify(mode,dst,why)['reason'];need(before==digest(dst),'checker wrote input')
    dst.unlink()
    return dict(scenario=name,reason=reason)
def edit_event(c,seq,transform):
    tag,raw=c.execute('select kind,payload from events where seq=?',(seq,)).fetchone()
    p=json.loads(raw);transform(p['record'])
    c.execute('update events set payload=? where seq=?',(json.dumps(p,ensure_ascii=False),seq))
def test_artist(args,src,out):
    stock=args.stock;artists=args.bins/'artists';old=out/'old.db';game=out/'game.db';off=out/'off.db'
    with local_repro(src,'probe.py',[]) as m:
        for op in (['new','--seed',str(args.seed),'--residents','16'],['run','--days','7','--mind','mock','--parallel','0']):
            cmd([stock,op[0],'--db',old,*op[1:]])
        copydb(old,game);copydb(old,off);initial=sum(1 for _ in rows(old))
        route,samples=m.case(game,artists);need(not route.get('stop'),'artist incompletion '+str(route.get('stop')))
        control=m.Player(off,artists)
        for t in route['checkpoints']:control.advance(t)
        observed=verify('artists_v1',game);records=observed['register']['releases'];pay=records[0]
        need([z['release'] for z in records]==route['releases'],'receipts / saved register mismatch')
        deltas={int(i):route['after'][i]-route['before'][i] for i in route['before']}
        postings=dict(pay['cash_postings'])
        need(all(deltas.get(w)==n for w,n in postings.items()) and all(d==postings.get(w,0) for w,d in deltas.items()),'wallet mismatch')
        paidseq=pay['release']
        def shift(c):
            def f(r):
                a,b=r['effect']['transfers'][1:3];a['amount_minor']-=1;b['amount_minor']+=1
            edit_event(c,paidseq,f)
        def duplicate(c):
            t,k,s,p=c.execute('select t,kind,subject,payload from events where seq=?',(paidseq,)).fetchone()
            last,now=c.execute('select seq,t from events order by seq desc limit 1').fetchone()
            v=json.loads(p);r=v['record'];r['seq']=last+1;r['request']['request_id']='independent-retry';r['request']['stamp'].update(expected_revision=last,expected_minute=now)
            c.execute('insert into events(seq,t,kind,subject,payload) values(?,?,?,?,?)',(last+1,now,k,s,json.dumps(v)))
        def altered_terms(c):
            def f(r):r['request']['action']['deal']['cast'][0]['bps']=4000;r['request']['action']['deal']['cast'][1]['bps']=6000
            edit_event(c,pay['project'],f)
        failures=[altered(game,out,'changed_signed_share',altered_terms,'artists_v1','wrong coauthor distribution'),
                  altered(game,out,'balanced_coauthor_shift',shift,'artists_v1','wrong coauthor distribution'),
                  altered(game,out,'repeat_payment_new_request',duplicate,'artists_v1','duplicate project payment')]
        return dict(register=observed,before_after_wallet_deltas=deltas,mutations=failures,
                    action_processes=len(samples),common_preintervention_rows=initial,
                    clock_control=verify('clock',off,after=initial),clock_candidate=verify('clock',game,after=initial))
def test_music(args,src,out):
    with local_repro(src,'cli.py',[]) as m:
        result=m.trial(args.stock,args.bins/'music',out,args.seed)
        db=out/'candidate.db';a=verify('music',db);n=a['register']['listened'][0]
        need((n['listener'],n['payment_minor'],n['minutes'])==(result['listener'],result['paid_minor'],result['minutes']),'music owner mismatch')
        return dict(register=a,natural_song_count=result['natural_songs'],old_rows=result['old_events'],owner_restarts=result['full_processes_measured'])
def test_cinema(args,src,out):
    stock=args.bins/'cinema-base-driver';new=args.bins/'cinema-driver';bin=args.bins/'cinema'
    with local_repro(src,'owner.py',[stock,new,bin]) as m:
        route=m.run(args.seed,out);db=out/'game.db';observed=verify('cinema_v1',db)
        partial,final=observed['register']['views'];need(not partial['completed'] and final['completed'],'two-part path absent')
        clipfile=next(args.live.glob('lab/internet-2027/126-*/trace.json'))
        actual_clip=next(z for z in json.loads(clipfile.read_text())['trace'] if z['kind']=='clip')
        def clip(c):
            def f(r):r['request']['action']={k:actual_clip[k] for k in ('kind','scene','show')}
            edit_event(c,final['confirm'],f)
        def first(c):
            def f(r):r['receipt'].update(completed=True,amount_minor=final['payment_minor'])
            edit_event(c,partial['confirm'],f)
        watch=route['wallet_before'];after=route['wallet_after'];pay=final['payment_minor']
        need([y-x for x,y in zip(watch,after)]==[-pay,pay,0],'cinema wallet mismatch')
        flaws=[altered(db,out,'substitute_real_clip',clip,'cinema_v1','clip or unsupported cinema action'),
               altered(db,out,'credit_half_as_full',first,'cinema_v1','receipt not supported')]
        return dict(register=observed,mutations=flaws,clip_source={'seq':actual_clip['seq'],'actor':actual_clip['actor'],'show':actual_clip['show'],'scene':actual_clip['scene']},wallet_delta=[-pay,pay,0],clock_control=verify('clock',out/'repeat.db',after=route['baseline_events']),
                    clock_candidate=verify('clock',db,after=route['baseline_events']),common_preintervention_rows=route['baseline_events'])
def main():
    ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['artist','music','cinema']);ap.add_argument('seed',type=int)
    for k in ['dep','stock','bins','live','out']:ap.add_argument('--'+k,type=Path,required=True)
    a=ap.parse_args()
    for k in ['dep','stock','bins','live','out']:setattr(a,k,getattr(a,k).resolve())
    manifest=json.loads((HERE/'manifest.json').read_text());pins={d['n']:d['sha'] for d in manifest['dependencies']}
    n={'music':124,'artist':127,'cinema':125}[a.mode]
    need(pin(a.dep,pins[n]) and pin(a.live,pins[126]),'wrong source pin')
    a.out.mkdir(exist_ok=False);result={'component':n,'source':pins[n],'seed':a.seed}
    result['result']={'artist':test_artist,'music':test_music,'cinema':test_cinema}[a.mode](a,a.dep,a.out)
    dump(result,a.out/'result.json')
if __name__=='__main__':main()
