"""Native local save checks. Mutate only copies created under this program's TemporaryDirectory."""
import argparse,copy,json,pathlib,sqlite3,subprocess,tempfile,time,statistics
from campaign import cli,host,snapshot

def main(a):
    stock,server,engine=[getattr(a,k).resolve() for k in ('stock','server','engine')]
    with tempfile.TemporaryDirectory(prefix='r6-167-recovery-') as td:
        d=pathlib.Path(td);db=d/'source.db'
        cli(stock,'new','--db',db,'--residents',16,'--seed',167102)
        with host(server,db) as c:
            scope=c.state(True)['world']
            def op(i,change):return dict(world=scope,expected=i,request_id='k'+str(i),change=change)
            pol={'audience':'public','reuse':True,'expires':None}
            cmd=op(0,{'op':'publish','text':'Only synthetic material','policy':pol})
            link=c.write(cmd)['link']
        # Deny private material from a separate stale simulator, not only the next tab reload.
        with host(server,db) as stale, host(server,db) as own:
            assert stale.read(link,'history')['text']=='Only synthetic material'
            own.write(op(1,dict(op='set_policy',id=1,version=1,stamp=link['stamp'],policy={**pol,'audience':'private'})))
            for s in ('link','collection','archive','export','cache','history','reuse'):stale.read(link,s,status=409)
        with host(server,db) as c:
            c.read(link,'link',status=404)
            new=c.state(True)['links'][0]
            c.read(new,'link',status=404);assert c.read(new,'link',True)['text']=='Only synthetic material'
            c.write({**cmd,'change':{**cmd['change'],'text':'different body'}},409)
        # Same-seed replacement at exactly the same path must fail closed while open.
        test=d/'replacement.db';snapshot(db,test)
        other=d/'other.db';snapshot(db,other)
        with host(server,test) as c:
            mine=c.state(True)['links'][0];other.replace(test)
            c.read(mine,'history',True,404)
        # Restore two divergent valid snapshots onto the SAME inode. Both lines
        # descend from the same protected #1, have the same revision/minute/author,
        # and both #2 publications are deliberately public synthetic markers.
        common=d/'common.db';cli(stock,'new','--db',common,'--residents',16,'--seed',167109)
        def publish(c,rev,text):
            sc=c.state(True)['world']
            return c.write(dict(world=sc,expected=rev,request_id=f'pub{rev}',change=dict(op='publish',text=text,policy=pol)))['link']
        with host(server,common) as c:publish(c,0,'common open marker')
        left=d/'line-a.db';right=d/'line-b.db';active=d/'restored-same-inode.db'
        for dest,label in ((left,'public A'),(right,'public B')):
            snapshot(common,dest)
            with host(server,dest) as c:publish(c,1,label)
        snapshot(left,active);inode=active.stat().st_ino
        with host(server,active) as c:
            old=c.state(True)['links'][1];prior=c.session;assert c.read(old,'link')['text']=='public A'
        snapshot(right,active);assert active.stat().st_ino==inode
        with host(server,active) as c:
            restored=c.state(True);current=restored['links'][1]
            assert [old[k] for k in ('world','id','version')]==[current[k] for k in ('world','id','version')]
            assert old['stamp']!=current['stamp'] and prior!=c.session
            for sf in ('link','collection','archive','export','cache','history','reuse'):
                c.read(old,sf,True,404);assert c.read(current,sf)['text']=='public B'
            bad=dict(world=current['world'],expected=2,request_id='stale-edit',change=dict(op='withdraw',id=2,version=2,stamp=old['stamp']))
            c.write(bad,409)
            fresh=c.session;c.session=prior
            c.write(dict(world=current['world'],expected=2,request_id='stale-close',change=dict(op='close',preview_revision=2,publication_count=2)),409)
            c.session=fresh;assert c.state(True)['owner']['preview']['revision']==2
        # Damaged replay rows should be rejected without changing their source.
        mutations={'author':lambda r:r.update(author=2),'text':lambda r:r['command']['change'].update(text='replaced'),
                   'revision':lambda r:r['command'].update(expected=10),'schema':lambda r:r.update(schema=77),
                   'checksum':lambda r:r.update(checksum=0)}
        for field in [*mutations,'subject','kind','minute']:
            p=d/(field+'.db');snapshot(db,p)
            with sqlite3.connect(p) as conn:
                seq,pay=conn.execute("select seq,payload from events where kind='consent167' order by seq limit 1").fetchone()
                if field in mutations:
                    v=json.loads(pay);mutations[field](v['record']);conn.execute('update events set payload=? where seq=?',(json.dumps(v),seq))
                elif field=='subject':conn.execute('update events set subject=1 where seq=?',(seq,))
                elif field=='kind':conn.execute("update events set kind='effects' where seq=?",(seq,))
                else:conn.execute('update events set t=t+1 where seq=?',(seq,))
            r=subprocess.run([str(engine),'report','--db',str(p)],capture_output=True)
            assert r.returncode!=0,(field,r.stdout[:160],r.stderr[:160])
        # 33 real publications and a same-state request burst; do not optimize by returning all private rows.
        pag=d/'pages.db';cli(stock,'new','--db',pag,'--residents',16,'--seed',167103)
        with host(server,pag) as c:
            sc=c.state(True)['world']
            for i in range(34):
                c.write(dict(world=sc,expected=i,request_id=f'p{i}',change=dict(op='publish',text=f'Local {i}',policy={**pol,'audience':'private' if i==3 else 'public'})))
            one=c.state();assert len(one['links'])==32 and one['next']==33
            two=c.req('/api/consent167/state?after='+str(one['next']));assert [x['id'] for x in two['links']]==[34] and two['next'] is None
            assert not any(x['id']==4 for x in one['links'])
            durations=[]
            for _ in range(50):
                start=time.perf_counter_ns();c.read(one['links'][0],'history');durations.append((time.perf_counter_ns()-start)/1e6)
            print(json.dumps({'mutations_rejected':len(mutations)+3,'multi_process_refused':7,'replacement_refused':True,'same_inode_old_routes_denied':7,'same_inode_new_routes_open':7,'stale_edits_closures_denied':2,'pagination':[32,1],
                   'open_ms_median':round(statistics.median(durations),3),'open_ms_p95':round(sorted(durations)[47],3),'n':50}))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('stock','server','engine'):p.add_argument('--'+n,type=pathlib.Path,required=True)
    main(p.parse_args())
