"""Offline custodian control. No uploader, inference, secret generator or export."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata


class Stop(ValueError):
    pass


def need(test):
    if not test:
        raise Stop()


def exact(obj, names):
    need(isinstance(obj, dict) and set(obj) == set(names.split()))


def nodups(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs))
    return obj


def parse(raw):
    return json.loads(raw, object_pairs_hook=nodups, parse_constant=lambda _: need(False))


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
                      sort_keys=True).encode()


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def fmt(x, pattern):
    need(isinstance(x, str) and re.fullmatch(pattern, x))


def ident(x):
    fmt(x, r"[a-z0-9][a-z0-9_-]{0,95}")


def line(x):
    need(isinstance(x, str) and 0 < len(x.strip()) <= 32768)


def norm(s):
    return " ".join(re.findall(r"[^\W\d_]+|#", re.sub(r"\d+", "#", unicodedata.normalize(
        "NFKC", s).casefold()), flags=re.UNICODE))


def features(s):
    words = norm(s).split()
    need(bool(words))
    return " ".join(words), set(zip(words, words[1:]))


def similar(a, b):
    if a[0] == b[0]:
        return True
    u, v = a[1], b[1]
    return bool(u and v) and 4 * len(u & v) >= 3 * len(u | v)


def at(obj, dotted):
    for k in dotted.split("."):
        obj = obj[k]
    line(obj)
    return obj


PINS = {"old_train": ("9340350649847699e55991dfde364b8c8b67452f",
                      "200aec4cfdbcb8c9fb4e78ff30779e0e568bfb1ce933a2b2da8ca8a09a0bf413"),
        "old_dev": ("9340350649847699e55991dfde364b8c8b67452f",
                    "11bf757886e35d64622c6f1ffa07b9db176504e727cf8cf1172084ca85cf8436")}
REQUIRED = {"old_train", "old_dev", "open_probes", "legacy_material", "open_benchmark",
            "new_train", "new_dev"}
CHECKS = {"separate_accounts", "trainer_denied", "no_shared_admin_ci_or_backup",
          "manifests_complete", "no_shared_logging_or_network", "frozen_before_training"}
DIM = "family mechanism constraints evidence outcome"
POLICY = "private-control/v2;family-story-functional-review;retired-only;min20;deciles"


class Vault:
    def __init__(self, path, approved_sources, approved_plan):
        fmt(approved_sources, "[0-9a-f]{64}")
        self.approved_sources = approved_sources
        fmt(approved_plan, "[0-9a-f]{64}")
        self.approved_plan = approved_plan
        self.root = Path(path)
        need(self.root.is_absolute() and self.root.resolve(strict=True) == self.root)
        s = self.root.stat()
        need(s.st_uid == os.getuid() and stat.S_ISDIR(s.st_mode) and s.st_mode & 0o077 == 0)
        need(all(not (p / ".git").exists() for p in (self.root, *self.root.parents)))

    def read(self, name):
        fmt(name, r"[a-z0-9][a-z0-9_.-]{0,100}")
        with os.fdopen(os.open(self.root / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            s = os.fstat(f.fileno())
            need(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and
                 s.st_mode & 0o077 == 0 and s.st_nlink == 1)
            return f.read()

    def once(self, name, data):
        try:
            fd = os.open(self.root / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            need(self.read(name) == data)
        else:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            d = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(d)
            finally:
                os.close(d)

    def obj(self, name):
        return parse(self.read(name))


def taxonomy(obj):
    exact(obj, DIM)
    for v in obj.values():
        ident(v)


def candidates(v):
    """Recompute byte coverage every time, including reviews and final release."""
    plan = v.obj("evaluation-plan.json")
    exact(plan, "policy_sha256 selection_rule_sha256")
    for value in plan.values():
        fmt(value, "[0-9a-f]{64}")
    need(hmac.compare_digest(digest(canonical(plan)), v.approved_plan))
    m = v.obj("inventory.json")
    exact(m, "policy custody inventory_complete catalogs sources")
    need(m["policy"] == POLICY and m["inventory_complete"] is True)
    guard = v.obj("custody.json")
    exact(guard, "checks evidence reviewers custodian")
    need(set(guard["checks"]) == CHECKS and all(a is True for a in guard["checks"].values()))
    fmt(guard["evidence"], "[0-9a-f]{64}")
    for who in [guard["custodian"], *guard["reviewers"]]:
        ident(who)
    need(isinstance(guard["reviewers"], list) and len(guard["reviewers"]) == 2 and
         len(set([guard["custodian"], *guard["reviewers"]])) == 3)
    need(digest(canonical(guard)) == m["custody"])
    secret = v.read("nonce.bin")
    need(len(secret) == 32)
    cases = v.obj("cases.json")
    need(isinstance(cases, list) and bool(cases))
    seen = set()
    for c in cases:
        exact(c, "id taxonomy ru uk rubric_ru rubric_uk")
        ident(c["id"])
        need(c["id"] not in seen)
        seen.add(c["id"])
        taxonomy(c["taxonomy"])
        for k in ["ru", "uk", "rubric_ru", "rubric_uk"]:
            line(c[k])
        need(norm(c["ru"]) != norm(c["uk"]))
    sources = m["sources"]
    # Independent release desk supplies this digest out-of-band, without cases, taxonomy or ballots.
    need(digest(canonical(sources)) == v.approved_sources)
    need(isinstance(sources, list) and REQUIRED <= {s["role"] for s in sources})
    need(len({s["file"] for s in sources}) == len(sources))
    need(len({s["sha256"] for s in sources}) == len(sources))
    need(isinstance(m["catalogs"], dict) and m["catalogs"])
    found, public = set(), set()
    private = [(c, [features(c["ru"]), features(c["uk"])]) for c in cases]

    def reject_twin(a, b):
        # Shared family or the SAME four-dimensional functional pattern is disqualifying.
        need(a["family"] != b["family"] and
             any(a[k] != b[k] for k in ("mechanism", "constraints", "evidence", "outcome")))

    for i, (c, views) in enumerate(private):
        for other, their_views in private[:i]:
            reject_twin(c["taxonomy"], other["taxonomy"])
            need(not any(similar(a, b) for a in views for b in their_views))
    for src in sources:
        exact(src, "file role revision sha256 count family_path text_path")
        fmt(src["file"], r"[a-z0-9_-]+\.jsonl")
        ident(src["role"])
        fmt(src["revision"], "[0-9a-f]{40}")
        fmt(src["sha256"], "[0-9a-f]{64}")
        if src["role"] in PINS:
            need(src["family_path"] == "family_id" and src["text_path"] == "observation")
            need((src["revision"], src["sha256"]) == PINS[src["role"]])
        for k in ("text_path", "family_path"):
            fmt(src[k], r"[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*")
        raw = v.read(src["file"])
        need(digest(raw) == src["sha256"] and type(src["count"]) is int and src["count"] > 0)
        rows = raw.splitlines()
        need(len(rows) == src["count"])
        for row in rows:
            r = parse(row)
            label = at(r, src["family_path"])
            fam = src["file"] + ":" + label
            if fam not in found:
                t = m["catalogs"][fam]
                taxonomy(t)
                for c, _ in private:
                    reject_twin(c["taxonomy"], t)
                found.add(fam)
            public.add(norm(at(r, src["text_path"])))
    need(found == set(m["catalogs"]))
    for s in public:
        view = features(s.replace("#", "0"))
        need(not any(similar(view, a) for _, views in private for a in views))
    # Secret-keyed whole-inventory commitment: no per-item, family or answer hashes exported.
    payload = [POLICY, digest(Path(__file__).read_bytes()), m, guard, cases, plan]
    seal = hmac.new(secret, canonical(payload), hashlib.sha256).hexdigest()
    pairs = {(a["id"], "open", f) for a in cases for f in found}
    pairs.update((a, "private", b) for i, a in enumerate(sorted(seen)) for b in sorted(seen)[i + 1:])
    return seal, pairs, seen, guard, plan


def run(v, mode, approved_selection=None, approved_retirement=None):
    seal, expected, roots, guard, plan = candidates(v)
    if mode == "prepare":
        # Internal ballot link only. Not a result and not a trusted timestamp.
        return {"private_review_binding": seal}
    reviews = v.obj("reviews.json")
    exact(reviews, "seal ballots")
    need(reviews["seal"] == seal and isinstance(reviews["ballots"], dict) and
         set(reviews["ballots"]) == set(guard["reviewers"]))
    for ballot in reviews["ballots"].values():
        need(isinstance(ballot, list))
        items = set()
        for row in ballot:
            exact(row, "case kind against decision")
            need(row["decision"] == "distinct")
            items.add((row["case"], row["kind"], row["against"]))
        need(len(items) == len(ballot) and items == expected)
    receipt = hmac.new(v.read("nonce.bin"), canonical(["freeze-v2", seal, reviews]), hashlib.sha256).hexdigest()
    if mode == "freeze":
        v.once("frozen.lock", canonical(receipt))
        return {"version": 2, "commitment": receipt}
    need(mode in {"register-selection", "retired-summary"})
    need(v.read("frozen.lock") == canonical(receipt))

    # This pin must arrive through the independent selection desk, not from the grade packet.
    fmt(approved_selection, "[0-9a-f]{64}")
    selected = v.obj("selection.json")
    exact(selected, "commitment plan_sha256 policy_sha256 selection_rule_sha256 model_sha256 selection_evidence_sha256")
    need(hmac.compare_digest(digest(canonical(selected)), approved_selection))
    need(selected["commitment"] == receipt and selected["plan_sha256"] == v.approved_plan)
    need(all(selected[key] == value for key, value in plan.items()))
    for key in ("model_sha256", "selection_evidence_sha256"):
        fmt(selected[key], "[0-9a-f]{64}")
    if mode == "register-selection":
        v.once("selection.lock", canonical(approved_selection))
        return {"outcome": "selection-registered"}
    need(v.read("selection.lock") == canonical(approved_selection))

    # The independent grading desk seals the complete retirement packet, including every verdict.
    # This rejects substituted grades even when all the copied provenance fields are correct.
    fmt(approved_retirement, "[0-9a-f]{64}")
    grades = v.obj("retired.json")
    exact(grades, "commitment retired selection_sha256 plan_sha256 model_sha256 policy_sha256 "
                  "selection_rule_sha256 grading_evidence_sha256 grades")
    need(hmac.compare_digest(digest(canonical(grades)), approved_retirement))
    need(grades["retired"] is True and grades["selection_sha256"] == approved_selection)
    for key in ("commitment", "plan_sha256", "model_sha256", "policy_sha256", "selection_rule_sha256"):
        need(grades[key] == selected[key])
    fmt(grades["grading_evidence_sha256"], "[0-9a-f]{64}")
    need(isinstance(grades["grades"], dict) and set(grades["grades"]) == roots and len(roots) >= 20)
    values = list(grades["grades"].values())
    need(all(x is None or type(x) is bool for x in values))
    # No repeated improvements to the same panel's released evidence, even after an incomplete result.
    v.once("retirement.lock", canonical(hmac.new(v.read("nonce.bin"), canonical(grades), hashlib.sha256).hexdigest()))
    # Suppress content quality rather than converting absences into wrong judgments.
    if any(x is None for x in values):
        return {"outcome": "incomplete"}
    band = min(9, 10 * sum(values) // len(values))
    return {"outcome": "retired", "percent_band": [band * 10, (band + 1) * 10]}


def main(args):
    try:
        arity = {"prepare": 4, "freeze": 4, "register-selection": 5, "retired-summary": 6}
        need(bool(args) and len(args) == arity.get(args[0]))
        print(canonical(run(Vault(*args[1:4]), args[0], *args[4:])).decode())
        return 0
    except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError, RecursionError, OverflowError):
        # Never echo data, path, exception text, counts, near matches or private identifiers.
        print('{"outcome":"blocked"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
