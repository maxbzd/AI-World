"""Offline acceptance. A green self-test never counts as a green product."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import traceback

from baseline import browser_checks, measure
from candidate import check
from desktop import ROOT, require
from platforms import check_81, check_84
from synthetic import self_test, exercise


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def load(path):
    def distinct(items):
        require(len(dict(items)) == len(items), "duplicate JSON property")
        return dict(items)
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=distinct,
                      parse_constant=lambda n: require(False, "invalid number: " + n))


def run():
    default = Path(os.environ.get("CARGO_TARGET_DIR", ROOT/"target"))/"release"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=default/("AIWorld.exe" if os.name=="nt" else "AIWorld"))
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--self-test", action="store_true", help="synthetic controls and optional imports, no Desktop")
    parser.add_argument("--example", action="store_true", help="write synthetic trace for adapter development")
    parser.add_argument("--trace", type=Path, help="normalized observation of candidate, not a game save")
    parser.add_argument("--contract81", type=Path, help="optional native #81 contract.json")
    parser.add_argument("--trace84", type=Path, help="optional native #84 trace.json")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    block = 90901 if args.holdout else 90001
    offset = 12000 if args.holdout else 0
    report = dict(block=block, status="INCOMPLETE")
    try:
        report["controls"] = self_test(offset)
        if args.example:
            save(out/"example.json", exercise(offset))
        for path, validator in [(args.contract81, check_81), (args.trace84, check_84)]:
            if path:
                report.setdefault("isolated_exports", []).append(dict(sha256=sha(path), **validator(load(path))))
        if args.trace:
            observation = load(args.trace)
            require(observation["source"] == "observed" and re.fullmatch("[a-f0-9]{40}", observation["build_sha"]),
                    "not a candidate observation")
            report["trace"] = dict(sha256=sha(args.trace), build=observation["build_sha"],
                                   status="TRACE_CONSISTENT_NOT_LIVE_VERIFICATION", **check(observation))
        else:
            report["trace"] = dict(status="NO_V7_OBSERVATION")
        if args.self_test:
            report["status"] = "CHECKER_ONLY"
            return 0
        report["binary_sha256"] = sha(args.binary)
        report["baseline"] = browser_checks(args.binary, block, out)
        print("Social tab after context switch:", report["baseline"]["switch"], flush=True)
        bench = measure(args.binary, block)
        save(out/"measure.json", bench)
        report["frames"] = {str(p.relative_to(out).as_posix()): sha(p) for p in sorted(out.glob("*/*.jpg"))}
        report["missing_live_checks"] = [
            "separate services, Twitter alias, account audiences and service behavior",
            "public vs private reactions, cross-platform quotes, revocation and payments",
            "founder launch, voluntary adoption and closure of resident apps",
            "complete time ledger and actual V7 profile timings",
        ]
        if not report["baseline"]["switch"]["refresh_consistent"]:
            report["status"] = "FAIL_CROSS_WORLD"
            return 1
        # This adapter cannot validate a joined V7 build through the legacy UI.
        report["status"] = "BLOCKED_LIVE_V7"
        return 2
    except Exception as exc:
        report.update(status="ERROR", error=f"{type(exc).__name__}: {str(exc)[:250]}")
        traceback.print_exc()
        return 3
    finally:
        save(out/"report.json", report)
        print(report["status"], out/"report.json", flush=True)


if __name__ == "__main__":
    sys.exit(run())
