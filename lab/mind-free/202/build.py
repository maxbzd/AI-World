"""Rebuild next to the audited sources. Never fetch, import or execute component code."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
H = lambda b: hashlib.sha256(b).hexdigest()

def build():
    files = {n: (ROOT / n).read_bytes() for n in ("runtime.py", "models.json", "fixtures.json")}
    provenance = {"schema": 1, "brief_base": "7f52067868f66684344427d2b84f7f0b0e8907f9",
                  "inputs_sha256": {n: H(b) for n, b in files.items()},
                  "components": {"203": None, "204": None, "205": None}}
    def cell(kind, name, s):
        result = dict(cell_type=kind, id=name, metadata={}, source=s.splitlines(True))
        if kind == "code":
            result.update(outputs=[], execution_count=None)
        return result
    cells = [
        cell("markdown","intro","# AI World Mind · локальный пилот №202\nПо умолчанию — три вымышленных случая и простое правило; это проверка формата, не качества. Без сети, ключей, установок и обучения. Временный диск может исчезнуть.\n"),
        cell("code","verified-inputs","PROVENANCE = "+repr(provenance)+"\nCASES = "+repr(json.loads(files["fixtures.json"]))+"\nMODELS = "+repr(json.loads(files["models.json"]))+"\n"),
        cell("code","runtime", files["runtime.py"].decode()),
        cell("code","run","run_notebook(CASES, MODELS, PROVENANCE)\n")]
    nb=dict(cells=cells, metadata={"kernelspec":{"display_name":"Python 3","language":"python","name":"python3"},
                "language_info":{"name":"python"}}, nbformat=4,nbformat_minor=5)
    return (json.dumps(nb,ensure_ascii=False,indent=1)+"\n").encode()

if __name__ == "__main__":
    p=argparse.ArgumentParser(); p.add_argument("--check",action="store_true"); a=p.parse_args()
    path=ROOT/"AI-World-Mind.ipynb"
    b=build()
    if a.check:
        if not path.exists() or path.read_bytes()!=b: raise SystemExit("notebook differs")
    else: path.write_bytes(b)
    print(H(b))
