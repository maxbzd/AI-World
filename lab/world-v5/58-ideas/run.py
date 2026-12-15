"""№58. From a fresh CLI world to counterfactual tests and independent club trials."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

import ideas
from source import BASE, DEV, TEST, HERE, ROOT, TOPICS, check, digest, environment, read, world


def native(target, folder):
    subprocess.run(["cargo", "build", "--locked", "--release", "--target-dir", str(target),
                    "-p", "aiworld-core", "--lib", "--bin", "aiworld"], check=True, cwd=ROOT)
    build = target / "release"
    ext = ".exe" if os.name == "nt" else ""
    bridge = Path(folder) / f"judge{ext}"
    # Cargo can put transitive dependencies in flat or per-crate outputs.
    search = []
    for path in (build / "deps", *sorted((build / "build").glob("*/*/out"))):
        if path.is_dir():
            search.extend(["-L", f"dependency={path}"])
    subprocess.run(["rustc", "--edition=2024", str(HERE / "judge.rs"), "--extern",
                    f"aiworld_core={build / 'libaiworld_core.rlib'}",
                    *search, "-o", str(bridge)], check=True, cwd=ROOT)
    return build / f"aiworld{ext}", bridge


def invoke(bridge, mode, root, rows):
    check(all("\n" not in line and "\r" not in line for line in rows), "bad record")
    result = subprocess.run([str(bridge), mode, str(root)], cwd=ROOT, check=True,
                            input="".join(x + "\n" for x in rows), encoding="utf8",
                            env=environment(), stdout=subprocess.PIPE)
    lines = result.stdout.splitlines()
    check(len(lines) == len(rows), "missing native result")
    return lines


def optimal(board):
    """Independent maximum cardinality bound, not used to generate or choose."""
    masks = {0}
    for options in board:
        extra = {m | (1 << j) for m in masks for j in options if not m & (1 << j)}
        masks.update(extra)
    return max(m.bit_count() for m in masks)


def verify(board, assignments, upper):
    check(len(assignments) == len(board), "missing assignment")
    used = set()
    for allowed, slot in zip(board, assignments, strict=True):
        if slot == -1:
            continue
        check(slot in allowed and slot not in used, "invalid assignment")
        used.add(slot)
    check(len(used) <= upper, "above independent optimum")
    return len(used)


def audit(case, method):
    """Reconstruct the original Action, modifying only the two lab fields."""
    check({**method, "title": case["a"]["title"], "method": case["a"]["method"]} == case["a"],
          "unapproved change to initiative")
    check(method["need"] in TOPICS and method["method"] and "\t" not in method["method"],
          "incomplete card")


def freeze(cases, db, bridge):
    """Lock candidates against their exact event prefixes *before* making the holdout."""
    rows, lines, expected = [], [], []
    for case in cases:
        key = (case["seed"], case["seq"])
        seen = tuple(ideas.boards(key, "open", 8))
        offers, capacity, missed = ideas.propose(case, seen)
        check(offers["C"].tested == offers["E"].tested <= capacity <= 6, "unequal search")
        row = dict(**case, capacity=capacity, open_missed=missed, arms={})
        for arm, offer in offers.items():
            contract = ideas.describe(case, offer)
            record = dict(offer=contract, reason=offer.reason, evidence=offer.evidence,
                          tested=offer.tested, plan=offer.plan, legal=None)
            row["arms"][arm] = record
            if contract is None:
                check(bool(offer.reason), "silent omission")
                continue
            audit(case, contract)
            if arm in ("B", "C"):
                check(len(offer.evidence) == 2 and all(x in case["lessons"] for x in offer.evidence),
                      "lost evidence")
            lines.append("\t".join(map(str, (case["seq"], case["who"], arm, contract["title"],
                                             contract["method"]))))
            expected.append((case["seq"], arm, record))
        rows.append(row)
    for line, (seq, arm, record) in zip(invoke(bridge, "audit", db.parent, lines), expected, strict=True):
        ident, label, status = line.split()
        check(ident == str(seq) and label == arm and status in ("0", "1"), "wrong audit link")
        record["legal"] = status == "1"
        check(arm != "A" or record["legal"], "stock replay failed")
    return rows


def assess(row):
    """Closed score. A refusal/rejection keeps A on this opportunity, with no retry."""
    key = (row["seed"], row["seq"])
    closed = tuple(ideas.boards(key, "closed", 12))
    upper = [optimal(b) for b in closed]
    baseline = [ideas.apply(ideas.BASELINE, b) for b in closed]
    row.update(ceiling=sum(upper), first=closed[0], board_hash=digest(closed))
    for arm, x in row["arms"].items():
        plan = x["plan"] if x["legal"] else ideas.BASELINE
        results = [ideas.apply(plan, b) for b in closed]
        sizes = [verify(b, r, o) for b, r, o in zip(closed, results, upper, strict=True)]
        delta, displaced = ideas.gain(baseline, results)
        check(delta == sum(sizes) - sum(6 - r.count(-1) for r in baseline),
              "inconsistent gain")
        if x["legal"]:
            # No stated numerical threshold inferred from original prose.
            check(arm == "A" or ideas.FALSIFY in x["offer"]["method"], "no refutation")
            check(all(ideas.apply(plan, b) == r for b, r in zip(closed, results, strict=True)),
                  "unrepeatable")
        x.update(fingerprint=ideas.fingerprint(plan) if x["legal"] else None, slots=sum(sizes),
                 change=delta, displaced=displaced, allocations=results,
                 outcome=("отказ" if x["offer"] is None else "судья отклонил" if not x["legal"]
                          else "полезно" if delta >= 3 else "провал" if delta < 0 else "не доказано"))


def crop(seats, limit):
    answer = []
    for slot in seats:
        if slot >= 0 and limit > 0:
            answer.append(slot)
            limit -= 1
        else:
            answer.append(-1)
    return answer


def meetings(rows, bridge):
    sample = [r for r in rows if TOPICS[r["a"]["need"]][0] == "Новички клуба"][:24]
    requests, meta = [], []
    for i, row in enumerate(sample):
        # A second set of worlds for the actual invitations, not the source worlds.
        # Reserve the whole first block for pilot/development rosters.
        seed = (588025 if row["seed"] in TEST else 588001) + i
        arms = row["arms"]
        minimum = min(6 - arm["allocations"][0].count(-1) for arm in arms.values())
        for mode, cap in [("all", 6), ("equal", minimum)]:
            for arm, result in arms.items():
                seats = crop(result["allocations"][0], cap)
                requests.append(" ".join(map(str, [seed, *seats])))
                meta.append(dict(seed=seed, source=[row["seed"], row["seq"]], mode=mode,
                                 arm=arm, seats=seats))
    with tempfile.TemporaryDirectory(prefix="ideas58-") as temp:
        native_rows = invoke(bridge, "club", temp, requests)
    roots, answers = {}, {}
    for line, info in zip(native_rows, meta, strict=True):
        initial, attempts, bookings, attended, end = line.split()
        count, yes, met = map(int, (attempts, bookings, attended))
        check(0 <= met <= yes <= count == 6 - info["seats"].count(-1), "false meeting")
        check(roots.setdefault(info["seed"], initial) == initial, "different starting world")
        key = (info["seed"], tuple(info["seats"]))
        check(answers.setdefault(key, line) == line, "club A/A mismatch")
        info.update(initial=initial, attempts=count, booked=yes, attended=met, end=end)
    return meta


def run(exe, bridge, seeds, dev):
    records, journals = [], []
    for seed in seeds:
        with world(exe, seed) as db:
            journal, cases = read(db, seed, dev)
            journals.append(journal)
            records.extend(freeze(cases, db, bridge))
            print(f"{seed}: {len(cases)}", flush=True)
    check(len(records) == sum(j["selected"] for j in journals), "dropped scenarios")
    frozen = digest(records)
    for row in records:
        assess(row)
    return dict(base=BASE, development=dev, offer_hash=frozen, logs=journals, cases=records,
                meetings=meetings(records, bridge))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True, help="a new, non-existing folder")
    ap.add_argument("--target-dir", type=Path, default=Path(os.environ.get("CARGO_TARGET_DIR",
                                                                         ROOT / "target")))
    ap.add_argument("--dev", action="store_true", help="development worlds, not the holdout")
    args = ap.parse_args()
    check(not args.out.exists(), "use a fresh output folder")
    with tempfile.TemporaryDirectory(prefix="ideas58-") as tmp:
        exe, bridge = native(args.target_dir.resolve(), tmp)
        data = run(exe, bridge, DEV if args.dev else TEST, args.dev)
    from report import write
    write(data, args.out)


if __name__ == "__main__":
    main()
