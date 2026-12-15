"""One command for offline lab checks + R6 without any model or downloaded weights."""
from argparse import ArgumentParser
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

from experiment import ROOT, HERE
from replay import DATA, PHASES, records, lines, self_test, report, summarize
from pairs import review
from latency import summary as latencies

def passive():
    self_test()
    manifest=json.loads((DATA/"hashes.json").read_text(encoding="utf8"))
    files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.iterdir()
           if p.is_file() and p.name!="hashes.json"}
    assert files==manifest,"Изменились исходные данные"
    latencies(lines(DATA/"latency.jsonl"))
    guided=lines(DATA/"guided.jsonl")
    verdicts=lines(DATA/"guided.replay")
    assert sorted((r["id"],r["arm"]) for r in guided)==[
        (f"Q{i:02}",a) for i in range(1,5) for a in "CG"]
    for arm in "CG":
        complete=summarize([r for r in guided if r["arm"]==arm],
                           [v for v in verdicts if v["arm"]==arm])
        assert complete["total"]==complete["calls"]==4
        print("guided",arm,complete)
    groups=[(k,records(k),lines(DATA/(k+".replay"))) for k in PHASES]
    recalculated=report(groups)
    assert recalculated==json.loads((DATA/"summary.json").read_text(encoding="utf8"))
    assert review(DATA)==json.loads((DATA/"repetition.json").read_text(encoding="utf8"))
    print("Offline:",sum(len(g[1]) for g in groups),"rows (including 2 rows in an interrupted partial run) +",len(guided),"guided assessments; hashes, order, scores, duplicates",flush=True)
    for k,v in recalculated.items():
        if "-map." in k:
            print(k,v["outcomes"],"local",v["local"],"received",v["received"],flush=True)

def run(*cmd):
    subprocess.run([str(x) for x in cmd],cwd=ROOT,check=True)

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Не отключайте проверки Python (-O)")
    parser=ArgumentParser()
    parser.add_argument("--exe",type=Path)
    parser.add_argument("--quick",action="store_true",help="Recount only, without Rust or a browser")
    parser.add_argument("--no-browser",action="store_true")
    a=parser.parse_args()
    passive()
    if not a.quick:
        if a.exe:
            exe=a.exe.resolve()
        else:
            run("cargo","test","--locked","-p","aiworld-app","studio_model")
            run("cargo","build","--locked","-p","aiworld-app")
            target=json.loads(subprocess.check_output(["cargo","metadata","--no-deps","--format-version=1","--locked"],cwd=ROOT))["target_directory"]
            exe=Path(target)/"debug"/("AIWorld.exe" if os.name=="nt" else "AIWorld")
        run(sys.executable,"-B",HERE/"replay.py",exe)
        run(sys.executable,"-B",HERE/"guided.py",exe,DATA)
        if not a.no_browser:
            run(sys.executable,"-B",HERE/"browser.py",exe)
            run(sys.executable,"-B",HERE/"real_preview.py",exe)
        print("R6: воспроизведение совпало; внешних генераций не было")
