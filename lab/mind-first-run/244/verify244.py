"""Offline decision receipt for the pinned 244 review. No provider client or writer."""
import argparse
import hashlib
import json
import subprocess
import sys

BASE = "0c489d9a5208e2b533baa528bb492a052d0966ab"
PINS = {
    "234": "0ef6de0613cd7eaae858d6bc3db954500307cfec",
    "235": "f679768bdafa25647ccbf1610b10144d36ec92fb",
    "236": "4840ee6be0faa34f67b94b170c31c7c0e3aba914",
    "242": "ef29abf3a29e851dec0d820b1c6336c1b2439766"
}
INPUTS = {
    "235/README.md": "5281cbb1446a7298a8dc28a4436e94099a39e7e833ae35f61ff3dba2cd956f09",
    "234/evidence/attempts.jsonl": "64119850ae320eda2ad66bfd3255bb1bc273d9357aaa969e5e5492a54008124a",
    "234/evidence/summary.json": "195726f1e3a99dfed7abc1acc3d770f169e683cffaf4897b1b8019bff036d4e2",
    "234/evidence/replay.json": "26f960f00ef601fcb8af683bc3c54066f3fc60aa412cb3ce57cfc3eb174fc376",
    "236/job244.json": "6678470b0bb8824d80aeeed528a226b8741dfc5fb5326c0ef5067b9ca24143fb",
    "236/run236.py": "8f8a3ee59553d11a4ed7c96930e70003682df2677deb5d4a87aed163821175fd",
    "242/admission.json": "6d51be3e7ad9137bd37b93575b02d1e062a3059585499c1f57e953ce91fdcbaa"
}
RUN = "236/run236.py"
REVIEW = "242/admission.json"
ROWS = "234/evidence/attempts.jsonl"
MODEL = "Qwen/Qwen3-4B-Instruct-2507"
Q4 = "Qwen3-4B-Instruct-2507.Q4_K_M@free"
REV = "cdbee75f17c01a7cc42f958dc650907174af0554"
Q4_REV = "a06e946bb6b655725eafa393f4a9745d460374c9"
NEXT = ("Obtain separate approval to connect a protected, read-only preflight operator "
        "in AI-World-Training; the installed identity check cannot deliver "
        "account-scoped, provider-attested constraints. This is not a job submission.")
UNKNOWN = sorted("approved_full_wire_digest current_account_and_unused_intent "
                 "device_count_and_effective_server_timeout independent_download_digests "
                 "official_pinned_kaggle_asset private_isolated_destination "
                 "remaining_gpu_quota runtime_image unmodified_approved_transport "
                 "version_to_compute_session_and_cancellation zero_price_no_auto_renew".split())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(buf):
    return hashlib.sha256(buf).hexdigest()


def source_map(raw):
    def unique(items):
        result = {}
        for k, v in items:
            require(k not in result, "duplicate input name")
            result[k] = v
        return result
    require(len(raw) <= 131072, "source bundle too large")
    supplied = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(supplied, dict) and all(isinstance(v, str) for v in supplied.values()),
            "source map")
    return {k:v.encode() for k,v in supplied.items()}


