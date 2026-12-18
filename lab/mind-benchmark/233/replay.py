"""Rebuild the public CPU pipeline using pinned upstream code. Offline; no shell commands from records."""
import argparse,json,os,subprocess,sys,tempfile
from pathlib import Path
from assemble import need,lock,inventory,verify
from candidate import lines,js,pair,digest,report
P=Path(__file__).resolve().parent
BUNDLE='bcd025a51a637059a29f06ff55cc0616b9516667cd66b665e728a3eec1f2cfab'
PLAN='c11311b0d774182d81f5c8c5ad4ef816d580c4e4c87b4580698505b344f48549'
EXE='cd236facebfae602c0f882888648b85b8baf506602453d84012470e79741b022'
def main():
    c=argparse.ArgumentParser()
    for k in ('repo','supply','out'):c.add_argument(k,type=Path)
    for k in ('sources','snapshots','runtime','game','game-home'):c.add_argument('--'+k,type=Path)
    a=c.parse_args();r=a.supply.resolve();out=a.out.resolve();need(not out.exists(),'must use fresh output');out.mkdir()
    verify(r,inventory(a.repo,lock()));need(report(r)==js(P/'matrix.json'),'published matrix disagrees')
    trace=[];result={'scope':'public fixture reproduction, NOT independent candidate approval','checks':trace,'partial':[]}
    def cmd(n,args,rc=0,read=False,node=False):
        argv=(['node'] if node else [sys.executable,'-B'])+list(map(str,args))
        env={k:v for k,v in os.environ.items() if k in ('PATH','LANG','LC_ALL','LD_LIBRARY_PATH')}
        env.update(HOME=str(out),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',NO_PROXY='localhost,127.0.0.1',ALL_PROXY='http://127.0.0.1:9',HTTP_PROXY='http://127.0.0.1:9',HTTPS_PROXY='http://127.0.0.1:9',CUDA_VISIBLE_DEVICES='',PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
        proc=subprocess.run(argv,cwd=r/str(n),env=env,capture_output=True,timeout=350)
        if proc.returncode!=rc:raise ValueError(f'#{n} {args[0]} expected {rc}, got {proc.returncode}: '+proc.stderr.decode(errors='replace')[-750:])
        trace.append({'task':n,'program':str(args[0]),'mode':str(args[1]) if len(args)>1 and not str(args[1]).startswith('/') else None,'exit':rc})
        if read:return json.loads(proc.stdout)
    # Deliberate negative controls precede each green path.
    b=['validate','bundle','fixtures/bundle','--manifest-sha',BUNDLE,'--plan-sha']
    cmd(211,b+['0'*64],2);result['bundle']=cmd(211,b+[PLAN],read=True)
    result['dev']=cmd(211,['validate','corpus',r/'212/public.jsonl',r/'212/dev-key.jsonl'],read=True)
    cmd(229,['audit229.py','example','empty_success'],2);suite=cmd(229,['audit229.py','suite'],read=True)
    need(suite==js(r/'229/evidence.json')['observations'],'public audit differs');result['audit_controls']=len(suite['negative'])
    cmd(229,['-m','unittest','test_regression'])
    cmd(231,['trial.py','--negative'],2);v=cmd(231,['trial.py'],read=True);need(v==js(r/'231/evidence.json'),'blind recount')
    result['ballots']={k:v[k] for k in ('people','planned_cases','new_model_outputs','recount_matched','primary_agreement','mirror_consistent')}
    cmd(231,['-m','unittest','test_blind']);cmd(230,['-m','unittest','test230'])
    stats=cmd(230,['exercise.py'],read=True);need(stats==js(r/'230/stats.json'),'independent stats rebuild')
    cmd(232,['audit.py','--negative-control'],2);dashboard=cmd(232,['audit.py'],read=True);need(dashboard==js(r/'232/evidence/reconciliation.json'),'dashboard')
    result['dashboard']=dashboard;cmd(232,['--test','test.cjs'],node=True)
    projection=cmd(232,['build.py','--pack',r/'211/fixtures/bundle','--source-sha',lock()[3]['sha']],read=True)
    need(projection==js(r/'232/sample.json'),'fresh 211 public dashboard projection diverged')
    if a.sources:
        for stage in ('training','selection','evaluation'):
            z=out/(stage+'.zip');cmd(228,['pack.py','build',stage,z,'--sources',a.sources.resolve()]);cmd(228,['pack.py','verify',stage,z])
        cmd(228,['tests.py',out]);result['archives']={p.stem:digest(p.read_bytes()) for p in sorted(out.glob('*.zip'))}
    else:result['partial'].append('offline transitive sources unavailable; stage packages not reconstructed')
    if a.sources and a.runtime and a.snapshots:
        for stage,folder in [('selection','select'),('training','train')]:
            cmd(228,['pack.py','run',stage,out/(stage+'.zip'),'--python',a.runtime.resolve(),'--snapshots',a.snapshots.resolve(),'--out',out/folder])
            receipt=js(out/folder/'receipt.json')
            need(receipt==dict(stage=stage,archive_sha256=result['archives'][stage],exit=0,cloud=False,target_quality_measured=False),'receipt')
        s=out/'select/selection';fresh=pair(lines(s/'plan.jsonl'),lines(s/'attempts.jsonl'),lines(s/'public.jsonl'))
        need(fresh==js(P/'matrix.json')['published_209'] and js(s/'summary.json')==js(r/'209/evidence/summary.json'),'fresh selection mismatch')
        for k in ('public','attempts','plan'):cmd(211,['validate','rows',k,s/(k+'.jsonl')])
        result['fresh_plan']=fresh;v=js(out/'train/training/report.json')
        need(v==js(r/'227/evidence/profile-0.json'),'changed training report')
        result['training']={k:v['trial'][k] for k in ['step','seen_rows','trainable','validation_n','logit_delta','reload_delta','adapter_signature']}
        result['training'].update(resume_exact=v['resume_exact'],full_model_quality=v['full_model_quality'],negative_controls=len(v['controls']))
    else:result['partial'].append('no fresh selection/training runtime or snapshots')
    if a.sources and a.runtime and a.game and a.game_home:
        need(digest(a.game.read_bytes())==EXE,'desktop not pinned reference binary')
        cmd(228,['pack.py','run','evaluation',out/'evaluation.zip','--python',a.runtime.resolve(),'--game',a.game.resolve(),'--game-home',a.game_home.resolve(),'--out',out/'eval'])
        g=js(out/'eval/game.json');need(g['remote_jobs']==0 and g['parent_reopened'] and g['provider_http_codes']==[422] and g['game_valid']==0 and g['simulation']=={'http_status':500} and g['raw_before_fallback'] and g['after_no_models']['to']!=g['after_no_models']['from'],'unexpected game result')
        result['game']={k:g[k] for k in ['binary_sha256','parent_reopened','provider_http_codes','game_valid','simulation','after_no_models','raw_before_fallback','remote_jobs']}
        result['tiny_modes']={}
        for k in ('fp32','qint8'):
            x=js(out/f'eval/{k}.json');need(x['warm_n']==6 and x['rejected_need_fallback']==1,'tiny validity');result['tiny_modes'][k]={'warm_n':6,'invalid_fraction':1.0}
    else:result['partial'].append('no fresh Linux Desktop evaluation')
    (out/'result.json').write_text(json.dumps(result,sort_keys=True,indent=2)+'\n')
    print('OK' if not result['partial'] else 'PARTIAL',len(trace),'explicit child exits;',result['partial'])
if __name__=='__main__':main()
