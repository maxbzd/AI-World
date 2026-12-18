import hashlib,json
from pathlib import Path
from native import PINS,BASE
from world import dump
p=Path(__file__).resolve().parent
p.joinpath("manifest.json").write_text(dump(dict(schema_version="2.0.0",producer="AI World #219",created_at="2026-12-18T09:52:00Z",inputs=[dict(source="ai/mind-benchmark-v2",sha=BASE)]+[dict(source="AI World #"+k,sha=v) for k,v in PINS.items()],files=[dict(path=f.name,bytes=len(f.read_bytes()),sha256=hashlib.sha256(f.read_bytes()).hexdigest()) for f in sorted(p.iterdir()) if f.is_file() and f.name!="manifest.json"],stage="open verification and pinned replay",limits="One Cargo job; local CPU and sqlite only; zero spend, providers, models or cloud runs",environment="lab",command="python3 -B report.py verify",scope="20 atlas rows / 36 annual criteria; bounds differ by row, no shared joined game",blockers=["Fresh aiworld-core compile received SIGKILL; no fresh #81/#104/#112 run","No integrated game build, #153 migration, hidden evaluation, human ratings or organic 30-day cohort."]))+"\n")

