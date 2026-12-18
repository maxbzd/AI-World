"""Real CPU collector for one OPEN preregistration; no external inference and no GPU."""
import argparse
import contextlib
import hashlib
import http.client
import importlib.util
import json
import os
import secrets
import re
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
REG = "267aebb08a01544d592f6bd37d5b3a1487ead2ecf8e606141c33b94bb606270e"
BENCH = "47ec5729d8dce7f66eeb310dc11d4530488146bdae8dd386675dfb06d6b34bbf"
SERVER = "6945e52d64d6efd1290d28e37761dac3fd474ff1ce38ebda6ba3e5f34e4e9a70"
WEIGHT = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
MODEL = "aiworld-qwen25-05b-q4km"
TEMPLATE = "<|im_start|>system\n{instruction}<|im_end|>\n<|im_start|>user\n{visible_json}<|im_end|>\n<|im_start|>assistant\n"

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def filehash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()

def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def write(path, data):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())

def protocol(directory):
    source = Path(directory) / "bench.py"
    need(filehash(source) == BENCH, "wrong #205 helper")
    spec = importlib.util.spec_from_file_location("bench205", source)
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    s = b.reopen(ROOT / "registration.json", REG)
    need(sha(TEMPLATE.encode()) == s["arms"]["q05"]["template_sha256"], "template drift")
    need(WEIGHT == s["arms"]["q05"]["revision"], "weight registration drift")
    return b, s

def request(endpoint, method, route, data=None, timeout=60):
    # Numeric loopback only, no proxy, redirects or externally supplied URL.
    port, nonce = endpoint
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)) as conn:
        conn.request(method, route, data, {"Content-Type":"application/json","Authorization":"Bearer "+nonce})
        response = conn.getresponse()
        body = response.read(524289)
        need(len(body) <= 524288, "oversize response")
        return response.status, body

def body_for(b, s, c):
    wire = b.make_wire(s["arms"]["q05"], c)["body"]
    return {"prompt": TEMPLATE.format(instruction=wire["instruction"], visible_json=wire["visible_json"]),
            "n_predict": wire["token_limit"], "temperature": 0, "seed": 234,
            "cache_prompt": False, "stream": False, "stop": ["<|im_end|>"]}

def unpack(b, data, body):
    d = b.parse(data)
    need(isinstance(d, dict) and isinstance(d.get("model"),str) and re.fullmatch(re.escape(MODEL)+r"-[0-9a-f]{24}",d["model"]) and d.get("stop") is True, "wrong/missing model or unfinished response")
    need(d.get("stop_type") in ("eos", "word", "limit"), "unknown stop type")
    need(type(d.get("tokens_predicted")) is int and 0 < d["tokens_predicted"] <= body["n_predict"], "invalid completion count")
    need(d.get("truncated") is False and b.string(d.get("content")), "truncated prompt or empty text")
    # Fixed b7300 echoes the unclipped original ChatML envelope.
    need(d.get("prompt") == body["prompt"], "prompt echo mismatch")
    settings=d.get("generation_settings")
    need(isinstance(settings,dict) and settings.get("seed")==body["seed"] and settings.get("temperature")==body["temperature"] and
         settings.get("stop")==body["stop"] and settings.get("n_predict")==body["n_predict"] and settings.get("lora")==[] and
         settings.get("stream") is False, "different decoder or adapter")
    return d["content"]

@contextlib.contextmanager
def engine(binpath, weights):
    server = Path(binpath).resolve()
    lock=json.loads((ROOT/"runtime-lock.json").read_bytes())
    need(server.name=="llama-server" and filehash(server) == SERVER and lock[server.name] == SERVER, "wrong llama.cpp build")
    actual={p.name for p in server.parent.glob("lib*.so*")}|{server.name}
    need(actual==set(lock) and all(filehash(server.parent/name)==digest for name,digest in lock.items()),"runtime library drift")
    weights = Path(weights).resolve()
    need(weights.stat().st_size == 491400032 and filehash(weights) == WEIGHT, "wrong Qwen2.5 weights")
    # The trusted release's CPU backend and shared libraries must travel together; only numeric loopback.
    with tempfile.TemporaryDirectory(prefix="aw-mind-cpu-") as d:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reserve:
            reserve.bind(("127.0.0.1",0))
            port=reserve.getsockname()[1]
        nonce=secrets.token_hex(24)
        sock=(port,nonce)
        # Unique alias proves that the ready socket belongs to THIS server, not an old job on a recycled port.
        instance_alias=MODEL+"-"+secrets.token_hex(12)
        cmd = [str(server), "--offline", "--no-webui", "--no-warmup", "-ngl", "0", "-t", "2",
               "-tb", "2", "-np", "1", "-c", "2048", "-m", str(weights), "--host", "127.0.0.1", "--port", str(port), "--threads-http", "1", "--api-key", nonce, "-a", instance_alias]
        env = {"PATH":"/usr/bin:/bin", "HOME": d, "LD_LIBRARY_PATH": str(server.parent),
               "CUDA_VISIBLE_DEVICES":"", "HIP_VISIBLE_DEVICES":"", "LANG":"C.UTF-8"}
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, cwd=d, env=env)
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if p.poll() is not None:
                    raise RuntimeError("CPU server exited on startup")
                try:
                    status, data = request(sock,"GET","/v1/models",timeout=1)
                    if status == 200 and instance_alias in [x["id"] for x in json.loads(data)["data"]]:
                        break
                except OSError:
                    pass
                time.sleep(.1)
            else:
                raise RuntimeError("no ready pinned CPU process")
            yield sock
        finally:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()

