"""Use the pinned #49 temporary engine. No endpoint, world or profile flag."""

import argparse
import hashlib
import json
import os
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import ledger
import moves
from ledger import require
from reproduce import MODEL
from scenes import main_set, owner, pilot
from baseline import journal
from local import Local, peak
from run import Engine, exercise, fingerprint

FORMAT = "decisions64-v1"
SPLITS = ("pilot", "cards", "weeks", "owner")


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(x):
    return hashlib.sha256(encode(x).encode()).hexdigest()


def stable(x):
    if isinstance(x, list):
        return [stable(i) for i in x]
    if isinstance(x, dict):
        return {k: stable(v) for k, v in x.items() if k not in ("wall_s", "decision_s", "seconds")}
    return x


class Calls:
    """No cache. A checked tape replays model output only, never judge decisions."""

    def __init__(self, model=None, tape=None):
        self.model, self.tape = model, tape
        self.rows = []

    def __call__(self, prompt, grammar):
        idx = len(self.rows)
        key = fingerprint(prompt, grammar)
        if self.tape is not None:
            require(idx < len(self.tape), "exhausted tape")
            answer = self.tape[idx]
            require(key == answer["request"], f"changed request {idx}")
        else:
            require(self.model is not None, "no live model in this mode")
            answer = dict(self.model(prompt, grammar), request=key)
        self.rows.append(answer)
        return dict(answer, index=idx)

    def finish(self):
        if self.tape is not None:
            require(len(self.rows) == len(self.tape), "unused answers")


def trial(engine, arm, calls, slot, seed, scene=None, days=0):
    start = time.perf_counter()
    engine.send(dict(seed=seed, card=scene.card if scene else None, days=days))
    log = []
    result = dict(arm=arm, seed=seed)
    while True:
        packet = engine.read()
        if "done" in packet:
            out = packet["done"]
            break
        v = packet["ask"]
        if scene:
            ledger.visible(scene, v)
        if scene and arm == "G":
            # Separate diagnostic only, not fed to generation or any other policy.
            result["motive"] = moves.motive(v, slot, calls)
        choice = moves.decision(arm, v, slot + len(log), scene is not None, calls)
        engine.send([choice["wire"], choice["code"]])
        log.append(choice)
    result["wall_s"] = time.perf_counter() - start
    rows, sha = journal(engine.db)
    engine.db.unlink()
    result.update(journal=sha, state=out["digest"], events=len(rows))
    if scene:
        require(len(log) == 1, "one decision per scene")
        scored = ledger.card(scene, rows, out, log[0])
        result.update(name=scene.name, target=scene.motive, accepts=scene.accepts,
                      choices=[dict(log[0], **scored)])
    else:
        require(len(out["people"]) == 8, "revisit population denominator")
        result.update(days=days, choices=ledger.weekly(rows, log), people=out["people"],
                      ok=out["ok"], refused=out["refused"], reflections=out["reflections"])
    return result


def series(split):
    cards, weeks, days = {
        "pilot": (pilot, [64010], 14),
        "cards": (main_set, [], 0),
        "weeks": (None, range(64601, 64609), 28),
        "owner": (owner, [64790], 21),
    }[split]
    if cards:
        for i, c in enumerate(cards()):
            # Same exogenous shuffle for both sides. No seed or label in prompt.
            yield i if i < 60 else 60 + (i - 60) // 2, c.seed, c, 0
    for i, seed in enumerate(weeks):
        yield 1000 + i * 100, seed, None, days


def arms(scene, rules):
    if rules:
        return ["R"] if scene else ["A", "R"]
    return ["R", "G", "U", "K", "U-", "K-"] if scene else ["A", "R", "G", "U", "K"]


def collect(engine, split, calls, rules):
    trials = []
    for i, (slot, seed, scene, days) in enumerate(series(split)):
        modes = arms(scene, rules)
        first = i % len(modes)
        for arm in modes[first:] + modes[:first]:
            trials.append(trial(engine, arm, calls, slot, seed, scene, days))
        if not scene or (i + 1) % 10 == 0:
            print(f"{scene.name if scene else seed}: {len(calls.rows)} calls", flush=True)
    calls.finish()
    return trials


def write_tape(path, data):
    require(data["meta"]["source"] == "live", "cannot archive replay/control")
    with path.open("x", encoding="utf-8") as f:
        print(encode({k: data[k] for k in ("meta", "summary", "outcome")}), file=f)
        for answer in data["calls"]:
            print(encode(answer), file=f)


def read_tape(path, split):
    with path.open(encoding="utf-8") as f:
        header = json.loads(next(f))
        meta = header["meta"]
        require((meta["format"], meta["model"], meta["source"], meta["split"]) ==
                (FORMAT, MODEL, "live", split), "wrong recording")
        return header["outcome"], [json.loads(line) for line in f]


def main():
    from score import summarize
    p = argparse.ArgumentParser()
    p.add_argument("--engine", type=Path, required=True)
    p.add_argument("--split", choices=SPLITS, required=True)
    p.add_argument("--out", type=Path, required=True)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--server", type=Path)
    source.add_argument("--replay", type=Path)
    source.add_argument("--rules", action="store_true")
    p.add_argument("--model", type=Path)
    p.add_argument("--record", type=Path)
    a = p.parse_args()
    if bool(a.server) != bool(a.model) or (a.record and not a.model):
        p.error("live mode requires --server and --model, optionally --record")
    if a.out.exists() or (a.record and (a.record.exists() or a.record.resolve() == a.out.resolve())):
        p.error("supply distinct new output paths")
    if any(os.environ.get(k) for k in ("AIWORLD_EVENINGS", "AIWORLD_IDENTITY", "AIWORLD_INVENTIONS")):
        p.error("run with default game settings")
    meta = dict(format=FORMAT, split=a.split, model=None if a.rules else MODEL,
                source="control" if a.rules else "live" if a.model else "replay")
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        engine = Engine(a.engine.resolve(), root)
        stack.callback(engine.close)
        exercise(engine)
        local = tape = expected = None
        if a.model:
            with a.model.open("rb") as f:
                require(hashlib.file_digest(f, "sha256").hexdigest() == MODEL, "wrong weights")
            started = time.perf_counter()
            local = Local(a.server, a.model, stack.enter_context(tempfile.TemporaryFile()), 2)
            stack.callback(local.close)
            require(local.digest == MODEL, "wrong weights")
            meta.update(cold_s=time.perf_counter() - started, threads=2)
        elif a.replay:
            expected, tape = read_tape(a.replay, a.split)
        calls = Calls(local, tape)
        trials = collect(engine, a.split, calls, a.rules)
        meta["engine_kib"] = peak(engine.proc.pid)
        if local:
            meta["server_kib"] = peak(local.proc.pid)
        data = dict(meta=meta, trials=trials, calls=calls.rows)
        data["outcome"] = digest(stable([trials, calls.rows]))
        if a.replay:
            require(data["outcome"] == expected, "replay diverged")
            print("Matched requests, decisions, events and reopened states; no inference.")
        data["summary"] = summarize(data)
    print(data["outcome"], encode(data["summary"]))
    with a.out.open("x", encoding="utf-8") as f:
        print(encode(data), file=f)
    if a.record:
        write_tape(a.record, data)


if __name__ == "__main__":
    main()
