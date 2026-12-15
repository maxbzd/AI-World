"""Run from repository root: python3 -B lab/world-v3/28-actions/run.py demo"""
import argparse
from contextlib import closing
import json
import sys

from engine import Bridge, HERE
from experiment import World, run
from planner import FEE, MODES, parse
from scheduling import Announcement, Conditions, POLICIES
from study import evaluate, examples, language, native


def arguments():
    p = argparse.ArgumentParser(description="AI World · №28 · только лаборатория")
    commands = p.add_subparsers(dest="cmd", required=True)
    for name in ("demo", "dev", "study", "verify"):
        commands.add_parser(name)
    one = commands.add_parser("request")
    source = one.add_mutually_exclusive_group(required=True)
    source.add_argument("--text")
    source.add_argument("--goal", type=json.loads, help='{"needs":["draft"],"windows":6}')
    one.add_argument("--windows", type=int, default=7, help="срок для --text")
    one.add_argument("--mode", default="graph", choices=MODES)
    one.add_argument("--first", choices=("yes", "no", "late", "silent", "leave"), default="yes")
    one.add_argument("--second", choices=("yes", "no", "late", "silent", "leave"), default="yes")
    one.add_argument("--cash", type=int, default=FEE)
    one.add_argument("--allow-fee", action="store_true", help="разрешение в тестовой фикстуре")
    one.add_argument("--trace", action="store_true")
    one.add_argument("--scheduling", choices=POLICIES, help="вариант повторного исследования")
    one.add_argument("--opens", nargs=2, type=int, help="скрытые окна двух партнёров")
    one.add_argument("--reports", nargs=2, type=int, help="сообщённые окна двух партнёров")
    one.add_argument("--expires", type=int, default=None, help="срок действия сообщения (не включая)")
    return p.parse_args()


def main():
    args = arguments()
    with closing(Bridge()) as bridge:
        if args.cmd == "request":
            goal = args.goal
            if args.text is not None:
                labels = parse(args.text)
                if not labels:
                    return dict(outcome="stopped", reason="not_understood", steps=0)
                goal = dict(needs=labels, windows=args.windows)
            if args.scheduling is None and any(x is not None for x in
                                                (args.opens, args.reports, args.expires)):
                raise ValueError("scheduler fixture option requires --scheduling")
            context = None
            if args.scheduling:
                reports = tuple(Announcement(peer, slot, 8 if args.expires is None else args.expires)
                                for peer, slot in enumerate(args.reports or (), 2))
                context = Conditions(tuple(args.opens or (0, 0)), reports)
            return run(bridge, goal, World(28028, cash=args.cash, approved=args.allow_fee,
                                          replies=(args.first, args.second)),
                       mode=args.mode, include_log=args.trace,
                       policy=POLICIES.get(args.scheduling), conditions=context)
        if args.cmd == "demo":
            return examples(bridge)
        if args.cmd == "dev":
            return evaluate(bridge, "dev")
        report = dict(native=native(bridge), language=language(),
                      dev=evaluate(bridge, "dev"), test=evaluate(bridge, "test"))
        violations = [(split, mode, metric) for split in ("dev", "test") for mode in MODES
                      for metric in ("false", "double", "bad_proofs", "unexplained")
                      if report[split][mode][metric] != 0]
        if violations:
            print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
            raise SystemExit(f"Блокирующие расхождения: {violations}")
        if args.cmd == "study":
            return report
        expected = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
        if report != expected:
            raise SystemExit("Расхождение с results.json; выполните study и сравните вывод")
        return dict(match=True, test_fingerprint=report["test"]["fingerprint"])


if __name__ == "__main__":
    try:
        result = main()
    except ValueError as exc:
        raise SystemExit(f"Некорректная цель или фикстура: {exc}") from exc
    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
