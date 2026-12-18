"""Build a single network-free HTML file; pack public #211 2.0.0 logs only."""
import argparse, hashlib, json, re, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SRC=ROOT/"inputs"
def need(c,m):
    if not c: raise ValueError(m)
def sha(b):return hashlib.sha256(b).hexdigest()
def pairs(ls):
    d={}
    for k,v in ls:
        need(k not in d,'duplicate JSON key');d[k]=v
    return d
def bad(_):raise ValueError('nonfinite number')
def loads(s):return json.loads(s,object_pairs_hook=pairs,parse_constant=bad)
def enc(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def jp(p):return loads(p.read_text())
def jl(p):return [loads(s) for s in p.read_text().splitlines() if s.strip()]
def pack(folder,revision):
    need(re.fullmatch('[a-f0-9]{40}',revision),'source commit SHA')
    m=jp(folder/'manifest.json');need(m['schema_version']=='2.0.0','unsupported #211 version')
    files=pairs([(f['path'],f) for f in m['files']])
    tables={}
    for t in ['public','plan','attempts','worlds','scores','coverage']:
        name=t+'.jsonl';raw=(folder/name).read_bytes()
        need(len(raw)<=2097152 and len(raw)==files[name]['bytes'] and sha(raw)==files[name]['sha256'],'manifest mismatch '+name)
        tables[t]=jl(folder/name)
    need(all(p['split']=='dev' for p in tables['public']),'only public dev material')
    return {'format':'aiworld/public-view/1','source_sha':revision,'tables':tables}
def atlas():
    text=(SRC/'atlas.md').read_text()
    keys=re.findall(r'^\| (\d\d\.\d) \| (.+?) \| (.+?) \| (.+?) \|$',text,re.M)
    ua=(ROOT/'uk-titles.txt').read_text().strip().replace('\n','|').split('|')
    ids=['%02d.%d'%(i,j) for i in range(1,31) for j in range(1,5)]
    need([r[0] for r in keys]==ids and len(ua)==120,'atlas cardinality')
    rows=[dict(id=i,ru=ru,uk=uk,condition=c,metric=g) for (i,ru,c,g),uk in zip(keys,ua)]
    stories=re.findall(r'^### ОПЫТ (\d\d) · (.+?)\n(.*?)(?=\n### |\n## |\Z)',text,re.S|re.M)
    us=[l.split('|') for l in (ROOT/'uk-stories.txt').read_text().splitlines()]
    need(len(stories)==len(us)==8,'story cardinality')
    return rows,[dict(id=i,ru=ru,body=b.strip(),uk=u,ukbody=s) for (i,ru,b),(u,s) in zip(stories,us)]
def bundle():
    rows,stories=atlas()
    ex=jp(SRC/'230/stats.json')['example'];proto=jp(SRC/'230/protocol.json')
    need(ex['arms']==['q4','rules'] and ex['release_authorized'] is False,'example is not a release')
    ev=jl(SRC/'213/evidence.jsonl');sc=jl(SRC/'213/scores.jsonl')
    need(len(ev)==len(sc)==2 and ev[0]['parent_file_sha256']==ev[1]['parent_file_sha256'] and ev[0]['before']==ev[1]['before'],'unpaired worlds')
    for e,s in zip(ev,sc):
        need(e['world_ref']==s['evidence_ref'] and e['case_id']==s['case_id'],'evidence link')
        for name in ['before','after']:e[name]['digest']=str(e[name]['digest']) # do not round 64-bit IDs in JS
    return {'schemas':{p.stem:jp(p) for p in sorted((SRC/'211/schemas').glob('*.json'))},'atlas':rows,'stories':stories,'methods':proto['methods'],'interval':ex['primary'],'arms':ex['arms'],'guards':ex['guards'],'branches':[{'evidence':e,'score':s} for e,s in zip(ev,sc)],'report':pack(SRC/'211','213b0c311d43d9e4e118c4194d90b493cf4de68e')}
def build():
    d=bundle();s=(ROOT/'shell.html').read_text().replace('@STYLE@',(ROOT/'style.css').read_text()).replace('@DATA@',enc(d).replace('<','\\u003c')).replace('@JS@',(ROOT/'ledger.js').read_text()+'\n'+(ROOT/'app.js').read_text())
    return {'index.html':s,'sample.json':enc(d['report'])+'\n'}
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--check',action='store_true');a.add_argument('--pack',type=Path);a.add_argument('--source-sha');v=a.parse_args()
    try:
        if v.pack:print(enc(pack(v.pack,v.source_sha or '')))
        else:
            for n,s in build().items():
                if v.check:need((ROOT/n).read_bytes()==s.encode(),'stale '+n)
                else:(ROOT/n).write_bytes(s.encode())
    except (KeyError,TypeError,ValueError,OSError) as e:sys.exit('Rejected: '+str(e))
