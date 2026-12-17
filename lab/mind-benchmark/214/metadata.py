"""Package evidence; does not invoke model/engine. Run inside the 214 directory."""
import hashlib,json,sys
from pathlib import Path
from corpus import PAIRS
from verify import BASE,CONTRACT
from oracle import encode
root=Path(__file__).resolve().parent
limits=[
'No measured choices; independent appropriate-outcome labels needed.',
'No neural responses elicited; imputation rate not measured.',
'Rename control authored, no matched model outputs or multi-day attribution.',
'No preceding three-year journal or sustained behavior observed.',
'No matched seven-day night-shift/holiday observations.',
'No restricted/recovered game trace.',
'No stock/time/cost journal with order identities.',
'No paired app/no-app rest-minute trace.',
'No blind listeners/speaker choices, no recognition score.',
'No independent day-1/day-30 emotion judgments.',
'RU/UK and mixed cases supplied; no independent meaning/confidence rating.',
'No linked confirmation, cancellation and fulfillment game events.',
'Two adult fixture-created cards and incompatible teen block; full semantic fidelity or model attribution not established.',
'Five bystanders and source unchanged. Field, schedule and pay effects seen; available actions/causation not exhaustively measured.',
'WebM capture and injected language corrections checked, not ASR or acoustic noise recognition.',
'Base unkeyed raw /api/god double-applies after reopen, not the fixed #196/#201 flow. Thirty-one-day branches are observational.']
rows=[]
for (item,*_),lim in zip(PAIRS,limits):
    func=item.startswith('26.')
    rows.append(dict(check_id=item,scope='desktop' if func else 'lab',build_sha=BASE,state=('fail' if item=='26.4' else 'inconclusive') if func else 'unrun',command='python3 probe.py GAME EXE OUT' if func else 'python3 -m unittest test214',evidence_ref=('evidence.jsonl' if func else 'families.jsonl#'+item),owner='214',limitation=lim))
(root/'coverage.jsonl').write_text(''.join(encode(r)+'\n' for r in rows))
files=[]
for f in sorted(root.iterdir()):
    if f.is_file() and f.name!='manifest.json':
        b=f.read_bytes();files.append(dict(path=f.name,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b)))
man=dict(schema_version='2.0.0',created_at='2026-12-18T00:52:00+02:00',producer='AI World agent 214',inputs=[dict(source='game, desktop and brief',sha=BASE),dict(source='211 contract',sha=CONTRACT)],files=files,stage='open development',limits='two language series, 5+1 residents, 6 x 31 days, local only, no private data, no cost or external model calls',environment='desktop',command='python3 verify.py evidence.jsonl --manifest .; see README.md for live replay',scope='fixture author and ASR; actual unmodified Linux Desktop and Chromium plus typed trace metrics',blockers=['No true ASR, remote model, blind raters, Windows or closed final.','Unkeyed retry fails on base only; no assertion about a newer client with operation IDs.','Longitudinal personality and independent outcome judgments unrun.'])
(root/'manifest.json').write_text(json.dumps(man,ensure_ascii=False,indent=2)+'\n')

