"""Separate Desktop latency experiment: real HTTP run with a concurrent WS observer."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import time

from websockets.sync.client import connect

from desktop import check, create_world, session, elapsed


def run(call, days):
    t = time.perf_counter_ns()
    response = call("/api/run", {"days": days}, reject=b"" if not days else None)
    return response, elapsed(t)


def exercise(exe, n, steps, seed=53500):
    with TemporaryDirectory(prefix="stream53-") as tmp:
        data = Path(tmp).resolve()
        check(shutil.disk_usage(data).free > 512 << 20, "need >512 MiB of free temporary space")
        with session(exe, data) as (call, base):
            create_world(call, n, seed)
            url = base.replace("http://", "ws://") + "/ws"
            with connect(url, proxy=None, compression=None, max_size=64 << 20) as ws, ThreadPoolExecutor(1) as pool:
                def read():
                    return json.loads(ws.recv(timeout=120))
                hello = read()
                check(hello["type"] == "hello", "missing hello")
                after = start = hello["last_seq"]
                check(after > 0, "empty world")
                events = sha256()
                times, pages = [], []
                for days in [0, *steps]:
                    future = pool.submit(run, call, days)
                    check(read()["type"] == "run_started", "missing start")
                    msg = read()
                    if days == 0:
                        check(msg["type"] == "run_failed" and msg["error"], "silent rejection")
                        check(future.result()[0] is None, "bad target accepted")
                        continue
                    count = 0
                    while msg["type"] == "events":
                        rows = msg["events"]
                        check(0 < len(rows) <= 500, "invalid WS page size")
                        for row in rows:
                            after += 1
                            check(row["seq"] == after, "duplicate, gap or reordered WS event")
                        check(msg["last_seq"] == after, "wrong WS cursor")
                        events.update(b"".join(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
                                               + b"\n" for row in rows))
                        count += 1
                        msg = read()
                    check(count and msg["type"] == "state", "missing stream/state or lagged")
                    final = read()
                    body, latency = future.result()
                    check(final["type"] == "run_finished" and final["stats"] == body["stats"], "stats mismatch")
                    check(call("/api/world") == msg["world"], "HTTP/WS snapshot mismatch")
                    head = call(f"/api/events?limit=1&after={after}")
                    check(head["head_seq"] == after and not head["events"], "undelivered tail")
                    times.append(latency)
                    pages.append(count)
                world = call("/api/world")
                check(world["now_minutes"] == sum(steps) * 1440, "wrong clock")
                return dict(exe=exe.name, n=n, seed=seed, steps=steps, http_us=times, pages=pages,
                            event_sha256=events.hexdigest(), events=after-start, digest=world["digest"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executables", nargs="+", type=Path)
    parser.add_argument("--people", type=int, choices=[150, 500, 1000], default=150)
    parser.add_argument("--days", type=int, choices=[1, 7, 31], default=1)
    parser.add_argument("--seed", type=int, default=53500)
    args = parser.parse_args()
    reference = None
    for file in args.executables:
        row = exercise(file.resolve(strict=True), args.people, [args.days] * (20 if args.days == 1 else 1), args.seed)
        print(json.dumps(row), flush=True)
        if reference is not None:
            check(all(reference[k] == row[k] for k in ("digest", "event_sha256", "events")), "WS divergence")
        reference = row
