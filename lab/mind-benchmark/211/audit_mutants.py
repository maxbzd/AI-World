"""Three small local controls; isolated temp copies, no network or production state."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import shutil
import sys

ROOT=Path(__file__).resolve().parent
controls=[
    ("seed",'need(p["seed"]==a["seed"],"wrong seed")','pass',"test_mismatched_plan_seed"),
    ("evidence",'s["evidence_ref"]==primary[k]["attempt_id"]','True',"test_scores_must_link_original"),
    ("world-event",'need(set(a["event_refs"])<=events[p["world_id"]],"event absent from assigned world")','pass',"test_foreign_event"),
]
if __name__=="__main__":
    for label,old,new,test in controls:
        with TemporaryDirectory() as d:
            project=Path(d)/"lab";shutil.copytree(ROOT,project)
            path=project/"bench211.py";s=path.read_text()
            if s.count(old)!=1:sys.exit("mutation target changed")
            path.write_text(s.replace(old,new))
            result=subprocess.run([sys.executable,"-B","-m","unittest","test211.FormatTests."+test],cwd=project,capture_output=True)
            if result.returncode!=1 or b"FAIL:" not in result.stderr:sys.exit(f"{label} control failed")
            print(f"{label}: deliberately weakened copy caught by {test} (exit 1)")
