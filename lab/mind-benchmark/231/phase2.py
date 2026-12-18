"""Independent phase-2 counter for pinned, public AI World lab artifacts."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess


CANDIDATE = "3ceb42cbfc29505d86734768a8e5f1b2e3ca8c20"
BASE = "ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
HEX = re.compile(r"[a-f0-9]{40}\Z")
WORDS = {"intent", "first_step", "rationale"}
STATES = {"ok", "abstained", "timeout", "invalid", "error", "blocked"}
COVERAGE = {"pass", "fail", "inconclusive", "unrun", "unimplemented", "blocked"}


def require(condition, info):
    if not condition:
        raise ValueError(info)


def decode(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            require(k not in result, "duplicate JSON key")
            result[k] = v
        return result

    def constant(token):
        raise ValueError("nonfinite JSON: " + token)

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def load(path):
    return decode(path.read_bytes())


def jsonl(path):
    return [decode(line) for line in path.read_bytes().splitlines()]


def stable_hash(obj):
    b = json.dumps(obj, sort_keys=True, ensure_ascii=False,
                   separators=(",", ":"), allow_nan=False).encode("utf8")
    return hashlib.sha256(b).hexdigest()


def git(repo, *args):
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(repo), *args])


def verify_tree(repo, directory, rev, sub):
    """Check raw published filenames and Git blob identities before counting."""
    require(HEX.fullmatch(rev), "revision is not an exact SHA")
    require(git(repo, "rev-parse", rev + "^{commit}").decode().strip() == rev, "revision")
    rows = git(repo, "ls-tree", "-rz", f"{rev}:{sub}").split(b"\x00")[:-1]
    expected = {}
    for row in rows:
        meta, name = row.split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split()
        require(mode in {"100644", "100755"} and kind == "blob", "nonregular source")
        name = name.decode("utf8")
        require(name not in expected and not Path(name).is_absolute()
                and ".." not in Path(name).parts, "unsafe path")
        expected[name] = oid
    actual = set()
    require(directory.is_dir() and not directory.is_symlink(), "source directory")
    for p in directory.rglob("*"):
        require(not p.is_symlink(), "symlink in source")
        if p.is_file():
            name = p.relative_to(directory).as_posix()
            require(name in expected, "unexpected file: " + name)
            data = p.read_bytes()
            oid = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            require(oid == expected[name], "blob mismatch: " + name)
            actual.add(name)
        else:
            require(p.is_dir(), "nonregular materialized source")
    require(actual == expected.keys() and actual, "missing files")
    return len(actual)


def index(records, get_key, label):
    result = {}
    for row in records:
        key = get_key(row)
        require(key not in result, "duplicate " + label)
        result[key] = row
    return result


def trial_key(r):
    return r["run_id"], r["case_id"], r["method_id"], r["repeat"]


def text_field(value, length=2000):
    return type(value) is str and bool(value.strip()) and len(value) <= length


def validate_trial(row):
    require(all(text_field(row[k], 256) for k in
                ("run_id", "case_id", "method_id", "attempt_id", "model_revision")), "trial identity")
    require(all(type(row[k]) is int and row[k] >= 0 for k in ("repeat", "seed")), "trial counter")
    t = row["latency_ms"]
    require(type(t) in {float, int} and math.isfinite(t) and t >= 0, "bad latency")
    require(row["cost"] == {"currency": "USD", "minor": 0} and
            type(row["cost"]["minor"]) is int, "unexpected cost")
    status, raw, normalized = (row[k] for k in ("status", "raw_output", "output"))
    require(status in STATES, "unknown trial status")
    if status in {"ok", "abstained"}:
        require(type(normalized) is dict and WORDS | {"abstain"} == normalized.keys()
                and all(text_field(normalized[k]) for k in WORDS)
                and normalized["abstain"] is (status == "abstained"), "invalid normalized success")
        require(text_field(raw, 16384) and decode(raw) == normalized
                and type(decode(raw)["abstain"]) is bool, "raw/normalized mismatch")
    else:
        require(normalized is None, "normalization attached to failure")
    if status == "blocked":
        require(raw is None and row["event_refs"] == [], "executed blocked trial")
    require(row["fallback_for"] is None, "substitute in primary")
    require(row["actor"] in {"rules", "real_model", "fixture"} and row["environment"] == "lab",
            "out-of-scope primary trial")
    if row["actor"] == "real_model":
        require(status == "blocked", "real-model execution out of scope")


def screen(plans, attempts, public, full):
    p = index(plans, trial_key, "plan identity")
    a = index(attempts, trial_key, "trial identity")
    case = index(public, lambda x: x["case_id"], "case id")
    index(attempts, lambda x: x["attempt_id"], "attempt id")
    require(a.keys() <= p.keys() and (not full or p.keys() == a.keys()), "attempt denominator")
    require({k[1] for k in p} <= case.keys(), "unknown scheduled case")
    methods, actors = defaultdict(Counter), Counter()
    for k, row in a.items():
        validate_trial(row)
        prior = p[k]
        require(all(prior[x] == row[x] for x in ("seed", "environment", "actor", "adapter_sha256"))
                and prior["revision"] == row["model_revision"], "trial origin mismatch")
        methods[k[2]][row["status"]] += 1
        actors[row["actor"]] += 1
    return {
        "planned": len(p), "primary_rows": len(a), "missing_rows": len(p.keys() - a.keys()),
        "statuses": dict(Counter(x["status"] for x in attempts)),
        "methods": {k: dict(v) for k, v in methods.items()}, "actors": dict(actors),
        "cases": len(case), "families": len({x["family_id"] for x in public}),
        "languages": dict(Counter(x["language"] for x in public)),
        "variants": sorted({x["variant"] for x in public}),
        "complete_unblocked_full_weight_pairs": 0,
    }


def observed_delivery(e, bindings):
    """Derive a completed first message from state, not a verdict label."""
    b = bindings[e["case_id"]]
    old, new = e["before"], e["after"]
    require(e["family_id"] == b[1] and e["seed"] == old["seed"] == new["seed"] and
            old["clock"] == new["clock"] and old["seed"] == int(e["case_id"][:8], 16),
            "world origin")
    if len(e["events"]) != 1 or e["executed_by"] != "fixture" or b[4] in {
        "plan", "physical", "rental",
    } or e["response"]["abstain"] or not text_field(e["response"]["first_step"]):
        return False
    ev = e["events"][0]
    if ev["subject"] != 1 or ev["kind"] != "action_resolved" or ev["t"] != old["clock"]:
        return False
    pay = ev["payload"]
    acts = pay["actions"]
    proposed = e["response"]["first_step"]
    approved = ("Сверю точку встречи у хранителя ключа.", "2628ddd3a731906e9ef0")
    delivered = b[5][1] if (proposed, e["case_id"]) == approved else proposed
    if pay["id"] != 1 or pay["intent"] != proposed or delivered not in b[5] or len(acts) != 1:
        return False
    action = acts[0]
    prim = action["primitive"]
    if action["ok"] is not True or prim != {"kind": "message", "to": 2, "text": delivered}:
        return False
    a = index(old["actors"], lambda x: x["id"], "actor before")
    z = index(new["actors"], lambda x: x["id"], "actor after")
    if set(a) != {1, 2, 3, 4} or a.keys() != z.keys():
        return False
    if any(a[i]["cash"] != z[i]["cash"] or a[i]["plans"] != z[i]["plans"] for i in a):
        return False
    changed = [i for i, x in a.items() if x["inbox"] != z[i]["inbox"]]
    messages = [(i, x) for i, x in action["effects"] if x["type"] == "message"]
    other_ok = all(i in {1, 2} and x["type"] in {"message", "relation", "life"}
                   and (x["type"] != "life" or x["record"]["change"] == "tie")
                   for i, x in action["effects"])
    return (changed == [2] and
            z[2]["inbox"] == a[2]["inbox"] + [{"from": 1, "at": old["clock"], "text": delivered}]
            and z[1]["sent"] - a[1]["sent"] == 1 and z[2]["received"] - a[2]["received"] == 1
            and messages == [(1, {"type": "message", "to": 2, "text": delivered})] and other_ok)


def world(records, scores, cases):
    r = index(records, lambda x: x["world_ref"], "world result")
    s = index(scores, lambda x: x["evidence_ref"], "world score")
    b = {x[0]: x for x in cases}
    require(r.keys() == s.keys(), "world score denominator")
    choices = {k for k, row in r.items() if observed_delivery(row, b)}
    require(all(s[k]["pass"] is (k in choices) and s[k]["case_id"] == r[k]["case_id"]
                for k in r), "world score contradicted by journal")
    return {"records": len(r), "families": len({x["family_id"] for x in records}),
            "with_events": sum(bool(x["events"]) for x in records),
            "deliveries_from_raw_state": len(choices),
            "scored_without_complete_delivery": len(r) - len(choices),
            "provenance": dict(Counter(x["executed_by"] for x in records)),
            "observed_tags_crosschecked_against_score": dict(Counter(x["observed"] for x in records)),
            "real_weight_runs": 0}


def ballots(folder):
    """Only use a freshly generated, known synthetic trial; no real key paths."""
    keeper = load(folder / "keeper.json")
    require({x["case_id"] for x in keeper["source"]["cases"]} == {
        f"{area}-{i:02d}" for area in ("voice", "news", "world", "player") for i in (1, 2)
    }, "not the known public synthetic fixture")
    anchors = load(folder / "anchors.json")
    require(stable_hash(keeper) == anchors["key"], "keeper commitment")
    roles = ("one", "two", "three")
    decoded = []
    for j, role in enumerate(roles, 1):
        deck = load(folder / f"deck{j}.json")
        seal = load(folder / f"sealed{j}.json")
        require(stable_hash(deck) == seal["deck"] and stable_hash(seal) == anchors[role],
                "deck/vote commitment")
        cards = index(deck["cards"], lambda r: r["ticket"], "card ticket")
        votes = index(seal["votes"], lambda r: r["ticket"], "vote ticket")
        schedule = index(keeper["schedule"][role], lambda r: r["ticket"], "schedule ticket")
        require(cards.keys() == votes.keys() and cards.keys() <= schedule.keys(), "ballot denominator")
        rows = {}
        for k, ballot in votes.items():
            ent = schedule[k]
            case, mirror, left = (ent[x] for x in ("case", "mirror", "left"))
            fixture = keeper["source"]["cases"][case]
            right = "a" if left == "b" else "b"
            require(cards[k]["left"] == fixture["answers"][left]["text"] and
                    cards[k]["right"] == fixture["answers"][right]["text"], "card changed")
            require((case, mirror) not in rows, "duplicate primary/mirror")
            choice = ballot["choice"]
            require(choice in {"left", "right", "tie", "both_bad", "decline"}, "unknown vote")
            rows[case, mirror] = {"left": left, "right": right}.get(choice, choice)
        decoded.append(rows)
    n = len(keeper["source"]["cases"])
    one, two, third = decoded
    require(all(r.keys() == {(i, m) for i in range(n) for m in (0, 1)} for r in (one, two)),
            "primary deck coverage")
    disputed = {i for i in range(n) if one[i, 0] != two[i, 0]}
    require(third.keys() == {(i, 0) for i in disputed}, "wrong third referrals")
    finished = Counter()
    agreement = Counter()
    labels = {"a", "b", "tie", "both_bad", "decline"}
    left_count, right_count = Counter(), Counter()
    for i in range(n):
        a, b = one[i, 0], two[i, 0]
        left_count[a] += 1
        right_count[b] += 1
        agreement[a + "/" + b] += 1
        t = third.get((i, 0))
        finished[a if a == b else t if t in {a, b} and t != "decline" else "unresolved"] += 1
    chance = sum(left_count[x] * right_count[x] for x in labels) / (n * n)
    raw = (n - len(disputed)) / n
    return {"primary_rows_including_mirrors": len(one) + len(two), "cases": n,
            "primary_agreements": n - len(disputed), "third_referrals": len(third),
            "mirror_consistency": [sum(r[i, 0] == r[i, 1] for i in range(n)) for r in (one, two)],
            "cohen_kappa": (raw - chance) / (1 - chance) if chance < 1 else None,
            "agreement_cells": dict(agreement), "verdict_counts": dict(finished),
            "human_votes_verified": 0, "sent_to_people": False}


def cpu_fixture(report):
    t = report["trial"]
    require(report["actor"] == "fixture" and report["environment"] == "lab.cpu"
            and report["full_model_quality"] is None and report["approved_for_training"] is False
            and report["gpu_peak"] is None and report["gpu_time"] is None
            and report["validation_used_for_updates"] is False, "training scope escalation")
    require(t["logit_delta"] > 0 and t["reload_delta"] == 0 and t["zero_delta"] == 0
            and report["resume_exact"] is True, "CPU plumbing did not reproduce")
    return {k: t[k] for k in ("step", "seen_rows", "trainable", "validation_n",
                               "logit_delta", "reload_delta")} | {"resume_exact": True}


def miniature(measured):
    g = measured["game"]
    require(g["originals"] == len(measured["pre-fallback"]) and g["remote_jobs"] == 0
            and g["raw_before_fallback"] is True and g["isolated_copy"] is True
            and g["parent_reopened"] is True, "game provenance")
    require(g["provider_http_codes"] == [422] and g["game_valid"] == 0
            and g["additional_calls_in_mock"] == 0 and g["simulation"] == {"http_status": 500}
            and g["after_no_models"]["from"] < g["after_no_models"]["to"], "game boundary")
    result = {}
    for mode in ("fp32", "qint8"):
        q = measured[mode]
        require(q["input_sha256"] == g["observation_sha256"], "unmatched input")
        for attempt in q["runs"]:
            require(type(attempt["game_valid"]) is bool and attempt["eos"] is False
                    and attempt["game_valid"] is False, "not the open rejected fixture")
        total = len(q["runs"])
        require(total == 1 + q["warm_n"] and total > 1, "inference denominator")
        result[mode] = {"cold": 1, "warm": total - 1, "invalid": total}
    require(measured["pre-fallback"][0]["token_ids"] == measured["fp32"]["runs"][0]["token_ids"],
            "live raw output disagrees with fp32")
    return {"desktop_originals": g["originals"], "provider_http_codes": g["provider_http_codes"],
            "simulator": g["simulation"], "rollback_from_to": [g["after_no_models"][k]
                                                              for k in ("from", "to")],
            "parent_reopened": True, "additional_calls_after_rollback": 0, **result}


def coverage(root, atlas_text):
    valid = {f"{s:02}.{i}" for s in range(1, 31) for i in range(1, 5)}
    atlas = []
    annual, stories = set(), set()
    for line in atlas_text.splitlines():
        if line.startswith("| "):
            col = line.split("|")[1].strip()
            if re.fullmatch(r"\d\d\.[1-4]", col):
                atlas.append(col)
            if col.startswith("[№"):
                m = re.match(r"\[№(\d+) ", col)
                if m:
                    annual.add(int(m[1]))
        if line.startswith("### ОПЫТ "):
            stories.add(line.split()[2])
    require(set(atlas) == valid and len(atlas) == len(valid), "invalid atlas inventory")
    require(annual == set(range(92, 192)) and stories == {f"{n:02}" for n in range(1, 9)},
            "invalid reference inventory")
    by_id, states, scopes = set(), Counter(), Counter()
    for n in range(208, 233):
        f = root / str(n) / "coverage.jsonl"
        if not f.exists():
            continue
        seen = index(jsonl(f), lambda x: x["check_id"], f"coverage in {n}")
        for key, row in seen.items():
            require(key in valid and row["state"] in COVERAGE, "invalid coverage row")
            by_id.add(key)
            states[row["state"]] += 1
            scopes[str(n)] += 1
    return {"atlas_ids": len(atlas), "annual_references": len(annual), "registered_stories": len(stories),
            "ids_with_at_least_one_record": len(by_id), "ids_without_record": len(valid - by_id),
            "states": dict(states), "rows_by_source": dict(scopes), "rows": states.total()}


def recount(repo, c, r, synthetic=None):
    custody = []
    verify_tree(repo, c, CANDIDATE, "lab/mind-benchmark/233")
    pin = load(c / "manifest.lock")
    require(pin["base"] == BASE and pin["repository"] == "maxbzd/AI-World", "wrong lock base")
    inputs = index(pin["inputs"], lambda x: x["task"], "task pin")
    require(inputs.keys() == set(range(208, 233)), "input pin denominator")
    index(pin["inputs"], lambda x: x["sha"], "source sha")
    index(pin["inputs"], lambda x: x["pr"], "source pr")
    for n, entry in inputs.items():
        require(entry["root"] == f"lab/mind-benchmark/{n}", "unexpected pinned root")
        custody.append(verify_tree(repo, r / str(n), entry["sha"], entry["root"]))
    custody.append(verify_tree(repo, r / "brief", BASE, "docs/mind-benchmark"))
    # No aggregated #233 totals read before this recount. #228 is author evidence with embedded
    # raw attempted generations; no approval is inferred from its observation fields.
    e209 = r / "209/evidence"
    e211 = r / "211/fixtures/bundle"
    read_screen = lambda p, full: screen(*(jsonl(p / (k + ".jsonl"))
                                        for k in ("plan", "attempts", "public")), full)
    wdata, wscores = (jsonl(r / "213" / f"{k}.jsonl") for k in ("evidence", "scores"))
    for k, records in (("evidence", wdata), ("scores", wscores)):
        require(jsonl(r / "232/inputs/213" / f"{k}.jsonl") == records[:2],
                "dashboard diverges from pinned samples")
    receipt = load(r / "210/offline-receipt.json")
    operator = load(r / "210/live-contract.json")
    require(receipt["real_remote_jobs"] == receipt["real_gpu_seconds"] == receipt["real_spend"] == 0
            and receipt["cloud_admission"] is False and operator["cloud_admission"] is False
            and operator["status"] == "DISABLED_UNVERIFIED", "operator is not an offline example")
    res = {
        "candidate_sha": CANDIDATE, "input_directories": len(inputs),
        "files_verified_in_supply": sum(custody),
        "open_209": read_screen(e209, True), "contract_211": read_screen(e211, False),
        "fixture_core_213": world(wdata, wscores, load(r / "213/cases.json")),
        "fixture_training_227": cpu_fixture(load(r / "227/evidence/profile-0.json")),
        "fixture_game_228": miniature(load(r / "228/evidence/measurements.json")),
        "coverage": coverage(r, (r / "brief/ATLAS.md").read_text(encoding="utf8")),
        "gates": {"remote": "not proven or launched", "model_quality": "not measured",
                  "human_quality": "not measured", "release": "not approved"},
        "declared_budget": {"external_usd": 0, "remote_jobs": 0},
    }
    if synthetic is not None:
        res["synthetic_ballots_231"] = ballots(synthetic)
    return res


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("supply", type=Path)
    parser.add_argument("--generated-synthetic-fixture", type=Path)
    a = parser.parse_args()
    try:
        result = recount(a.repo, a.candidate, a.supply, a.generated_synthetic_fixture)
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as err:
        parser.exit(2, f"REJECT {err}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
