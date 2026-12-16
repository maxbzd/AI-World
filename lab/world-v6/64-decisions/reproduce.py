"""Repeat #49's weekly veto + text vs grammar experiment. No new policies."""

import argparse
import json
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB49 = HERE.parents[1] / "world-v5/49-mind"
sys.path.insert(0, str(LAB49))

from cases import development
from local import Local, peak
from order import presentation
from run import Engine, exercise, fingerprint

MODEL = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"


def veto(engine, infer):
    rows = []
    for seed in range(49501, 49505):
        d = engine.trial("D", seed, None, 21, infer)
        e = engine.trial("E", seed, None, 21, None)
        calls = [c for c in d["choices"] if "request" in c]
        rows.append(dict(seed=seed, calls=len(calls), veto=sum(c["veto"] for c in calls),
                         same_state=d["digest"] == e["digest"],
                         same_steps=d["weekly"] == e["weekly"], state=d["digest"],
                         decisions=[[c["id"], c["date"], c["text"], c["code"]] for c in calls]))
    return rows


def order(engine, infer):
    old = json.loads((LAB49 / "order.json").read_text(encoding="utf-8"))
    prior = {(r["name"], r["variant"]): r for r in old["records"]}
    results = {}
    for i, case in enumerate(development()):
        variants = ["standard", "text", "grammar", "both"]
        answers = {}
        for mode in variants[i:] + variants[:i]:
            ref = prior[(case.name, mode)]

            def ask(prompt, grammar):
                args = presentation(prompt, grammar, mode in ("text", "both"),
                                    mode in ("grammar", "both"))
                if fingerprint(*args) != ref["request"]:
                    raise ValueError("not the original request")
                return infer(*args)

            row = engine.trial("C", case.seed, case, 0, ask)
            answers[mode] = dict(answer=row["choices"][0]["text"],
                                 match_journal=row["sha"] == ref["sha"])
        results[case.name] = answers
    return results


def main():
    parser = argparse.ArgumentParser()
    for arg in ("engine", "model", "server", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    a = parser.parse_args()
    if a.out.exists():
        parser.error("new output path required")
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        engine = Engine(a.engine.resolve(), tmp)
        stack.callback(engine.close)
        exercise(engine)
        model = Local(a.server, a.model, stack.enter_context(tempfile.TemporaryFile()), 2)
        stack.callback(model.close)
        if model.digest != MODEL:
            raise ValueError("unexpected model")
        rows = veto(engine, model)
        table = order(engine, model)
        metrics = dict(calls=sum(r["calls"] for r in rows), veto=sum(r["veto"] for r in rows),
                       same=sum(r["same_state"] and r["same_steps"] for r in rows))
        for mode in ("text", "grammar", "both"):
            metrics[mode] = sum(r["standard"]["answer"] != r[mode]["answer"]
                                for r in table.values())
        print(metrics)
        with a.out.open("x", encoding="utf-8") as f:
            json.dump(dict(model=model.digest, peak_kib=peak(model.proc.pid), metrics=metrics,
                           weeks=rows, order=table), f, ensure_ascii=False, indent=2)
            print(file=f)


if __name__ == "__main__":
    main()