def get_blobs():
    # Read known, immutable Git blobs only; no remotes/replacements/lazy fetch.
    return {k: subprocess.run(
        ["git", "--no-lazy-fetch", "--no-replace-objects", "cat-file", "blob",
         PINS[k.split("/")[0]] + ":lab/mind-first-run/" + k],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout for k in INPUTS}


def objects(art):
    require(set(art) == set(INPUTS), "source set")
    for k, h in INPUTS.items():
        require(sha(art[k]) == h, "digest mismatch: " + k)
    return analyze(art)


def analyze(art):
    review = json.loads(art[REVIEW])
    spec = json.loads(art["236/job244.json"])
    require(review["brief"] == BASE and all(review["pins"][i] == PINS[i] for i in
            ("234", "235", "236")), "stale review pins")
    require(review["schema"] == "aiworld-242/v1" and review["external_admitted"] is False
            and review["verdict"] == "NO_SUBMIT", "review is not this negative decision")
    unknown = sorted(k for k, v in review["facts"].items() if v is None)
    require(unknown == UNKNOWN, "changed provider evidence; review again")
    require(sha(art[RUN]) == spec["package_sha256"] == review["code"]["runner_sha256"] and
            len(art[RUN]) == spec["source_utf8_bytes"] == review["code"]["bytes"], "package")
    require((spec["model"], spec["model_revision"], spec["resources"]["requested_dtype"])
            == (MODEL, REV, "float16") and spec["submit_enabled"] is False, "profile")
    require(spec["input_attachment"]["version_id"] is None, "unexpected asset change")
    ids = {c["id"] for c in review["code"]["cases"]}
    rows = [json.loads(line) for line in art[ROWS].splitlines()]
    require(len(ids) == len(rows) == spec["primary_limit"] == 12 and
            {r["case_id"] for r in rows} == ids and len({r["attempt_id"] for r in rows}) == 12,
            "case coverage")
    require(all(r["actor"] == "real_model" and r["method_id"] == Q4 and
            r["model_revision"] == Q4_REV and r["environment"] == "lab" and
            r["fallback_for"] is None and r["repeat"] == 0 and
            isinstance(r["raw_output"], str) and r["raw_output"].strip() for r in rows),
            "not 12 primary Q4 texts")
    summary = json.loads(art["234/evidence/summary.json"])
    replay = json.loads(art["234/evidence/replay.json"])
    require(summary["cases"] == 12 and summary["external_jobs"] == summary["gpu_seconds"] == 0
            and sum(x["raw_nonempty"] for x in summary["languages"].values()) == len(rows)
            and replay["same_raw_outputs"] == 12 and replay["counted_as_primary"] is False,
            "CPU evidence discrepancy")
    return {
        "schema": "aiworld-244/blocked-v1", "status": "blocked", "verdict": "NO_SUBMIT",
        "base": BASE, "inputs_at": PINS, "runner_sha256": sha(art[RUN]),
        "owner_permission": "conditional; one private, strictly free run after positive review",
        "authoritative_intent_status": None, "attempt_consumed_by_this_task": False,
        "intent_reserved_by_this_task": False, "automatic_resubmit": False,
        "by_244": {"provider_calls": 0, "submissions": 0, "retries": 0, "generations": 0,
                   "remaining_of_12_unperformed": 12, "gpu_seconds": 0, "spend_usd": 0},
        "provider": {"quota_remaining": None, "metered_gpu_seconds": None, "charge": None,
                     "version_id": None, "session_id": None, "result_files": []},
        "comparison": {"requested": "Kaggle/full weights/float16", "remote_primary": 0,
                       "available": "CPU/GGUF/Q4_K_M", "cpu_primary": len(rows),
                       "cpu_strict_invalid": sum(r["status"] == "invalid" for r in rows),
                       "shared_case_ids": len(ids), "source_sha": PINS["234"],
                       "source": "lab/mind-first-run/" + ROWS, "automatic_rerun": False,
                       "gpu_quality": None, "game_events_by_244": 0},
        "unverified": unknown, "first_missing_action": NEXT,
    }


def tests(art):
    original = objects(art)
    require(objects(art) == original, "non-idempotent replay")
    require(original["by_244"]["submissions"] == 0 and
            original["provider"]["charge"] is None and original["comparison"]["cpu_primary"] == 12
            and original["comparison"]["remote_primary"] == 0, "ledger/profile mixup")
    count = 2
    def reject(fn, reason):
        nonlocal count
        try:
            fn()
        except ValueError as e:
            require(str(e) == reason, "unexpected failure: " + str(e))
            count += 1
            return
        raise AssertionError("mutation accepted: " + reason)
    reject(lambda: source_map(b'{"x":"one","x":"two"}'), "duplicate input name")
    reject(lambda: source_map(b" " * 131073), "source bundle too large")
    reject(lambda: source_map(b'{"x":null}'), "source map")
    for k in INPUTS:
        reject(lambda: objects({**art, k:art[k] + b"x"}), "digest mismatch: " + k)
    reject(lambda: objects({k:v for k,v in art.items() if k != ROWS}), "source set")
    # Bypass the digest layer *in tests* to verify semantic checks independently.
    def edited(file, fn):
        obj = json.loads(art[file])
        fn(obj)
        return {**art, file:json.dumps(obj).encode()}
    for f, why in [
        (lambda d:d["pins"].update({"235":"0"*40}), "stale review pins"),
        (lambda d:d.update(external_admitted=True), "review is not this negative decision"),
        (lambda d:d["facts"].update(zero_price_no_auto_renew=True), "changed provider evidence; review again")
    ]:
        reject(lambda: analyze(edited(REVIEW, f)), why)
    reject(lambda: analyze(edited("236/job244.json", lambda d:d.update(submit_enabled=True))), "profile")
    reject(lambda: analyze(edited("236/job244.json", lambda d:d.update(package_sha256="0"*64))), "package")
    for f, why in [
        (lambda rows:rows.__setitem__(0, rows[1]), "case coverage"),
        (lambda rows:rows[0].update(raw_output=" "), "not 12 primary Q4 texts"),
        (lambda rows:rows[0].update(method_id="Kaggle/full/float16"), "not 12 primary Q4 texts"),
        (lambda rows:rows[0].update(repeat=1), "not 12 primary Q4 texts"),
    ]:
        rows = [json.loads(l) for l in art[ROWS].splitlines()]
        f(rows)
        reject(lambda: analyze({**art, ROWS:b"\n".join(json.dumps(r).encode() for r in rows)}), why)
    reject(lambda: analyze(edited("234/evidence/replay.json", lambda d:d.update(counted_as_primary=True))),
           "CPU evidence discrepancy")
    return count


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stdin", action="store_true", help="UTF-8 JSON map of exact source texts")
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()
    try:
        if args.stdin:
            raw = sys.stdin.buffer.read(131073)
            art = source_map(raw)
        else:
            art = get_blobs()
        if args.self_test:
            print(f"{tests(art)} offline checks passed")
            return 0
        print(json.dumps(objects(art), ensure_ascii=False, indent=2, sort_keys=True))
        return 2  # Valid negative receipt, not an invitation to retry.
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError):
        print("Evidence rejected or unavailable; NO_SUBMIT.", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
