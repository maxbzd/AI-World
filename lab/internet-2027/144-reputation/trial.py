"""Linux operator path, including two independent CLI starts after a lost reply."""
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

import baseline


def need(ok, detail):
    if not ok:
        raise ValueError(detail)


def call(args, env, success=True):
    t = time.perf_counter()
    p = subprocess.run(args, env=env, capture_output=True, text=True)
    if (p.returncode == 0) != success:
        raise RuntimeError((p.returncode, p.stdout[-1600:], p.stderr[-1000:]))
    return p.stdout, round((time.perf_counter() - t)*1000, 2)


def rows(db):
    with sqlite3.connect(db.as_uri()+"?mode=ro", uri=True) as c:
        return list(c.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))


def digest(items):
    return hashlib.sha256(json.dumps(items, separators=(",", ":")).encode()).hexdigest()


def control(cli, out, seeds, env):
    # The same executable starts and advances each world. Preserve all hashes.
    run = [sys.executable, "-B", str(Path(__file__).with_name("baseline.py")), cli, out]
    if seeds == baseline.HOLDOUT:
        run.append("holdout")
    text, _ = call(run, env)
    data = [json.loads(line) for line in text.splitlines()]
    need([r["seed"] for r in data] == seeds, "unexpected control set")
    return data


def exercise(work, seed, env, exe, tool, tests):
    root = work / str(seed)
    root.mkdir()
    edited = root / "edited.db"
    untouched = root / "untouched.db"
    old = work / "original" / f"{seed}.db"
    old_digest = digest(rows(old))
    settings = {**env, "REVIEW_LEGACY": str(old), "REVIEW_SEED": str(seed),
                "REVIEW_TERMINAL_COPY": str(edited)}
    test, _ = call([tests, "cases::old_world_and_terminal_fixture", "--exact", "--nocapture"], settings)
    need("1 passed; 0 failed" in test and old_digest == digest(rows(old)), "old file changed")
    shutil.copyfile(edited, untouched)
    host = f"fixture.144.{seed}"
    start = [tool, "--db", edited, "--world-id", host]

    def request(*op):
        result, _ = call([*start, *op], env)
        data = json.loads(result)
        need(data["simulation"] and data["world_id"] == host, "wrong scope")
        return data

    sales = request("sales", "--god", "2")
    sale = next(e for e in sales["result"]["items"] if e["seller"] == 1)
    body = dict(world_id=host, actor=2, request_id="lost-144", expected_revision=sales["revision"],
                expected_minute=sales["minute"], action={"publish": {"purchase": sale["purchase"],
                    "feedback": dict(seller_stars=5, product_stars=2, topic="quality")}})
    cmd = ["submit", "--god", "2", "--command", json.dumps(body)]
    preview = request(*cmd)
    need(preview["revision"] == sales["revision"] and preview["result"]["preview_only"],
         "preview wrote to game")
    confirmed = request(*cmd, "--confirm")
    retry = request(*cmd, "--confirm")
    need(confirmed["result"]["reason"] == "applied" and retry["result"]["reason"] == "replayed"
         and confirmed["result"]["event_refs"] == retry["result"]["event_refs"], "CLI retry")
    call([tool, "--db", edited, "--world-id", "another", *cmd, "--confirm"], env, False)
    call([*start, "view", "--seller", "1"], {**env, "AIWORLD_REPUTATION": "0"}, False)
    seller = request("view", "--seller", "1")["result"]
    product = request("view", "--seller", "1", "--product", str(sale["product"]))["result"]
    need(seller["score"]["mean_stars"] == 5 and product["score"]["mean_stars"] == 2 and
         seller["observations"] == 1, "seller and product scopes")
    need(len(rows(edited)) == len(rows(untouched))+1, "unexpected write")
    output = {}
    for key, path in (("original", untouched), ("edited", edited)):
        start_count = len(rows(path))
        _, elapsed = call([exe, "run", "--db", path, "--days", "7", "--mind", "mock"], env)
        future = rows(path)[start_count:]
        actions = [a for _, _, _, _, raw in future for a in json.loads(raw).get("actions", [])]
        output[key] = dict(events=len(future), sha256=digest([r[1:] for r in future]),
                           meetings=sum(a["ok"] and a["primitive"]["kind"]=="meet" for a in actions),
                           run_ms=elapsed)
    need(output["edited"]["events"] > 0 and output["edited"]["sha256"] == output["original"]["sha256"],
         ("unexpected divergence", output))
    restored = request("view", "--seller", "1")["result"]
    need(restored["observations"] == 1 and restored["cards"][0]["age_days"] == 7, "lost review")
    return dict(sale=sale, revision=confirmed["revision"], accepted=confirmed["result"],
                retry=retry["result"], after_week=restored["score"], future=output)


def active(testbin, seed, env):
    data = {}
    for case, tag in (("thread", "THREAD"), ("repeated_buyer_noisy_complaint_different_targets", "NOISE")):
        text, _ = call([testbin, "cases::"+case, "--exact", "--nocapture"],
                       {**env, "REVIEW_SEED": str(seed)})
        rows = [json.loads(s.split(tag+" ",1)[1]) for s in text.splitlines() if tag+" {" in s]
        need("1 passed; 0 failed" in text and len(rows)==1 and rows[0]["seed"] == seed, text)
        data[tag] = rows[0]
    return data


def main(old, cli, tool, testbin, group):
    seeds = {"pilot": baseline.PILOT, "fresh": baseline.HOLDOUT}[group]
    env = dict(os.environ, AIWORLD_REPUTATION="1", AIWORLD_SOCIAL="OFF")
    with tempfile.TemporaryDirectory(prefix="r6-review-trial-") as tmp:
        work = Path(tmp)
        a = control(old, work/"original", seeds, env)
        b = control(cli, work/"after", seeds, env)
        for seed, base, off in zip(seeds, a, b, strict=True):
            need(base["sha256"]==off["sha256"] and off["reviews"]==0, "OFF mismatch")
            runs = [active(testbin, seed, env) for _ in range(2)]
            elapsed = [x["THREAD"].pop("workflow_us") for x in runs]
            need(runs[0] == runs[1], "non-deterministic active run")
            operator = exercise(work, seed, env, cli, tool, testbin)
            print(json.dumps(dict(seed=seed, base=base, off=off, **runs[0],
                                  repeat_digest=runs[1]["THREAD"]["digest"], workflow_us=elapsed,
                                  operator=operator, peak_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss),
                             sort_keys=True), flush=True)


if __name__=="__main__":
    main(*sys.argv[1:])
