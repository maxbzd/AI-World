"""HTTP/SQLite integration only. No GUI claims; synthetic application worlds, never user files."""
import argparse,json,sys,tempfile
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError
from decimal import Decimal
def run(game,exe):
    sys.path.insert(0,str(game/'scripts'))
    from studio16_cases import desktop
    from run import db,dumps,sha
    result={}
    with tempfile.TemporaryDirectory(prefix='225-joint-') as t:
        data=Path(t)
        with desktop(str(exe),data) as app:
            def call(path,body=None,token=None,code=200):
                headers={'X-AIWorld':'1','Content-Type':'application/json'}
                if token:headers['X-AIWorld-View']=token
                req=Request(app.base+'/api/'+path,data=None if body is None else dumps(body).encode(),headers=headers)
                try:r=build_opener(ProxyHandler({})).open(req,timeout=45)
                except HTTPError as e:r=e
                with r:
                    assert r.code==code,(path,r.code,code)
                    return json.load(r),r.headers.get('x-aiworld-view')
            def unkeyed_world():return call('world')
            def duplicate(w):return app.api('worlds/'+w+'/duplicate',{'name':'225 same displayed name','reseed':False})['id']
            def open_(w):app.api('worlds/'+w+'/open',{})
            def cash(w):return int(Decimal(str(next(x for x in w['residents'] if x['id']==1)['cash_uah']))*100)
            orig=app.api('worlds',{'name':'225 start','seed':225041,'residents':5})['id'];open_(orig);a=duplicate(orig);b=duplicate(orig)
            orig_before=sha(dumps(db(data,orig)).encode());open_(a)
            w,token_a=unkeyed_world();assert token_a and w.get('world_id')==a
            command={'targets':[1],'ops':[{'op':'add_cash','uah':13.37}],'note':'225 synthetic'}
            envelope={'command':command,'confirmation':dict(w['god_context'],id='2'*32)}
            start=cash(w)
            receipt,token=call('god',envelope,token_a);assert not receipt['replayed'] and token==token_a
            replay,token=call('god',envelope,token_a);assert replay['replayed'] and token==token_a and replay['seq']==receipt['seq']
            assert cash(unkeyed_world()[0])-start==1337
            open_(b);wb,tb=unkeyed_world();assert tb!=token_a and cash(wb)==start
            call('god',envelope,token_a,412);assert cash(unkeyed_world()[0])==start
            open_(a);wa,ta=unkeyed_world();assert ta not in (token_a,tb)
            call('resident/1',None,token_a,412)
            stale=dict(envelope,confirmation=dict(w['god_context'],id='3'*32))
            err,token=call('god',stale,ta,412);assert token==ta and err['code']=='stale_god_confirmation'
            fresh=dict(envelope,confirmation=dict(wa['god_context'],id='4'*32))
            next_,token=call('god',fresh,ta);assert not next_['replayed'] and next_['seq']!=receipt['seq']
            rows=db(data,a);gods=[r for r in rows if r[2]=='god'];assert len(gods)==2
            assert cash(unkeyed_world()[0])-start==2674
            open_(orig);assert sha(dumps(db(data,orig)).encode())==orig_before
            result={'source':'fresh local HTTP and SQLite on assembled product Rust sources; no GUI; synthetic copies','exact_inputs':['067411e0072087d9456662ba3dcb443602671e4d','eaa11d08dfc8d720d1219d7a4319d592c604e6a3','546fbfba2aa74ace4287e62b346befdcb820840a'],'binary_sha256':sha(exe.read_bytes()),'same_key_actual_delta_minor':1337,'distinct_confirmed_delta_minor':2674,'currency':'UAH','marked_replay_same_seq':True,'journal_confirmed_operations':len(gods),'foreign_mutation_http':412,'late_read_http':412,'stale_here_http':412,'stale_here_error':err['code'],'foreign_copy_changed':False,'unchanged_original_journal_sha256':orig_before}
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('game',type=Path);p.add_argument('exe',type=Path);o=p.parse_args();print(json.dumps(run(o.game.resolve(),o.exe.resolve()),ensure_ascii=False,indent=2))
