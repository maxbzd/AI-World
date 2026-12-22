"""Copy only #160's box office into four *disposable* pinned dependency checkouts.
Tests receipts and world effects in the same real save, not the joint scheduler.
Requires HEAD and the four pins to be locally fetched; no merge or push.
"""
import argparse,json,os,pathlib,shutil,sqlite3,subprocess,tempfile
from collections import defaultdict
p=argparse.ArgumentParser();p.add_argument('--stock',type=pathlib.Path,required=True);p.add_argument('--target',type=pathlib.Path,required=True);p.add_argument('--out',type=pathlib.Path,required=True);p.add_argument('--pin',type=int,required=True);o=p.parse_args()
root=pathlib.Path(__file__).resolve().parents[3];o.target=o.target.resolve()/str(o.pin);o.out=o.out.resolve();o.out.mkdir(parents=True,exist_ok=True)
pins={120:"f2878d6187b0cef478ce99f17ebff098ba27f122",127:"71ebc24b43e5d9624f658c9ea8131d1643293245",142:"621075a75045b7c4e18a3e5f7737c296ef1c34c4",156:"ce126ced21b5078d9d2d308b770fe0b6c0a9305c"}
def shell(args,cwd=None,data=None):
    res=subprocess.run(list(map(str,args)),cwd=cwd,input=None if data is None else json.dumps(data),text=True,capture_output=True)
    if res.returncode:raise RuntimeError(str(args)+res.stderr[-4000:])
    return res.stdout
def edit(path,old,new):
    s=path.read_text();assert s.count(old)==1;path.write_text(s.replace(old,new))
with tempfile.TemporaryDirectory(dir=o.out,prefix=f'pin{o.pin}-') as work:
    work=pathlib.Path(work);src=work/'src';db=work/'world.db';sha=pins[o.pin]
    shell(['git','-C',root,'worktree','add','--detach',src,sha])
    try:
        assert shell(['git','rev-parse','HEAD'],src).strip()==sha
        core=src/'core/src';shutil.copytree(root/'core/src/concert160',core/'concert160')
        edit(core/'lib.rs','pub mod calendar;','pub mod calendar;\npub mod concert160;')
        edit(core/'sim.rs','    fn emit(&mut self,','    pub(crate) fn emit(&mut self,')
        edit(core/'store.rs','impl Store {','impl Store { pub(crate) fn concert_connection(&self)->&Connection{&self.conn}')
        (core/'bin').mkdir(exist_ok=True)
        (core/'bin/ticket_pair160.rs').write_text('use anyhow::Result; fn main()->Result<()>{let args:Vec<_>=std::env::args().collect();println!("{}",aiworld_core::concert160::execute(std::path::Path::new(&args[1]),serde_json::from_str(&args[2])?)?);Ok(())}')
        more={120:['--bin','aiworld'],127:['--bin','aiworld-artists'],142:['--example','payment142'],156:['--bin','map_pair160']}[o.pin]
        if o.pin==156:shutil.copy(root/'lab/internet-2027/160-events/map_pair.rs',core/'bin/map_pair160.rs')
        shell(['cargo','build','--locked','--offline','--target-dir',o.target,'-p','aiworld-core','--bin','ticket_pair160',*more],src)
        bins=o.target/'debug';client=bins/'ticket_pair160'
        if o.pin==142:
            scenario=json.loads(shell([bins/'examples/payment142',db,160142,'capture'],src));assert scenario['trace'] and scenario['mode']=='capture';previous='held, captured and refunded payment'
        else:shell([o.stock.resolve(),'new','--seed',160000+o.pin,'--residents',240,'--db',db,'--pack',src/'data/world/kyiv-2019'])
        ask=lambda q:json.loads(shell([client,db,json.dumps(q)],src))
        view=lambda a:ask(dict(type='view',actor=a))
        def act(a,kind,**kw):
            v=view(a);q=dict(type='act',world_id=v['world_id'],actor=a,expected_now=v['now'],expected_revision=v['revision'],request_id=f'r{v["revision"]}',op=dict(kind=kind,**kw));response=ask(q);assert response['accepted'];return response
        if o.pin==120:
            def cal(q):return json.loads(shell([bins/'aiworld','calendar120','--db',db,'--json',json.dumps(q)],src))
            def calact(a,op):
                v=cal(dict(type='view',actor=a));return cal(dict(type='act',actor=a,world_id=v['world_id'],expected_revision=v['revision'],expected_now=v['now'],request_id=f'c{v["revision"]}',op=op))
            calact(0,dict(kind='switch',on=True));calact(1,dict(kind='create',service='meet',agenda='Репетиция',local_start=1200,duration=20));previous='native Meet room created'
        if o.pin==127:
            ar=bins/'aiworld-artists';os.environ['AIWORLD_ARTISTS']='1'
            state=json.loads(shell([ar,'--db',db,'--god','inspect'],src))
            a=state['people'][0]['id']
            # Try a different real resident if the first founder is underage.
            for person in state['people']:
                q=dict(actor=person['id'],request_id='studio-found',stamp=state['stamp'],action=dict(kind='found',title='Камерная сцена'))
                try:r=json.loads(shell([ar,'--db',db,'--god','apply'],src,q))
                except RuntimeError as e:
                    if 'Adult' not in str(e) and 'Ineligible' not in str(e):raise
                    continue
                assert r['accepted'];break
            else:raise AssertionError('no eligible founder')
            previous='native artists studio founded'
        if o.pin==156:
            m=json.loads(shell([bins/'map_pair160',db,'prepare'],src));assert m['points'];previous='native map listing published'
        v=view(1);people=v['people'];groups=defaultdict(list)
        for r in people:groups[(r['city'],r['district'])].append(r['id'])
        if o.pin==156:
            place=m['points'][0];h,s,*_=groups[('kyiv',place['district'])];hall=place['name']
        else:
            city=defaultdict(list)
            for r in people:city[r['city']].append(r['id'])
            h,s=max(city.values(),key=len)[:2];hall='Сцена'
        b=next(r['id'] for r in people if r['id'] not in [h,s] and view(r['id'])['cash_minor']>1001)
        before=view(b)['cash_minor'];now=v['now'];start=(now//1440+1)*1440+180
        act(h,'enable');act(h,'publish',title='После репетиции',service='Eventbrite',venue=hall,artist=s,start=start,minutes=30,capacity=1,price_minor=1001,work=None);act(s,'confirm_set',concert=1);act(b,'buy',concert=1);assert view(b)['cash_minor']==before-1001
        if o.pin==120:assert cal(dict(type='view',actor=1))['rooms'][0]['agenda']=='Репетиция'
        if o.pin==127:assert json.loads(shell([ar,'--db',db,'--god','inspect'],src))['stamp']['expected_revision']==view(b)['revision']
        if o.pin==156:assert json.loads(shell([bins/'map_pair160',db,'read'],src))['points'][0]['district']==place['district']
        act(h,'cancel',concert=1);assert view(b)['cash_minor']==before
        print(json.dumps(dict(pin=o.pin,sha=sha,upstream=previous,ticket_price=1001,net_after_cancel=0,revision=view(b)['revision'],scope='pairwise native receipt/reopen; no simultaneous ticking or automatic cross-service reservations')))
    finally:shell(['git','-C',root,'worktree','remove','--force',src])
