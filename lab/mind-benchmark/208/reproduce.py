"""Default offline acceptance. --negative intentionally fails with exit 2."""
from pathlib import Path
import argparse, copy, hashlib, json, platform, resource, subprocess, sys, time
import validate as v
R=v.ROOT
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--negative",action="store_true");a=p.parse_args()
    if a.negative:
        reg=v.load(R/"registry.json")
        f=next(f for f in reg["profiles"][0]["files"] if f["path"].endswith(".safetensors"))
        f["digest"]="1"*64
        try:v.validate_registry(reg,v.load(R/"plan.json"),v.load(R/"hub-witness.json"),v.load(R/"pilot202.json"))
        except v.Invalid as e:print("INVALID synthetic shard:",str(e));return 2
        return 1
    start=time.monotonic()
    man=v.load(R/"manifest.json")
    expect={f["path"]:f for f in man["files"]}
    names={f.name for f in R.iterdir() if f.is_file() and f.name!="manifest.json"}
    if set(expect)!=names:print("manifest file set changed");return 2
    for name,f in expect.items():
        b=(R/name).read_bytes()
        if len(b)!=f["bytes"] or hashlib.sha256(b).hexdigest()!=f["sha256"]:print("manifest mismatch:",name);return 2
    for cmds,expected in [(["reproduce.py","--negative"],2),(["validate.py"],0),(["-m","unittest","-q","test_registry"],0)]:
        proc=subprocess.run([sys.executable,"-B",*cmds],cwd=R)
        if proc.returncode!=expected:return 1
    print(json.dumps({"ok":True,"elapsed_s":round(time.monotonic()-start,3),"child_maxrss_os_units":resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,"os":platform.system(),"python":platform.python_version()}));return 0
if __name__=="__main__":raise SystemExit(main())
