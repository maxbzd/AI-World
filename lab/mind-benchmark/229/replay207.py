"""Offline replay against two byte-pinned #207 implementations using public #202 examples."""
import argparse, hashlib, json, os, subprocess, sys, types
from pathlib import Path
PINS = {
 'old.py':('414b78909a92be0dc4cfa7fcf4e21de2f53c41a0','lab/mind-free/207/smoke207.py','cd1b51bfcbd174b52624d698d0a05ea62dd5b59cba2b1421ac1452efc2cb87a3'),
 'fixed.py':('5e2e90e67acb47e11261de082512ad96957df174','lab/mind-free/207/smoke207.py','d4e0b929b48382bd0a0aaac96921137e95f9534c60d088afc38f1d3f546315ec'),
 'report.json':('3ea7ee13f0ee1651f95268ff6c7475030a2e990a','lab/mind-free/202/examples/report.json','dd488e4cc39f7dd6e06e18f2aeca529eabe1937a1748dd3ec1e2f4d2faf6ace6'),
 'summary.csv':('3ea7ee13f0ee1651f95268ff6c7475030a2e990a','lab/mind-free/202/examples/summary.csv','1f781ad8d7054cf87fba3189c33295dcc7867ae0d60713fafc0dc1a6094b068c')}
def h(b):return hashlib.sha256(b).hexdigest()
def replay(pin_dir=None):
    data={}
    for name,(commit,path,digest) in PINS.items():
        if pin_dir:
            with open(pin_dir/name,'rb') as f:b=f.read(1<<20)
        else:
            b=subprocess.check_output(['git','--no-replace-objects','show',commit+':'+path],
                env={**os.environ,'GIT_ALLOW_PROTOCOL':'','GIT_NO_LAZY_FETCH':'1'})
        if h(b)!=digest:raise ValueError('pin mismatch: '+name)
        data[name]=b
    genuine=data['report.json'];summary=data['summary.csv']
    report=json.loads(genuine);run_id=report['run_id'];report['rows'][1]['output']=None
    changed=json.dumps(report,ensure_ascii=False,sort_keys=True).encode()
    output={}
    for name in ('old.py','fixed.py'):
        mod=types.ModuleType('pinned_parser')
        exec(compile(data[name],name,'exec'),mod.__dict__)
        for label,raw in [('genuine',genuine),('empty_success',changed)]:
            try:
                ans=mod.validate(raw,summary,run_id,{'report.json':h(raw),'summary.csv':h(summary)})
                if ans['launch_authorization'] is not False or ans['rules_rows']!=3:raise RuntimeError('unexpected admission/count')
                status='accepted_without_admission'
            except ValueError as exc: status=str(exc)
            expected='invalid answer fields' if (name,label)==('fixed.py','empty_success') else 'accepted_without_admission'
            if status!=expected:raise ValueError(f'{label} / {name}: {status} != {expected}')
            output[name+':'+label]=status
    return output
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--pins-dir',type=Path)
    try: print(json.dumps(replay(p.parse_args().pins_dir), sort_keys=True))
    except (OSError,ValueError,subprocess.CalledProcessError) as exc:sys.exit(str(exc))
