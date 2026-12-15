"""Live engine on synthetic worlds only; smoke, measurement, or offline replay."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from baseline import EXPECTED, ROOT, journal
from build import build
from cases import development, holdout, challenge
from receipt import outcome
from local import Local, peak
from measure import evidence, summary, weekly
from policy import decide


def fingerprint(prompt, choices):
    return hashlib.sha256(json.dumps([prompt, choices], ensure_ascii=False).encode()).hexdigest()


class Engine:
    def __init__(self, binary, directory):
        self.proc = subprocess.Popen(
            [binary, directory],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self.db = directory / "lab49.db"
        if not self.read().get("ready"):
            raise ValueError("engine didn't start")

    def read(self):
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError(f"engine exited: {self.proc.poll()}")
        return json.loads(line)

    def send(self, value):
        print(json.dumps(value, ensure_ascii=False), file=self.proc.stdin, flush=True)

    def close(self):
        abort = sys.exc_info()[0] is not None
        if self.proc.poll() is None:
            if abort:
                self.proc.terminate()
            else:
                print("stop", file=self.proc.stdin, flush=True)
        try:
            if self.proc.wait(10) and not abort:
                raise RuntimeError("engine failed")
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            if not abort:
                raise
        finally:
            self.proc.stdin.close()
            self.proc.stdout.close()

    def trial(self, mode, seed, case, days, infer, probe=None, policy=decide):
        def recorded(prompt, choices):
            result = infer(prompt, choices)
            return dict(result, request=fingerprint(prompt, choices))

        log = []
        start = time.perf_counter()
        self.send(dict(seed=seed, card=case.card if case else None, days=days))
        while True:
            packet = self.read()
            if "done" in packet:
                elapsed = time.perf_counter() - start
                break
            view = packet["ask"]
            if case and (
                view["brief"] != case.card["brief"]
                or view["pay"] != (case.card["wage"] > 0)
                or view["contact"] != case.card["contact"]
                or view["job"] != case.card["job"]
            ):
                raise ValueError(f"fixture drift: {case.name}, {view}")
            answer = policy(mode, view, recorded) if probe is None else {"code": probe}
            log.append(dict(answer, stock=packet["stock"], id=view["id"], date=view["date"]))
            self.send([mode, answer["code"]])
        out = packet["done"]
        rows, sha = journal(self.db)
        self.db.unlink()
        common = dict(
            mode=mode, seed=seed, sha=sha, elapsed=elapsed, digest=out["digest"], choices=log
        )
        if case:
            if len(log) != 1:
                raise ValueError("not exactly one decision")
            expected_source = "mock-v1" if log[0]["code"] == "stock" else "lab49-" + mode
            if out["source"] != expected_source:
                raise ValueError("mind source mismatch")
            return dict(
                common, card=case.card, name=case.name, **evidence(case, out, log[0]["code"])
            )
        return dict(common, days=days, weekly=weekly(rows), **out)


def exercise(engine):
    # Stock A/A versus an unmodified CLI, including every journal field.
    for _ in range(2):
        result = engine.trial("A", 49000, None, 14, None)
        if result["sha"] != EXPECTED:
            raise ValueError("instrumentation changed the stock journal")
    empty = list(development())[2]
    for word in ("decline", "defer", "invalid"):
        s = engine.trial("probe", empty.seed, empty, 0, None, word)
        if s["minutes"] or s["cents"] or s["attempted"] or s["passed"]:
            raise ValueError("pause was executed or given credit")
    paid = list(development())[1]
    earned = engine.trial("probe", paid.seed, paid, 0, None, "work")
    if not earned["passed"] or earned["minutes"] != 90 or earned["cents"] <= 0:
        raise ValueError("extra work not reconciled")
    combo = engine.trial("probe", empty.seed, empty, 0, None, "rest+exercise")
    if not combo["executed"] or combo["minutes"] != 120:
        raise ValueError("self-composed proposal did not spend two hours")


def series(dev, challenge_only):
    if challenge_only:
        for c in challenge():
            yield c.seed, c, 0
        return
    for c in development() if dev else holdout():
        yield c.seed, c, 0
    for s in [49010] if dev else range(49501, 49505):
        yield s, None, 14 if dev else 21


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", type=Path, help="lab49 executable built by build.py")
    parser.add_argument("--server", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--threads", type=int, default=2)
    split = parser.add_mutually_exclusive_group()
    split.add_argument("--dev", action="store_true")
    split.add_argument("--challenge", action="store_true")
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if bool(args.server) != bool(args.model) or (args.model and args.replay):
        parser.error("use --server and --model together, or --replay")
    if os.environ.get("AIWORLD_EVENINGS") or os.environ.get("AIWORLD_IDENTITY"):
        parser.error("run with default game settings")
    if args.out.exists():
        parser.error("supply a new output path")
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        binary = args.engine or folder / ("lab49.exe" if os.name == "nt" else "lab49")
        if not args.engine:
            build(binary)
        engine = Engine(binary.resolve(), folder)
        stack.callback(engine.close)
        exercise(engine)
        print(
            "Stock vs unchanged CLI x2; decline, defer, invalid, paid work, two steps OK",
            flush=True,
        )
        modes = "AE"
        meta = {"dev": args.dev, "challenge": args.challenge, "model": None, "source": "control"}
        infer = None
        local = None
        if args.model:
            log = stack.enter_context(tempfile.TemporaryFile())
            before = time.perf_counter()
            local = Local(args.server, args.model, log, args.threads)
            stack.callback(local.close)
            meta.update(
                model=local.digest,
                threads=args.threads,
                cold_s=time.perf_counter() - before,
                source="live",
            )
            infer = local
            modes = "ABCDE"
        elif args.replay:
            with args.replay.open(encoding="utf8") as f:
                previous = json.loads(next(f))
                tail = [json.loads(line) for line in f]
            if (
                previous["meta"]["dev"] != args.dev
                or previous["meta"]["challenge"] != args.challenge
            ):
                parser.error("wrong split")
            modes = previous["meta"]["modes"]
            meta.update(source="replay", model=previous["meta"]["model"])
            if "rows" in previous:
                if tail:
                    raise ValueError("unexpected extra records")
                calls = iter(c for r in previous["rows"] for c in r["choices"] if "request" in c)
                expected = outcome(previous["rows"])
            else:
                calls = iter(tail)
                expected = previous["outcome"]

            def replay(prompt, choices):
                c = next(calls)
                if c["request"] != fingerprint(prompt, choices):
                    raise ValueError("prompt or choice list changed")
                return {k: c[k] for k in ("text", "input", "output", "complete", "seconds")}

            infer = replay
        meta.update(modes=modes)
        rows = []
        for n, (seed, case, days) in enumerate(series(args.dev, args.challenge)):
            offset = n % len(modes)
            for arm in modes[offset:] + modes[:offset]:
                item = engine.trial(arm, seed, case, days, infer)
                rows.append(item)
            if n % 10 == 0 or case is None:
                print("done", n + 1, seed, flush=True)
        if args.replay:
            if next(calls, None) is not None or outcome(rows) != expected:
                raise ValueError("replay diverged")
            print("All request hashes, decisions, events, reopened states and outcomes match.")
        meta["engine_hwm_kib"] = peak(engine.proc.pid)
        if local:
            meta["server_hwm_kib"] = peak(local.proc.pid)
        result = dict(meta=meta, rows=rows, summary=summary(rows), outcome=outcome(rows))
        print(json.dumps(result["summary"], ensure_ascii=False), flush=True)
        with args.out.open("x", encoding="utf8") as stream:
            json.dump(result, stream, ensure_ascii=False, allow_nan=False)
            print(file=stream)


if __name__ == "__main__":
    main()
