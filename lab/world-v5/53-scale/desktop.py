"""One local, throw-away Desktop self-test. No packages, telemetry or existing saves."""
import argparse
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def limits():
    import resource
    MIB = 1 << 20
    for param, bound in ((resource.RLIMIT_AS, 1536 * MIB),
                         (resource.RLIMIT_FSIZE, 384 * MIB),
                         (resource.RLIMIT_CORE, 0)):
        _, hard = resource.getrlimit(param)
        resource.setrlimit(param, (bound if hard == resource.RLIM_INFINITY else min(hard, bound), hard))


def repo_resources(script, exe):
    # A standalone copy can be in a shallow folder (e.g. C:\Games).
    if (exe.parent / "providers.toml").exists() or len(script.parents) <= 3:
        return None
    root = script.parents[3]
    if script.parent == root / "lab/world-v5/53-scale" and (root / "providers.toml").exists():
        return root
    return None


@contextmanager
def session(exe, data):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("AIWORLD_")}
    env.update(TOKIO_WORKER_THREADS="2", HTTPS_PROXY="http://127.0.0.1:1",
               NO_PROXY="127.0.0.1,localhost")
    root = repo_resources(Path(__file__).resolve(), exe)
    if root is not None:
        env["AIWORLD_HOME"] = str(root)
    cmd = [exe, "--port", str(port), "--data", data, "--session-settings", "--no-browser"]
    proc = subprocess.Popen(cmd, env=env, cwd=data, stdout=subprocess.DEVNULL,
                            preexec_fn=limits if sys.platform.startswith("linux") else None)

    def call(path, body=None, *, reject=None):
        check(proc.poll() is None, "Desktop exited")
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
        try:
            payload = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
            conn.request("GET" if payload is None else "POST", path, payload,
                         {"Content-Type": "application/json", "X-AIWorld": "1"})
            response = conn.getresponse()
            raw = response.read()
            if reject is not None:
                check(response.status == 400 and reject in raw, (path, response.status, raw[:120]))
                return
            check(response.status == 200, (path, response.status, raw[:120]))
            return json.loads(raw)
        finally:
            conn.close()

    try:
        for _ in range(200):
            try:
                check(call("/app/api/ping")["pid"] == proc.pid, "wrong listener")
                break
            except OSError:
                time.sleep(.05)
        else:
            raise TimeoutError("Desktop did not start")
        state = call("/app/api/state")
        check(Path(state["data_dir"]).resolve() == data, "wrong data directory")
        check(state["session_settings"] and state["keys"] == 0 and not state["check_updates"],
              "need isolated settings without keys or update checks")
        call("/app/api/settings", dict(mode="mock", check_updates=False, parallel=0))
        check(call("/app/api/state")["mode"] == "mock", "offline mode not active")

        def peak_rss():
            if sys.platform.startswith("linux"):
                lines = Path(f"/proc/{proc.pid}/status").read_text().splitlines()
                return int(next(s.split()[1] for s in lines if s.startswith("VmHWM:")))

        call.peak_rss = peak_rss
        yield call, f"http://127.0.0.1:{port}"
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=15)


def elapsed(start):
    return (time.perf_counter_ns() - start) // 1000


def create_world(call, people, seed=53001):
    path = "/app/api/worlds"
    check(call(path)["max_founders"] == 1000, "not the R6 cap")
    for n in (1001, 3000):
        call(path, dict(studio=True, residents=n), reject=b"1000")
    check(call(path)["worlds"] == [], "rejected request created a world")
    t = time.perf_counter_ns()
    info = call(path, dict(name="Scale 53", seed=seed, residents=people, studio=True))
    check(info["opened"], "could not open")
    wid = info["id"]
    studio = f"/app/api/studio/{wid}/"
    for _ in range((people + 99) // 100):
        roster = call(studio + "prepare", {"offline": True})
    check(len(roster["people"]) == people, "missing founders")
    call(studio + "start", dict(people=roster["people"], revision=roster["revision"], photos={}))
    return wid, elapsed(t)


def exercise(exe, people, days, browser=False):
    with TemporaryDirectory(prefix="scale53-") as tmp:
        data = Path(tmp).resolve()
        check(shutil.disk_usage(data).free > 512 << 20, "need >512 MiB free temporary space")
        with session(exe, data) as (call, base):
            wid, create = create_world(call, people)
            path = "/app/api/worlds"
            t = time.perf_counter_ns()
            call("/api/run", {"days": days})
            run = elapsed(t)
            before = call("/api/world")
            files = sum(f.stat().st_size for f in data.rglob("*") if f.is_file())
            check(files < 512 << 20, "desktop disk budget")
            hwm = call.peak_rss()
            check(before["now_minutes"] == days * 1440 and len(before["residents"]) >= people,
                  "incomplete run")
        with session(exe, data) as (call, base):
            t = time.perf_counter_ns()
            call(f"{path}/{wid}/open", {})
            after = call("/api/world")
            opened = elapsed(t)
            check(all(before[k] == after[k] for k in ("digest", "now_minutes", "residents")),
                  "save/restart mismatch")
            probes = []
            for i in range(20):
                who = 1 + i * (people - 1) // 19
                t = time.perf_counter_ns()
                person = call(f"/api/resident/{who}")
                probes.append(elapsed(t))
                check(person["id"] == who and person["biography"], "incomplete dossier")
            row = dict(people=people, days=days, create_us=create, run_us=run,
                       reopen_with_snapshot_us=opened, digest=before["digest"], dossier_us=probes,
                       live_kib=hwm, reopen_kib=call.peak_rss(), data_bytes=files)
            if browser:
                from browser import check_ui
                row.update(check_ui(base, after["residents"]))
        return row


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("exe", type=Path)
    cli.add_argument("--people", type=int, choices=[150, 151, 500, 1000], default=150)
    cli.add_argument("--days", type=int, choices=[1, 7, 31], default=7)
    cli.add_argument("--browser", action="store_true", help="Optional Playwright/Chromium test")
    args = cli.parse_args()
    print(json.dumps(exercise(args.exe.resolve(strict=True), args.people, args.days, args.browser)))
