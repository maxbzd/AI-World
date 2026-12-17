"""Run with two local binaries. All directories disposable. Raw request IDs stay in tmp."""
from desktop import *
import argparse, sys, shutil

def read_rss(pid):
    return int(next(x.split()[1] for x in Path('/proc',str(pid),'status').read_text().splitlines() if x.startswith('VmHWM:')))

def compare(base,new,out,seeds):
    for seed in seeds:
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            origin=root/'origin'
            with desktop(base,origin,False) as (call,_,_):
                world,db=create(call,origin,seed)
                natural=len(call('/api/world')['businesses'])
                target,(owner,actor)=instrument(call,world,db)
                call('/app/api/world/close',{})
            db0=digest(db)
            outcomes={}
            observed={}

            for mode in ['base','repeat','off','changed']:
                folder=root/mode
                shutil.copytree(origin,folder)
                p=folder/db.relative_to(origin)
                with desktop(base if mode in ['base','repeat'] else new,folder,mode=='changed') as (call,_,pid):
                    def post(**args):return call('/app/api/maps',args)
                    def view():return post(op='view',world_id=world,city='kyiv')
                    call('/app/api/worlds/'+world+'/open',{})
                    assert digest(p)==db0
                    before=call('/api/world')
                    if mode!='changed':
                        assert 'maps_available' not in before
                        assert call('/app/api/maps',dict(op='check',world_id=world),error=True)['status']==404
                    else:
                        t=time.perf_counter()
                        start=view()
                        observed['first_ms']=round((time.perf_counter()-t)*1000,2)
                        assert start['revision']==db0[0]
                        first=[x for x in start['points'] if x['name']=='Лист и кофе']
                        assert len(first)==2 and {x['business'] for x in first}=={target,target+1}
                        assert all(x['hours']==x['open_now']==None for x in first)
                        assert len(post(op='view',world_id=world,city='warsaw')['points'])==2

                        def req(who,**action):
                            v=view()
                            c=next(x for x in v['points'] if x['business']==target)
                            return dict(world_id=world,actor=who,business=target,request_id=f"req-{v['revision']}",expected_minute=v['now_minute'],expected_revision=v['revision'],version=c['version'],action=action)
                        def apply(r):
                            ans=post(op='apply',request=r)
                            assert ans['accepted'] and ans['amount_minor']==ans['cost_minutes']==0
                            return ans
                        r=req(actor,kind='suggest',listing=dict(district='obolonskyi',hours=dict(start=480,end=1035)))
                        proposal=apply(r)['revision']
                        assert apply(r)['reason']=='replayed'
                        def reject(r):
                            pre=digest(p)
                            assert call('/app/api/maps',dict(op='apply',request=r),error=True)['status']==409
                            assert pre==digest(p)
                        reject(dict(r,world_id='foreign'))
                        reject(dict(r,actor=owner))
                        reject(req(actor,kind='decide',proposal=proposal,accept=True))
                        reject(req(owner,kind='publish',listing=dict(district='wola',hours=None)))
                        cur=apply(req(owner,kind='decide',proposal=proposal,accept=True))
                        assert cur['revision']==proposal+1
                        apply(req(actor,kind='rate',stars=4))
                        cur=view()
                        card=next(x for x in cur['points'] if x['business']==target)
                        assert card['district']=='obolonskyi' and card['reviews']=={'sum':4,'count':1}
                        truth={target:'obolonskyi',target+1:'podilskyi'}
                        current=[x for x in cur['points'] if x['name']==first[0]['name']]
                        observed['matches']=[
                            sum(1 for key,area in truth.items() if any(x['business']==key and x['district']==area for x in rows))
                            for rows in [current[:1],first,current]
                        ]
                        observed.update(world=world,business=target,source=card['source_seq'],revision=card['version'],
                            before=first[0]['district'],after=card['district'],scheduled=card['hours'],rating=card['reviews'])
                        assert observed['matches']==[1,1,2] and card['open_now']==False
                        assert 'actor' not in json.dumps(cur) and 'request_id' not in json.dumps(cur)
                        ev=call('/api/events?after='+str(start['revision']))
                        public=json.dumps(ev)
                        assert 'map_v1' in public and 'entry' not in public and 'actor' not in public
                        assert before==call('/api/world')
                        call('/app/api/world/close',{})
                        call('/app/api/worlds/'+world+'/open',{})
                        assert view()==cur and apply(r)['reason']=='replayed'
                    t=time.perf_counter()
                    call('/api/run',dict(days=2))
                    elapsed=round((time.perf_counter()-t)*1000,2)
                    state=call('/api/world')
                    ev_count,ev_sha=digest(p,"kind!='map_v1'")
                    with sqlite3.connect(p) as c:
                        changes=c.execute("select count(*) from events where kind='map_v1'").fetchone()[0]
                        meetings=c.execute("""select count(*) from events e, json_each(e.payload,'$.actions') a
                          where e.kind='action_resolved' and json_extract(a.value,'$.primitive.kind')='meet'""").fetchone()[0]
                    assert changes==(3 if mode=='changed' else 0)
                    outcomes[mode]=dict(stock_events=ev_count,sha=ev_sha,maps=changes,ms=elapsed,
                        rss_kib=read_rss(pid),cash=round(sum(r['cash_uah']*100 for r in state['residents'])),
                        minute=state['now_minutes'],meet_attempts=meetings,world_digest=state['digest'])
                if mode=='changed':
                    saved_now=digest(p)
                    with desktop(new,folder,False) as (other,_,_):
                        other('/app/api/worlds/'+world+'/open',{})
                        assert 'maps_available' not in other('/api/world')
                        assert other('/app/api/maps',dict(op='check',world_id=world),error=True)['status']==404
                        assert digest(p)==saved_now
                    with desktop(new,folder,True) as (again,_,_):
                        again('/app/api/worlds/'+world+'/open',{})
                        replay=again('/app/api/maps',dict(op='view',world_id=world,city='kyiv'))
                        assert replay['revision']==saved_now[0]
                        assert again('/app/api/maps',dict(op='apply',request=r))['reason']=='replayed'
                        assert digest(p)==saved_now
                    observed.update(disabled_reopened=True,replayed=True)

            assert db0==digest(db)
            for metric in ['sha','cash','minute','meet_attempts','world_digest']:
                assert len({row[metric] for row in outcomes.values()})==1,(seed,metric,outcomes)
            print(json.dumps(dict(seed=seed,natural=natural,assigned=4,base_count=db0[0],observed=observed,series=outcomes)),file=out,flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('base');ap.add_argument('candidate');ap.add_argument('--clean',action='store_true')
    a=ap.parse_args()
    compare(a.base,a.candidate,sys.stdout,range(156101,156107) if a.clean else [156001,156002])
