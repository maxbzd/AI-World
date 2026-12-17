"""Immutable model/profile receipts; no import-time network or model loading."""
import argparse, hashlib, json, os, shutil, ssl, urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
REG='9b111803ca9e0df1af35b6ddacf62daa5f343f68ebb6cbb093dacadcc8ec75ae'
ELIG='fcc3679c25d0eeab7f859f43152f549ad79f21efab0f5e157c9a52a40b384037'
REVISIONS=['cdbee75f17c01a7cc42f958dc650907174af0554','4cc6dfb1c59603ce2f21435f8431b6602e613054','851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a','945c40a4aa6f534d434a353207b8d42ecf7a5293']
CLASS={'qwen3':('Qwen3ForCausalLM','4.57.3'),'qwen3_5':('Qwen3_5ForConditionalGeneration','5.8.1')}
TEXT={'config.json','generation_config.json','tokenizer.json','tokenizer_config.json','chat_template.jinja'}
def runtime(p):
    cls,v=CLASS[p['model_type']]
    return cls,('5.8.1' if p['revision']==REVISIONS[1] else v)
def sha(data):return hashlib.sha256(data).hexdigest()
def profiles(inputs):
    data=(Path(inputs)/'registry.json').read_bytes()
    elig=(Path(inputs)/'eligibility.json').read_bytes()
    if sha(data)!=REG or sha(elig)!=ELIG:raise ValueError('changed #208 receipt')
    p=json.loads(data)['profiles'][:4]; e=json.loads(elig)['profiles'][:4]
    if [a['revision'] for a in p]!=REVISIONS or [(a['repo'],a['revision']) for a in e]!=[(a['repo'],a['revision']) for a in p]:raise ValueError('registry join')
    return p
def files(p,weights=False):
    extra=set()
    if weights:
        for idx,names in p['index_shards'].items():
            extra.add(idx);extra.update(names)
    return [f for f in p['files'] if f['path'] in TEXT|extra]
def verify(path,f):
    if path.is_symlink() or not path.is_file() or path.stat().st_size!=f['size']:raise ValueError('missing/wrong size: '+f['path'])
    if f['algorithm']=='git-blob-sha1':
        h=hashlib.sha1();h.update(('blob '+str(f['size'])+'\0').encode())
    elif 'sha256' in f['algorithm']:h=hashlib.sha256()
    else:raise ValueError('digest scheme')
    with path.open('rb') as src:
        for chunk in iter(lambda:src.read(1<<20),b''):h.update(chunk)
    if h.hexdigest()!=f['digest']:raise ValueError('wrong content: '+f['path'])
def verify_dir(p,root,weights=False):
    d=Path(root)/p['revision']
    if d.is_symlink():raise ValueError('symlinked snapshot')
    for f in files(p,weights):verify(d/f['path'],f)
    return d
def fetch_text(p,root):
    d=Path(root)/p['revision'];d.mkdir(parents=True,exist_ok=True)
    if d.is_symlink():raise ValueError('symlink')
    for f in files(p):
        name=f['path']; path=d/name
        if path.exists():verify(path,f);continue
        if f['size']>22000000:raise ValueError('oversized metadata')
        url='https://huggingface.co/'+p['repo']+'/resolve/'+p['revision']+'/'+name
        req=urllib.request.Request(url,headers={'User-Agent':'AIWorld209-public-tokenizer-v1'})
        with urllib.request.urlopen(req,timeout=50) as res:data=res.read(f['size']+1)
        import tempfile
        with tempfile.NamedTemporaryFile(dir=d,delete=False) as out:
            out.write(data);tmp=Path(out.name)
        try:verify(tmp,f);tmp.replace(path)
        finally:tmp.unlink(missing_ok=True)
    return p['repo']
if __name__=='__main__':
    ap=argparse.ArgumentParser(description='Optional public tokenizer/config receipts only, no model weights');ap.add_argument('inputs');ap.add_argument('root');a=ap.parse_args()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for x in pool.map(lambda p:fetch_text(p,a.root),profiles(a.inputs)):print(x)