def attempt(b, s, c, a, status, text=None):
    return dict(registration_sha256=REG, case=c["id"], arm=a, run=s["run"],
                arm_sha256=b.h(s["arms"][a]), visible_sha256=b.h(b.view(c)),
                kind="primary", status=status, text=text)

def capture(b, s, out, sock):
    for c in s["cases"]:
        cid = c["id"]
        body = body_for(b, s, c)
        encoded = b.raw(body)
        # Published even if crash: marked dispatch intent, never silently retried.
        write(out/(cid+".request"), encoded)
        start=utc(); then=time.monotonic()
        meta={"registration_sha256":REG,"case":cid,"request_sha256":sha(encoded),"start_utc":start}
        try:
            status, result = request(sock, "POST", "/completion", encoded)
            write(out/(cid+".response"), result)
            meta.update(http=status, response_sha256=sha(result), outcome="http")
        except (OSError, http.client.HTTPException, ValueError) as e:
            meta.update(outcome="timeout" if isinstance(e, TimeoutError) else "error", error_class=type(e).__name__)
        meta.update(elapsed_ms=round((time.monotonic()-then)*1000,2), end_utc=utc())
        write(out/(cid+".receipt"), b.raw(meta))

def replay(b,s,out):
    run=b.parse((out/"run.json").read_bytes())
    need(run == {"registration":REG,"mode":"real_cpu","weight_sha256":WEIGHT,"server_sha256":SERVER}, "run header mismatch")
    rows=[]; originals=0; completions=0; failed=0; aliases=set()
    known={"run.json","attempts.json","report.json"}
    for c in s["cases"]:
        cid=c["id"]
        req,res,meta=(out/(cid+"."+x) for x in ("request","response","receipt"))
        known.update([req.name,res.name,meta.name])
        rows.append(attempt(b,s,c,"rules","primary_text",b.controls(b.raw(b.view(c)))))
        st="not_sent"; txt=None
        if req.exists():
            need(req.read_bytes()==b.raw(body_for(b,s,c)), "request not registered")
            st="error"  # dispatched or unknown after interruption, never reissue
        need(req.exists() or not (res.exists() or meta.exists()), "orphan evidence")
        if meta.exists():
            d=b.parse(meta.read_bytes())
            need(d["registration_sha256"]==REG and d["case"]==cid and d["request_sha256"]==filehash(req), "receipt binding")
            need(d["outcome"] in ("http","timeout","error"), "bad outcome")
            if d["outcome"]=="http":
                need(type(d["http"]) is int and res.is_file() and d["response_sha256"]==filehash(res), "response binding")
                originals+=1
                if d["http"]==200:
                    try:
                        txt=unpack(b,res.read_bytes(),body_for(b,s,c)); aliases.add(b.parse(res.read_bytes())["model"]); st="primary_text"; completions+=1
                    except (KeyError, TypeError, ValueError, UnicodeError):
                        st="invalid"
            else:
                need(not res.exists(), "response on transport error")
                st=d["outcome"]
        failed+=int(st in {"invalid","timeout","error"})
        rows.append(attempt(b,s,c,"q05",st,txt))
    need(not set(p.name for p in out.iterdir()).difference(known), "unexpected evidence file")
    need(len(aliases)<=1,"mixed process aliases")
    report=b.report(s,rows,[])
    report["collection"]={"model_http_originals": originals, "accepted_model_texts":completions,
                          "failed_or_incomplete": failed,"quality_votes":0,"game_events":0,
                          "external_model_requests":0,"gpu_jobs":0,"usd":0}
    return rows,report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["collect","replay"])
    p.add_argument("bench",type=Path)
    p.add_argument("evidence",type=Path)
    p.add_argument("--server",type=Path)
    p.add_argument("--weight",type=Path)
    p.add_argument("--sealed",action="store_true",help="check evidence bytes against the archived original publication")
    a=p.parse_args()
    b,s=protocol(a.bench); out=a.evidence
    if a.mode=="collect":
        if not a.server or not a.weight: p.error("two verified local artifacts required")
        need(not out.exists(), "refuse reuse: replay existing evidence, do not retry")
        with engine(a.server,a.weight) as sock:
            out.mkdir(mode=0o700)
            write(out/"run.json",b.raw({"registration":REG,"mode":"real_cpu","weight_sha256":WEIGHT,"server_sha256":SERVER}))
            capture(b,s,out,sock)
    if a.sealed:
        seal=(ROOT/"original-seal.json").read_bytes()
        need(sha(seal)=="9d8e76dd48b9a9bcedd12a3b6fc610d7e1a6ebf76afc7520126adc1dc887e83b","changed original seal")
        m=b.parse(seal)
        for name,h in m.items():
            need(filehash(out/name)==h,"original evidence seal mismatch: "+name)
    rows,report=replay(b,s,out)
    for name,value in (("attempts.json",rows),("report.json",report)):
        data=b.raw(value)+b"\n"
        if a.mode=="collect": write(out/name,data)
        elif (out/name).exists(): need((out/name).read_bytes()==data, name+" differs from replay")
    print(json.dumps(report["flow"],ensure_ascii=False),report["collection"])

if __name__=="__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        raise SystemExit(str(exc))
