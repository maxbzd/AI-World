"""Manifest generation avoids self-hash. Verification takes independent file bytes."""
import sys
from balance import *
def manifest():
    figs=[]
    for p in sorted(ROOT.iterdir()):
        if p.is_file() and p.name!='manifest.json':
            b=p.read_bytes();figs.append(dict(path=p.name,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b)))
    return dict(schema_version="2.0.0",producer="AI World №224",created_at="2026-12-18T10:05:00+00:00",inputs=[dict(source="game and brief",sha=BASE),dict(source="211 contract validator",sha="213b0c311d43d9e4e118c4194d90b493cf4de68e")]+[dict(source="GitHub maxbzd/AI-World #"+n,sha=p['ref']) for n,p in load(ROOT/'pins.json').items()],files=figs,stage="open research: primary eight paired reproductions plus one separate exploratory annual core intervention",limits="local CPU; 8 × 100 × 30-day worlds × two arms; 1 × 12 × 365-day world × three arms; remote jobs, payments and model calls: zero",environment="core",command="See README.md for verification, setup, clean replay and negative control.",scope="Direct evidence from pinned mock-rule core and local dossiers; dependency cases and analytic fixtures labelled separately.",blockers=["Absent all-day time/care records, natural preference and connectivity labels, unmet service need, district rental stock and transit mode.","No independent blinded human study, closed final/model or Windows/game release.","Upstream 218 fee, repeated transfer and one-minor-unit conservation failures remain visible."])
if __name__=='__main__':
    if sys.argv[1:]==['write']:(ROOT/'manifest.json').write_bytes(json.dumps(manifest(),sort_keys=True,ensure_ascii=False,indent=2).encode()+b'\n')
    elif sys.argv[1:]==['check']:
        need(manifest()==load(ROOT/'manifest.json'),'manifest/working bytes mismatch');print('manifest verified')
    else:sys.exit('write | check')

