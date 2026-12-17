"""Rebuild the package manifest without hashing itself."""
import hashlib,json
from pathlib import Path
d=Path(__file__).resolve().parent
names=sorted(p for p in d.iterdir() if p.is_file() and p.name!="manifest.json")
m=dict(schema_version="2.0.0",producer="AI World bench 220",created_at="2026-12-17T22:49:00+00:00",inputs=[
    dict(source="maxbzd/AI-World:core and briefs",sha="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"),
    dict(source="maxbzd/AI-World:bench-211",sha="213b0c311d43d9e4e118c4194d90b493cf4de68e")],
    files=[dict(path=p.name,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size) for p in names],stage="isolated core functional replay",
    limits="Zero remote jobs or payments; synthetic SQLite only; bounded DAG 32 nodes and 8 dependencies/node.",environment="core",
    command="bash verify.sh REPO NEW_DIR",scope="Typed action composition, consent, reopened event/state evidence; not a model quality comparison.",
    blockers=["Real models, full Desktop and Windows untested; no long-horizon or intergenerational outcomes."])
print(json.dumps(m,ensure_ascii=False,indent=2))
