import datetime,hashlib,json
from pathlib import Path
from run import BASE,SCHEMA,enc,need
P=Path(__file__).resolve().parent
def files():
    return [{'path':str(f.relative_to(P)),'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'bytes':f.stat().st_size}
            for f in sorted(P.rglob('*')) if f.is_file() and f.name!='manifest.json' and '__pycache__' not in f.parts]
if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--check']:
        need(files()==json.loads((P/'manifest.json').read_bytes())['files'],'file digest/size mismatch')
    else:
        (P/'manifest.json').write_bytes(enc({'schema_version':'2.0.0','producer':'223','created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
            'inputs':[{'source':'ai/mind-benchmark-v2 game and brief', 'sha':BASE},{'source':'bench-211 schemas', 'sha':SCHEMA}],'files':files(),'stage':'isolated CPU core/browser reproduction',
            'limits':'8 fixed 100-person worlds x 30 days; first closure +7d; 120s per call, 900s checked between worlds, >950 MiB headroom; zero provider quota',
            'environment':'core','command':'python3 -B tests.py -v && python3 -B audit.py evidence; see README for isolated build and fresh world/browser runs',
            'scope':'Recorded deterministic decisions and real game events, no inference or recommendation','blockers':['no live model distribution or Windows','unsupported atlas mechanics explicitly listed in coverage.jsonl']})+b'\n')
