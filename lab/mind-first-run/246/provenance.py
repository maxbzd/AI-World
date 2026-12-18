"""Verify the published upstream lock without executing its Python or fetching objects."""
import ast, json, os, subprocess
from pathlib import Path
from packet import HERE,REV,need,sha

SOURCE = {
    'sha':'4840ee6be0faa34f67b94b170c31c7c0e3aba914',
    'path':'lab/mind-first-run/236/run236.py',
    'blob':'286717ba415dfdd1f4a5da014c4b4952114b9d22',
    'sha256':'8f8a3ee59553d11a4ed7c96930e70003682df2677deb5d4a87aed163821175fd',
    'input':'MODEL, REV, FILES (AST literals only)',
}
MODEL='Qwen/Qwen3-4B-Instruct-2507'

def verify236(repo: Path):
    manifest = json.loads((HERE/'manifest.json').read_bytes())
    need(manifest['inputs']['236']==SOURCE,'unexpected published 236 provenance pin')
    spec=SOURCE['sha']+':'+SOURCE['path']
    try:
        src=subprocess.run(['git','-C',str(repo),'-c','protocol.allow=never','show',spec],
                           env={**os.environ,'GIT_NO_LAZY_FETCH':'1','GIT_TERMINAL_PROMPT':'0'},
                           capture_output=True,check=True,timeout=10).stdout
    except (OSError,subprocess.SubprocessError) as exc:
        raise ValueError('published 236 pin unavailable in local Git objects; no fetch attempted') from exc
    need(sha(src)==SOURCE['sha256'],'published 236 source hash mismatch')
    selected={}
    for node in ast.parse(src).body:
        if isinstance(node,ast.Assign) and len(node.targets)==1:
            key=getattr(node.targets[0],'id',None)
            if key in {'MODEL','REV','FILES'}:
                need(key not in selected,'redefined published lock')
                selected[key]=ast.literal_eval(node.value)
    need(selected.get('MODEL')==MODEL and selected.get('REV')==REV and
         {name:list(v) for name,v in selected.get('FILES',{}).items()}==
         json.loads((HERE/'snapshot.json').read_bytes()),'published 236 literal locks differ')
