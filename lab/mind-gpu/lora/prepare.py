"""Local-only CLI. Plan never imports torch. Train is offline, permit-gated, supervised."""
import argparse
import fcntl
import multiprocessing as mp
import os
import shutil
import sys
import time
from pathlib import Path

from contract import (CAP_OUTPUT, GIB, HERE, canon, loadjson, need, permit, recipe,
                      save, verify_data, verify_snapshot)


def memory_available():
    d={line.split(":")[0]:line.split(":")[1].strip().split()[0] for line in Path("/proc/meminfo").read_text().splitlines()}
    available=int(d["MemAvailable"])*1024
    for peak, usage in [("/sys/fs/cgroup/memory.max","/sys/fs/cgroup/memory.current"),
                        ("/sys/fs/cgroup/memory/memory.limit_in_bytes","/sys/fs/cgroup/memory/memory.usage_in_bytes")]:
        if Path(peak).is_file() and Path(usage).is_file():
            m=Path(peak).read_text().strip()
            if m!="max":
                available=min(available,int(m)-int(Path(usage).read_text()))
    return available


def footprint(directory):
    size=0
    for p in directory.rglob("*"):
        need(not p.is_symlink(), "linked output")
        if p.is_file(): size+=p.stat().st_size
    return size


def footprint_ok(directory):
    need(footprint(directory)<CAP_OUTPUT and shutil.disk_usage(directory).free>=GIB,
         "private output disk budget")


def child(a, plan, deadline):
    try:
        import worker
        worker.run(a, plan, deadline)
    except Exception as exc:
        print("worker refused: "+str(exc), file=sys.stderr, flush=True)
        raise SystemExit(2)


def execute(a, plan, profile):
    need(a.snapshot and a.out and a.permit, "training needs local snapshot, private out, and independently granted permit")
    if a.resume:
        need(a.out.is_dir() and not a.out.is_symlink() and a.out.stat().st_uid==os.getuid()
             and not a.out.stat().st_mode&0o077,"resume requires an existing private run directory")
    authority=loadjson(a.permit)
    old=loadjson(a.out/"intent.json") if a.resume else None
    reservation=permit(plan,authority,intent=old)
    from code_proof import verify as verify_code
    need(a.code_proof, "missing independent Git source proof")
    verify_code(loadjson(a.code_proof,4*1024**2),plan["code_sha"])
    need(not a.out.is_symlink() and a.out.parent.is_dir(), "private output parent required")
    source=a.snapshot.resolve()
    output=a.out.resolve()
    need(all(output!=p and p not in output.parents and output not in p.parents
             for p in (source,a.data.resolve(),HERE.resolve())), "output overlaps immutable input")
    # Verify small preconditions before expensive shard reads. No implicit downloads, even after refusal.
    need(memory_available() >= profile["host_ram_gib"]*GIB, "available host/cgroup memory below profile")
    need(shutil.disk_usage(a.out.parent).free >= 2*GIB, "need 2 GiB free workspace after staging weights")
    need(source.is_dir() and not a.snapshot.is_symlink(), "missing local curated snapshot")
    if not a.resume: a.out.mkdir(mode=0o700)
    need(a.out.is_dir() and a.out.stat().st_uid==os.getuid() and not a.out.stat().st_mode&0o077, "non-private output")
    lockfile=a.out/".lock"
    need(not lockfile.is_symlink(), "linked lock")
    with lockfile.open("a+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        intent=a.out/"intent.json"
        complete=a.out/"export"/"artifact_manifest.json"
        need(not complete.exists(), "already completed; do not repeat")
        if a.resume:
            need(loadjson(intent)==old,"intent changed before lock")
            reservation=permit(plan,authority,intent=old)
        else:
            # Reserve once before launch. Allocation delay never extends the original permit.
            save(intent,reservation)
        deadline=reservation["deadline_unix"]
        need(deadline>time.time(), "original wall budget exhausted")
        # Monotonic deadline prevents extending this invocation on a wall-clock adjustment.
        stop=time.monotonic()+min(deadline-time.time(),plan["seconds"])
        proc=mp.get_context("spawn").Process(target=child,args=(a, plan, deadline))
        proc.start()
        try:
            while True:
                proc.join(timeout=0.2)
                if not proc.is_alive(): break
                need(time.time()<deadline and time.monotonic()<stop,"wall limit")
                footprint_ok(a.out)
                need(memory_available() >= GIB,"less than 1 GiB host reserve")
                try:
                    rss = next(int(v.split()[1])*1024 for v in Path(f"/proc/{proc.pid}/status").read_text().splitlines() if v.startswith("VmRSS:"))
                    need(rss <= profile["host_ram_gib"]*GIB, "worker RSS cap")
                except (FileNotFoundError,StopIteration):
                    pass  # exiting child
        finally:
            if proc.is_alive():
                proc.kill()
            proc.join(5)
        need(proc.exitcode==0 and complete.is_file(), "GPU worker did not complete; no valid export")
        return {"status":"completed_local","artifact":str(complete),"run_id":plan["run_id"]}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["plan","train"])
    p.add_argument("--size",choices=["0.5B","1.5B","4B"],required=True)
    p.add_argument("--mode",choices=["lora","qlora"],required=True)
    p.add_argument("--data",type=Path,required=True)
    p.add_argument("--code-sha",required=True)
    p.add_argument("--steps",type=int,default=4)
    p.add_argument("--seconds",type=int,default=1800)
    p.add_argument("--validation-n",type=int,default=8)
    p.add_argument("--snapshot",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--permit",type=Path)
    p.add_argument("--code-proof",type=Path)
    p.add_argument("--resume",action="store_true")
    a=p.parse_args(argv)
    try:
        data, hashes=verify_data(a.data)
        plan=recipe(a.size,a.mode,a.steps,a.seconds,a.validation_n,a.code_sha,data,hashes)
        del data
        profile=loadjson(HERE/"profiles.json")[a.size]
        if a.command=="plan":
            print(canon(dict(status="preparation_only", plan=plan, resource_estimates={
                "snapshot_bytes":sum(d["size"] for d in profile["files"].values()),
                "host_ram_gib":profile["host_ram_gib"],"vram_gib":profile["vram_gib"][a.mode],
                "workspace_free_gib_after_staging":2, "max_output_bytes":CAP_OUTPUT,
                "gpu_hours_ceiling_if_approved":a.seconds/3600, "currently_authorized_gpu_hours":0})))
        else:
            print(canon(execute(a,plan,profile)))
        return 0
    except (ValueError, TypeError, RuntimeError, KeyError, OSError, ImportError) as exc:
        print("refused: "+str(exc),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
