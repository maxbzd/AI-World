import sys,json,hashlib
from pathlib import Path
from jobs import BASE,FMT
root=Path(__file__).resolve().parent
def file_rows():
    rows=[]
    for p in sorted(root.iterdir()):
        if p.name!='manifest.json' and p.is_file():
            b=p.read_bytes();rows.append(dict(path=p.name,bytes=len(b),sha256=hashlib.sha256(b).hexdigest()))
    return rows
def make():
    return dict(schema_version="2.0.0",producer="AI World benchmark 217",created_at="2026-12-18T00:52:00+02:00",inputs=[dict(source="maxbzd/AI-World: brief, core, pack and embedded data",sha=BASE),dict(source="maxbzd/AI-World: 211 schema and validator",sha=FMT)],files=file_rows(),stage="open development lab, seeded real core, no external or model run",limits="1 seed; 11 synthetic residents; 36 branches plus controls; 32-day follow-up; no paid, GPU or remote runs",environment="core",command="bash verify.sh REPO NEW_DIR",scope="career controls and observed effects only; not a preregistered hidden final or laboratory labour-market estimates",blockers=["No neural or closed trials, OS/desktop integration, dated shift ledger, real subscription cancellation, remix licence or royalties.","A scripted market with two workers does not establish the endogenous emergence of a job."])
if __name__=='__main__':
    if sys.argv[1:] == ['write']:
        (root/'manifest.json').write_text(json.dumps(make(),ensure_ascii=False,sort_keys=True,indent=2)+'\n',encoding="utf-8")
    elif sys.argv[1:]==['check']:
        if make()!=json.loads((root/'manifest.json').read_text()):raise SystemExit('file list, hash or manifest differs')
        print('manifest: all payload hashes and sizes match')
    else:raise SystemExit('use check or write')

