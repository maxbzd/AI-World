"""Drive the benchmark with one private local CPU process (no external endpoint)."""
import argparse,hashlib,os,subprocess,time
from pathlib import Path
from urllib.request import build_opener,ProxyHandler
from experiment import collect,StopRedirect
p=argparse.ArgumentParser()
p.add_argument("server",type=Path)
p.add_argument("weights",type=Path)
p.add_argument("exe",type=Path)
p.add_argument("phase",choices=["control","prototype","test","guided"])
p.add_argument("destination",type=Path)
p.add_argument("--lean",action="store_true")
p.add_argument("--mapped",action="store_true",help="mmap weights without repacking")
a=p.parse_args()
if a.mapped and not a.lean:
    p.error("use --mapped together with --lean")
guide=a.phase=="guided"
if guide and not a.mapped:
    p.error("guided needs --lean --mapped")
port,threads=("37418","3") if guide else ("37381","5")
with a.weights.open("rb") as f:
    if hashlib.file_digest(f,"sha256").hexdigest()!="626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d":
        raise SystemExit("Другой SHA-256 весов")
with subprocess.Popen([str(a.server.resolve()),"--offline","--no-webui","--host","127.0.0.1",
                       "--port",port,"-m",str(a.weights.resolve()),"-a","studio-q3","-t",threads,"-tb",threads,
                       "-np","1" if guide else "2","-c","6144" if guide else "12288" if a.lean else "16384","-cram","0" if a.lean else "200","--threads-http","4",*(["-b","256","-ub","128"] if a.lean else []),*(["--no-repack"] if a.mapped else [])],
                      env=dict(os.environ,LD_LIBRARY_PATH=str(a.server.resolve().parent))) as proc:
    try:
        for _ in range(120):
            if proc.poll() is not None:
                raise SystemExit("Модель не запустилась")
            try:
                with build_opener(ProxyHandler({}), StopRedirect()).open(f"http://127.0.0.1:{port}/health",timeout=1) as r:
                    if r.status==200:break
            except OSError:pass
            time.sleep(0.5)
        else:raise SystemExit("Время загрузки истекло")
        if guide:
            from guided import main
            main(a.exe,a.destination,True)
        else:
            collect(a.exe,a.phase,a.destination)
        if proc.poll() is not None:
            raise SystemExit(f"Server exited: {proc.returncode}")
    finally:
        proc.terminate()
