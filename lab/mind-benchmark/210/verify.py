"""Offline verification from an isolated checkout. No SDK required."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

def main():
    root=Path(__file__).resolve().parent
    manifest=json.loads((root/"manifest.json").read_text())
    for name,expected in manifest["files"].items():
        actual=hashlib.sha256((root/name).read_bytes()).hexdigest()
        if actual!=expected: raise ValueError("hash mismatch: "+name)
    start=time.monotonic()
    subprocess.run([sys.executable,"-B","-m","unittest","-q"],cwd=root,check=True)
    exe=[sys.executable,"-B",str(root/"journal210.py")]
    with tempfile.TemporaryDirectory() as tmp:
        state=Path(tmp)/"job"
        def run(action,rc,*args):
            p=subprocess.run([*exe,action,str(state),*args],capture_output=True)
            if p.returncode!=rc: raise ValueError((rc,p.returncode,p.stdout,p.stderr))
            return p.stdout
        run("live",2)
        if state.exists(): raise ValueError("live mode created state")
        run("step",0,"--fault","lost-after")
        run("step",0,"--now","1001")
        raw=run("step",0,"--now","1002")
        expected=json.loads((root/"offline-receipt.json").read_bytes())
        if json.loads(raw)["receipt"]!=expected: raise ValueError("receipt not reproduced")
        if json.loads(run("show",0))["receipt"]!=expected: raise ValueError("reopen")
    print(f"{len(manifest['files'])} SHA-256 OK, receipt reproduced, elapsed={time.monotonic()-start:.3f}s")
if __name__=="__main__": main()
