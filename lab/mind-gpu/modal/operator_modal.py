"""Offline operator and dependency-injected Modal 1.7.1 wire boundary (no SDK imports)."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import time
from decimal import Decimal

CAPS = {"adapter_config.json": 1 << 20, "metrics.json": 1 << 20,
        "adapter_model.safetensors": 256 << 20}
META = "artifact_manifest.json"
SYNTHETIC_STATUS = "synthetic_fixture"
LEGACY_SYNTHETIC_STATUS = "synthetic"
BASE = "0c489d9a5208e2b533baa528bb492a052d0966ab"
EXAMPLE = {"base_model": {"repo_id": "fixture/tiny", "revision": "1" * 40},
           "data": {"train_sha256": "2" * 64, "validation_sha256": "3" * 64},
           "code_sha": BASE, "recipe_sha256": "4" * 64, "adapter_type": "lora"}
DEADLINE = 1800  # synthetic time budget; not a provider guarantee


class Refused(ValueError):
    pass


def insist(ok, reason):
    if not ok:
        raise Refused(reason)


def blob(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def decode(b):
    def unique(pairs):
        d = {}
        for k, v in pairs:
            insist(k not in d, "duplicate JSON key")
            d[k] = v
        return d
    def reject(_):
        raise Refused("nonfinite JSON")
    return json.loads(b.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject)


def identifier(x):
    return type(x) is str and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", x) is not None


def hexstr(x, n):
    return type(x) is str and re.fullmatch("[a-f0-9]{%d}" % n, x) is not None


def job_id(x):
    return type(x) is str and re.fullmatch(r"fc-[a-zA-Z0-9]{1,80}", x) is not None


def plan():
    # Scenario model only, not a quote or an upper bound: compute + retained data + egress.
    D = Decimal
    gpu, cpu, ram = D(".000206") * 1800, D(".0000131") * 2 * 1800, D(".00000222") * 8 * 1800
    storage, egress = D(".09") * 2, D(".04") * 1
    return {"provider": "modal", "mode": "live", "state": "NO_SUBMIT",
            "private": None, "required_private": True, "intent_id": None, "remote_job_id": None, "remote_session_id": None,
            "result_sha256": None, "actual_cost": None, "job_spec_sha256": None,
            "account_credit_remaining": None, "account_credit_expiry": None, "account_net_spend_cap": None,
            "forecast_gross_usd": {k: str(v) for k, v in [("gpu", gpu), ("cpu", cpu), ("ram", ram),
                                   ("storage", storage), ("egress", egress), ("total", gpu+cpu+ram+storage+egress)]},
            "assumptions": "1 L4, 2 physical cores, 8 GiB RAM, 1800 billed seconds, 2 GiB-month storage, 1 GiB egress; no regional premium or allowances assumed; not a ceiling",
            "blockers": ["owner requested preparation only", "no independently verified protected credit or zero net spend limit",
                         "no immutable private worker/rights/runtime limits or dedicated activity budget attested",
                         "no trusted per-job manifest digest/identity channel or positive independent audit"]}


def request(intent):
    insist(identifier(intent), "invalid intent id")
    return dict(EXAMPLE, run_id=intent, provider="modal", mode="synthetic", private=True,
                runtime_seconds=DEADLINE, replicas=1, retries=0)


class BoundCalls:
    """Internal ABI: no default client, environment lookup, deploy, or network-capable CLI wiring.
    Handles are supplied after caller admission; ONLY the fixture supplies them in this release.
    """
    def __init__(self, function, private_volume, call_by_id):
        self.function, self.volume, self.call_by_id = function, private_volume, call_by_id

    def submit_once(self, req):
        fc = self.function.spawn(req)
        insist(job_id(fc.object_id), "invalid call id; never resubmit")
        return fc.object_id

    def chunks(self, intent, call_id, name):
        insist(identifier(intent) and job_id(call_id) and name in {*CAPS, META}, "unsafe lookup")
        return self.volume.read_file(f"runs/{intent}/{call_id}/{name}")

    def cancel(self, cid):
        insist(job_id(cid), "invalid cancel target")
        self.call_by_id(cid).cancel(terminate_containers=False)


def copy_chunks(chunks, dest, max_bytes):
    digest, total = hashlib.sha256(), 0
    for chunk in chunks:
        insist(type(chunk) is bytes and 0 < len(chunk) <= max_bytes-total, "malformed/oversize stream")
        dest.write(chunk)
        total += len(chunk)
        digest.update(chunk)
    insist(total > 0, "empty artifact")
    return total, digest.hexdigest()


def validate_manifest(m, req):
    keys = {*EXAMPLE, "schema_version", "run_id", "measurements", "files"}
    insist(type(m) is dict and set(m) == keys and type(m["schema_version"]) is int and m["schema_version"] == 1,
           "unexpected manifest schema")
    for key in [*EXAMPLE, "run_id"]:
        insist(m[key] == req[key], "manifest/job binding: " + key)
    # Accept the canonical marker and the original offline marker only. Keep mode on
    # the provider receipt separate: neither status permits a live or verified result.
    insist(m["measurements"] in ({"status": SYNTHETIC_STATUS, "cost_status": "not_measured"},
                                  {"status": LEGACY_SYNTHETIC_STATUS, "cost_status": "not_measured"}),
           "fixture may not claim measured training or spend")
    rows = m["files"]
    insist(type(rows) is list and len(rows) == len(CAPS), "wrong number of artifact files")
    by_name = {}
    for row in rows:
        insist(type(row) is dict and set(row) == {"name", "size_bytes", "sha256"}, "invalid file row")
        name = row["name"]
        insist(type(name) is str and name in CAPS and name not in by_name, "unapproved or repeated name")
        insist(type(row["size_bytes"]) is int and 0 < row["size_bytes"] <= CAPS[name]
               and hexstr(row["sha256"], 64), "invalid size or digest")
        by_name[name] = row
    return by_name


def checked_receipt(proof, req, cid):
    fields = {"provider", "mode", "private", "intent_id", "job_spec_sha256", "remote_job_id",
              "remote_session_id", "state", "result_sha256", "actual_cost"}
    insist(type(proof) is dict and set(proof) == fields, "receipt fields")
    insist(proof["private"] is True and proof["provider"] == "modal" and proof["mode"] == "synthetic"
           and proof["intent_id"] == req["run_id"] and proof["job_spec_sha256"] == sha(blob(req))
           and job_id(cid) and proof["remote_job_id"] == cid and proof["remote_session_id"] is None
           and proof["state"] == "RECEIVED" and proof["actual_cost"] is None
           and hexstr(proof["result_sha256"], 64), "unbound, public, or incomplete receipt")
    return proof["result_sha256"]


def inspect_files(fetch, req, proof, cid, dest=None):
    """Verify independently supplied receipt, then bounded, allowlisted content; no model loading."""
    import io
    expected = checked_receipt(proof, req, cid)
    out = io.BytesIO()
    _, digest = copy_chunks(fetch(META), out, 64 << 10)
    insist(digest == expected, "manifest not attested")
    manifest_bytes = out.getvalue()
    rows = validate_manifest(decode(manifest_bytes), req)
    if dest:
        (dest/META).write_bytes(manifest_bytes)
    for name, row in rows.items():
        sink = (dest/name).open("xb") if dest else open(os.devnull, "wb")
        with sink:
            size, digest = copy_chunks(fetch(name), sink, row["size_bytes"])
            insist(size == row["size_bytes"] and digest == row["sha256"], "content mismatch: " + name)


def local_chunks(path):
    insist(not path.is_symlink() and path.is_file(), "missing or unsafe artifact")
    with path.open("rb") as f:
        while data := f.read(65536):
            yield data


def verify_cache(path, req, proof, cid):
    insist(path.is_dir() and not path.is_symlink() and set(os.listdir(path)) == {*CAPS, META}, "unexpected output directory")
    inspect_files(lambda name: local_chunks(path/name), req, proof, cid)


def private_root(p):
    p = Path(p).absolute()
    insist(p.parent.is_dir() and p.resolve(strict=False) == p, "symlinked or missing parent")
    p.mkdir(mode=0o700, exist_ok=True)
    s = p.lstat()
    insist(stat.S_ISDIR(s.st_mode) and s.st_uid == os.geteuid() and s.st_mode & 0o077 == 0,
           "require a private operator-owned directory (0700)")
    # Trust boundary: other processes running as this same user must not tamper concurrently.
    for child in p.iterdir():
        insist(not child.is_symlink(), "unexpected symlink in journal root")
    return p


def safe_lock(p):
    fd = os.open(p, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return os.fdopen(fd, "r+b")


def process(root, intent, now, fault=None, cancel=False):
    """One reversible, synthetic dispatch cycle on a single intent. No implicit retries."""
    from fixture_modal import Fixture
    entered = time.monotonic()
    req = request(intent)
    insist(type(now) is int and 0 <= now <= 2**62, "invalid fixture clock")
    p = private_root(root)
    with safe_lock(p/"operator.lock"), contextlib.closing(sqlite3.connect(p/"ledger.sqlite")) as db:
        db.execute("create table if not exists journal (intent text primary key, digest text not null,"
                   " state text not null, cid text, start integer not null, last integer not null, proof text)")
        db.commit()
        row = db.execute("select digest,state,cid,start,last,proof from journal where intent=?", (intent,)).fetchone()
        with Fixture(p/"synthetic.sqlite", fault) as fake:
            wire = BoundCalls(fake, fake, fake.call_by_id)
            digest = sha(blob(req))
            def save(state, cid, proof=None):
                db.execute("update journal set state=?,cid=?,last=?,proof=? where intent=?",
                           (state, cid, now, json.dumps(proof) if proof else None, intent))
                db.commit()
                return state
            if not row:
                insist(not cancel, "no such fixture intent")
                db.execute("insert into journal values (?,?,?,?,?,?,null)", (intent,digest,"UNCERTAIN",None,now,now))
                db.commit()  # irreversible boundary marker BEFORE the call
                try:
                    cid = wire.submit_once(req)
                except (ValueError, OSError):
                    return "UNCERTAIN"
                return save("SUBMITTED", cid)
            old, state, cid, start, last, evidence = row
            insist(old == digest and last <= now, "changed spec or decreasing clock")
            db.execute("update journal set last=? where intent=?", (now, intent))
            db.commit()
            insist(state in {"UNCERTAIN", "SUBMITTED", "CANCEL_REQUESTED", "EXPIRED", "RECEIVED"}, "unknown ledger state")
            if state in ("CANCEL_REQUESTED", "EXPIRED"):
                return state
            if state == "RECEIVED":
                verify_cache(p/("result-" + intent), req, decode(evidence.encode()), cid)
                return state
            if state == "UNCERTAIN":
                # Only the synthetic account index can disambiguate a lost ACK.
                # No match is not proof of no job: NEVER call spawn again, even after expiry.
                cid = fake.reconcile(intent, digest)
                if cid is None:
                    return state
                insist(job_id(cid), "ambiguous recovery")
                save("SUBMITTED", cid)
            insist(job_id(cid), "unbound job")
            if now-start >= DEADLINE or cancel:
                state = save("EXPIRED" if now-start >= DEADLINE else "CANCEL_REQUESTED", cid)
                wire.cancel(cid)  # attempt, not proof of shutdown; no subsequent admission
                return state
            proof = fake.receipt(intent, cid)
            if not proof:
                return "SUBMITTED"
            target = p/("result-" + intent)
            def check_time():
                if now-start + (time.monotonic()-entered) >= DEADLINE:
                    raise TimeoutError("fixture deadline elapsed during collection")
            def bounded_chunks(name):
                check_time()
                for chunk in wire.chunks(intent, cid, name):
                    check_time()
                    yield chunk

            def collect():
                if not target.exists():
                    with tempfile.TemporaryDirectory(prefix=".download-", dir=p) as tmp:
                        stage = Path(tmp)/"bundle"
                        stage.mkdir(mode=0o700)
                        inspect_files(bounded_chunks, req, proof, cid, stage)
                        check_time()
                        stage.rename(target)
                verify_cache(target, req, proof, cid)
                check_time()
                return save("RECEIVED", cid, proof)
            try:
                return collect()
            except TimeoutError:
                save("EXPIRED", cid)
                wire.cancel(cid)
                return "EXPIRED"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("plan")
    sub.add_parser("live", help="always refuses before auth/network/files")
    p = sub.add_parser("receipt", help="print a previously verified private synthetic receipt")
    p.add_argument("root")
    p.add_argument("intent")
    for action in ("step", "cancel"):
        p = sub.add_parser(action, help="local synthetic service only")
        p.add_argument("root")
        p.add_argument("intent")
        p.add_argument("--now", type=int, required=True, help="explicit synthetic monotonic seconds")
        p.add_argument("--fault", choices=("pre", "lost", "hold", "tamper"))
    args = ap.parse_args(argv)
    if args.command in ("plan", "live"):
        print(json.dumps(plan(), ensure_ascii=False, sort_keys=True))
        return 2 if args.command == "live" else 0
    try:
        if args.command == "receipt":
            insist(identifier(args.intent), "invalid intent id")
            root = Path(args.root)
            insist(root.is_dir() and (root/"ledger.sqlite").is_file(), "no saved journal")
            root = private_root(root)
            with safe_lock(root/"operator.lock"), contextlib.closing(sqlite3.connect((root/"ledger.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
                row = db.execute("select state,cid,proof from journal where intent=?", (args.intent,)).fetchone()
                insist(row and row[0] == "RECEIVED", "no accepted result")
                proof = decode(row[2].encode())
                verify_cache(root/("result-"+args.intent), request(args.intent), proof, row[1])
                print(blob(proof).decode())
                return 0
        result = process(args.root, args.intent, args.now, args.fault, args.command == "cancel")
        print(json.dumps({"provider": "modal", "mode": "synthetic", "state": result}))
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"provider": "modal", "mode": "synthetic", "state": "NOT_ACCEPTED",
                          "reason": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
