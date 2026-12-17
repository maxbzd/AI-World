"""Mutations run only on copies of this package. A targeted test must turn red."""
import shutil,tempfile,subprocess,sys
from pathlib import Path
here=Path(__file__).resolve().parent
for name,guard,method in [
    ("other-inbox","must(new[who][\"inbox\"]==old[who][\"inbox\"],\"unexpected_delivery\")","Oracle.test_extra_recipient"),
    ("wallet-owner","must(args[\"owner\"]==1,\"not_wallet_owner\")","Structure.test_wallet_owner"),
    ("nonfinite","return value if math.isfinite(value) else fail(token)","Structure.test_overflow_float")]:
    with tempfile.TemporaryDirectory() as d:
        for f in ("trace.py","controls.py","test220.py"):shutil.copyfile(here/f,Path(d)/f)
        path=Path(d)/"trace.py";s=path.read_text();assert s.count(guard)==1
        path.write_text(s.replace(guard,"return value" if name=="nonfinite" else "pass"))
        p=subprocess.run([sys.executable,"-B","-m","unittest","test220."+method],cwd=d,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        if p.returncode!=1 or "FAIL:" not in p.stdout or "failures=1" not in p.stdout:raise SystemExit(f"Unexpected mutant outcome {name}: {p.stdout}")
        print(f"{name}: targeted regression caught mutation")
