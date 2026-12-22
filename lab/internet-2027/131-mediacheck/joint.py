"""One disposable combined-core world. Attempts real same-file transfer; never maps names."""
import argparse, hashlib, json, os, subprocess, sys
from pathlib import Path
from exercise import copydb,cmd,local_repro,pin,dump,HERE
from register import need,rows,audit
def cli(exe,db,who=None,action=None,extra=(),reject=False):
    argv=[exe,'music','--db',db,*extra]
    if who is not None:argv+=['--player',str(who)]
    if action is not None:
        verb,data=action;v=cli(exe,db,who)
        req=dict(world_id=v['world_id'],actor=who,request_id='joint-%d-%s-%d'%(v['revision'],verb,who),
                 expected_revision=v['revision'],expected_minute=v['now_minute'],action={'kind':verb,**data})
        argv+=['--apply',json.dumps(req)]
    p=subprocess.run(list(map(str,argv)),capture_output=True,text=True,env={**os.environ,'AIWORLD_MUSIC':'1'},timeout=90)
    if reject:need(p.returncode!=0,'unexpected success');return json.loads(p.stdout) if p.stdout else {'reason':p.stderr}
    need(p.returncode==0,'joint music CLI: '+p.stderr+' '+p.stdout[:250]);return json.loads(p.stdout)
def run(artists,bins,source,dest,seed):
    need(not dest.exists(),'refuse used directory');dest.mkdir()
    manifest=json.loads((HERE/'manifest.json').read_text());need(pin(artists,manifest['dependencies'][4]['sha']),'artist pin')
    db=dest/'combined.db';copydb(source,db)
    exe=bins/'pair-world'
    with local_repro(artists,'probe.py',[]) as m:
        route,_=m.case(db,bins/'pair-artists')
        need(not route.get('stop'),'studio path incomplete: '+str(route.get('stop')))
        ar=audit(db,'artists_v1')['register'];released=ar['releases'][0]
        creator=route['first_cast'][0];rec=released['recording']
        probe=cli(exe,db,creator,('release',dict(song=rec,service='spotify')),reject=True)
        need(probe.get('accepted') is False,'unconfirmed handoff refusal')
        # Same joint process/same physical world. An unrelated old R6 song is a
        # diagnostic control ONLY, not the studio output or an integration bridge.
        born=[p['id'] for _,_,tag,_,p in rows(db) if tag=='born']
        owner=work=None
        for i in born:
            try:v=cli(exe,db,i)
            except (ValueError,KeyError):continue
            songs=[w['id'] for w in (v.get('player') or {}).get('works',[]) if w['kind']=='song']
            if songs:owner,work=i,songs[0];break
        need(owner is not None,'no independent R6 song found')
        # Use explicit advance to a free evening; all clocks run through the joint core.
        v=cli(exe,db);now=v['now_minute'];delta=(22*60-now%1440)%1440
        if delta:cmd([exe,'run','--db',db,'--minutes',delta,'--parallel','0'])
        rel=cli(exe,db,owner,('release',dict(song=work,service='spotify')))['event_refs'][0]
        curator=next(i for i in born if i not in (owner,) and m.Player(db,bins/'pair-artists').people.get(i))
        pl=cli(exe,db,curator,('playlist',dict(title='Synthetic controls',public=True,releases=[rel])))['event_refs'][0]
        listened=None
        for i in born:
            if i in (owner,curator):continue
            v=cli(exe,db,i)
            if not v.get('player'):continue
            try:s=cli(exe,db,i,('start',dict(release=rel,playlist=pl,limit_minutes=3)))
            except ValueError as e:
                if any(x in str(e) for x in ('busy','insufficient_funds','unavailable')):continue
                raise
            listened=(i,s['event_refs'][0]);break
        need(listened,'no eligible listener');listener,start=listened
        cmd([exe,'run','--db',db,'--minutes','3','--parallel','0'])
        paid=cli(exe,db,listener,('close',dict(start=start,cancel=False)))
        need(paid['amount_minor']==5 and paid['result']['result']['curator_minor']==1,'joint curated settlement')
        cli(exe,db,owner,('remove',dict(target=rel)));need(not cli(exe,db)['releases'],'visible after removal')
        # Both catalogs must still reload and agree with independently read SQL.
        player=m.Player(db,bins/'pair-artists');need(player.state['catalog']==route['catalog'],'studio history lost')
        ar=audit(db,'artists_v1');mu=audit(db,'music');g=next(p for _,_,k,_,p in rows(db) if k=='world_created')
        need(g['seed']==seed,'seed mismatch')
        return dict(seed=seed,source='one SQLite file in temporary #124+#127 core',
                    studio_output=released,music_attempt_using_recording={'actor':creator,'song':rec,'accepted':False,'reason':probe['reason']},
                    independent_native_work=mu['register'],unrelated_work_control=True,
                    curator_minor=paid['result']['result']['curator_minor'],studio_release_count=len(ar['register']['releases']),
                    missing='No signed studio record → published R6 song mapping. No same-material performance. This is NOT month acceptance.')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for x in ['artists','bins','source','dest']:p.add_argument(x,type=Path)
    p.add_argument('seed',type=int)
    a=p.parse_args();paths=[getattr(a,k).resolve() for k in ('artists','bins','source','dest')]
    result=run(*paths,a.seed);dump(result,paths[-1]/'result.json')
