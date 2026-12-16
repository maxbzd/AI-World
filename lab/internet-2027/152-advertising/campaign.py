"""Fresh scratch worlds, byte-level event repeat and independent SQLite accounting."""
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory, TemporaryFile
import json
import os
import sqlite3
import subprocess
import sys
import time

from audit import audit

BATCH = {"pilot": (152001, 4), "holdout": (152101, 8), "clean": (152201, 8)}


def run(args):
    with TemporaryFile() as log:
        start = time.perf_counter()
        with subprocess.Popen([str(a) for a in args], stdout=log, stderr=log) as p:
            _, code, usage = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(code)
            elapsed = time.perf_counter()-start
        log.seek(0)
        output = log.read().decode()
        if p.returncode:
            raise RuntimeError(f"{args}: {output[-1600:]}")
    return json.loads(output), {"rss_kib": usage.ru_maxrss, "wall_ms": round(elapsed*1000, 2)}


def trial(program, path, *options):
    info, perf = run([program, path, *options])
    event_hash, trace = audit(path, info)
    perf.update({k: info.pop(k) for k in ("us30","run_us","ad_us") if k in info})
    info["log_sha256"] = event_hash
    return info, perf, trace


def negative(new, path):
    # Generated, non-user file only; ensure all failures come from the intended check.
    errors = []
    for tag, assignment, reason in [
        ("source", "payload=json_set(payload,'$.record.source_seq',1)", "рекламный договор"),
        ("index", "subject=9", "индекс расчёта"),
        ("label", "payload=json_set(payload,'$.record.label','обычное чтение')", "рекламный договор"),
        ("seal", None, "целостность рекламных"),
    ]:
        tmp = path.with_suffix(f".{tag}.db")
        with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(tmp)) as db:
            src.backup(db)
            if assignment:
                rows = db.execute(f"UPDATE events SET {assignment} WHERE seq=(SELECT min(seq) FROM events WHERE kind='advertising')").rowcount
            else:
                rows = db.execute("DELETE FROM meta WHERE key='advertising.v1.seal'").rowcount
            assert rows == 1
            db.commit()
        p = subprocess.run([new, "check", tmp], text=True, capture_output=True)
        assert p.returncode and reason in p.stderr, (tag, p.stderr)
        errors.append(tag)
    return errors


def cohort(old, off, new, batch, output):
    if not __debug__:
        raise RuntimeError("Assertions required")
    first, count = BATCH[batch]
    output.mkdir(exist_ok=True, parents=True)
    data, checks = [], []
    for seed in range(first, first + count):
        with TemporaryDirectory() as directory:
            tmp = Path(directory)
            original = tmp / "day7.db"
            before, op, _ = trial(old, tmp/"old.db", seed, original)
            after, np, _ = trial(off, tmp/"off.db", seed)
            assert before == after, ("OFF drift",before,after)
            item = {"base_off": before, "perf":{"old":op,"off":np}}
            for mode in ("control","cheap","likes"):
                db = tmp / (mode+".db")
                facts, measurement, trail = trial(new,db,seed,mode,"full",original)
                again, restart_perf, _ = trial(new,tmp/(mode+"-reopen.db"),seed,mode,"restart")
                assert facts == again, (facts,again)
                assert before["digest7"] == facts["digest7"]
                if mode != "control":
                    assert item["control"]["likes"] == facts["likes"]
                    assert facts["held"] == 600
                item[mode] = facts
                item["perf"][mode] = measurement
                item["perf"][mode+"-reopen"] = restart_perf
            if seed == first:
                for mode in ("cancel","fail","success","fault"):
                    db = tmp/(mode+".db")
                    facts, _, tape = trial(new,db,seed,mode,"restart",original)
                    assert facts["estimate"] > 0
                    assert run([new,"check",db])[0] == {k:facts[k] for k in ("digest37","events")}
                    if mode == "cancel":
                        assert facts["returned"] == 600 and not facts["impressions"]
                    elif mode == "fail":
                        assert (facts["spent"],facts["returned"],facts["purchases"]) == (100,500,0)
                    elif mode == "fault":
                        checks = negative(new, db)
                    else:
                        assert facts["purchases"] > 0
                    if mode != "fault":
                        (output/f"{batch}-{mode}.json").write_text(
                            json.dumps({"result":facts,**tape},ensure_ascii=False,indent=1)+"\n")
            data.append(item)
            print(batch, seed, "reads",item["control"]["reads"],
                  [(m, item[m]["spent"], item[m]["purchases"]) for m in ("cheap","likes")], flush=True)
    report={"mutations_rejected":checks, "worlds":data}
    (output/f"{batch}.json").write_text(json.dumps(report,ensure_ascii=False,indent=1)+"\n")
    summarize(report)


def summarize(report):
    sample = report["worlds"]
    print("n",len(sample), "mutations rejected", report["mutations_rejected"])
    for arm in ("control","cheap","likes"):
        print(arm, {k:sum(d[arm][k] for d in sample) for k in
            ("slots","read_minutes","sponsored_minutes","held","spent","returned","impressions",
             "applications","purchases","gross","estimate","legacy")})
    for arm in ("old","off","control","cheap","likes"):
        perf=[d["perf"][arm] for d in sample]
        print(arm,"median", {k:median(p[k] for p in perf) for k in perf[0]},
              "peak KiB",max(p["rss_kib"] for p in perf))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        summarize(json.loads(Path(sys.argv[1]).read_text()))
    else:
        old, off, new, batch, output = sys.argv[1:]
        cohort(old, off, new, batch, Path(output))
