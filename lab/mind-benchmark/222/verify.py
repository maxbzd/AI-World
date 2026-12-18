"""Independent checksum inventory and one-command public repeat. stdlib/Linux."""
from pathlib import Path
import argparse,hashlib,json,sys,subprocess,time,resource
from inputs import HERE,FILES,PINS,require
def inventory():
    return {p.name:{"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"bytes":p.stat().st_size}
            for p in sorted(HERE.iterdir()) if p.is_file() and p.name!="manifest.json"}
def do(expected,args):
    started=time.monotonic()
    proc=subprocess.run([sys.executable,"-B",*args],cwd=HERE,check=False)
    require(proc.returncode==expected,f"{args}: expected {expected}, got {proc.returncode}")
    print(json.dumps(dict(args=args,code=expected,elapsed_s=round(time.monotonic()-started,4),
                          maxrss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)),flush=True)
def main():
    manifest=json.loads((HERE/"manifest.json").read_bytes())
    require(inventory()==manifest["files"],"unexpected, missing or modified published file")
    do(2,["run.py","negative"])
    do(0,["-m","unittest","-v"])
    do(0,["run.py","check"])
if __name__=="__main__":main()
