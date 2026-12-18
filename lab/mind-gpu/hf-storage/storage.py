"""Disabled-by-default private model storage. No token discovery or network in the CLI."""
import argparse
import json
import sys
import time

from intent_journal import IntentJournal

from artifact import (Blocked, CAPS, CONFIG, MiB, PROVENANCE, WEIGHTS, canonical, digest,
                      full, h256, integer, need, oid, prepare, repo_id, require_keys)

PATHS = (WEIGHTS, CONFIG, PROVENANCE)
RESERVE = 1 * MiB   # Extra space per immutable version; not a provider billing guarantee.
LIVE = "blocked_no_independently_enforced_grant"
ENDPOINT = "https://huggingface.co"


def prefix(files):
    return "adapters/v1/" + digest(files[PROVENANCE]) + "/"


def bytes_required(files):
    return RESERVE + sum(len(v) for v in files.values())


def verify_snapshot(info, repo, revision=None):
    need(info["id"] == repo and info["private"] is True and info["type"] == "model"
         and oid(info["sha"]) and (revision is None or info["sha"] == revision), "private_identity")
    need(type(info["entries"]) is dict, "incomplete_listing")


def verify_version(hub, repo, revision, files):
    need(repo_id(repo) and oid(revision), "immutable_version")
    info = hub.info(repo, revision)
    verify_snapshot(info, repo, revision)
    p = prefix(files)
    members = {k[len(p):]: v for k, v in info["entries"].items() if k.startswith(p)}
    need(set(members) == set(PATHS), "version_members")
    for name in PATHS:
        size = members[name]
        need(integer(size, 1, len(files[name])) and size == len(files[name]), "remote_size")
        buf = hub.read(repo, revision, p+name, size)
        need(type(buf) is bytes and len(buf) == size and digest(buf) == digest(files[name]), "readback_digest")
    verify_snapshot(hub.info(repo, revision), repo, revision)
    return {"schema_version": 1, "repo_id": repo, "repo_type": "model", "revision": revision,
            "subfolder": p.rstrip("/"), "provenance_sha256": digest(files[PROVENANCE]),
            "verification": "content_read_at_immutable_revision"}


def verify_grant(g, repo, expected_parent, manifest_sha, budget, now, fingerprint, journal_id):
    # Only a trusted external authority may supply this under a *held* lock; not editable CLI claims.
    require_keys(g, ("repo_id","owner","credential_scope","credential_sha256","grant_manifest_sha256","expected_parent",
                     "verified_at","expires_at","account_plan","reserved_free_bytes","intent_journal_id",
                     "remaining_private_bytes","hard_zero_cost","visibility_locked","approved_artifact","verified_training_run"))
    owner = repo.split("/")[0]
    need(g["repo_id"] == repo and g["owner"] == owner and g["credential_scope"] == [repo] and
         h256(fingerprint) and g["credential_sha256"] == fingerprint and g["grant_manifest_sha256"] == manifest_sha and g["expected_parent"] == expected_parent and
         g["intent_journal_id"] == journal_id,
         "unbound_grant")
    need(integer(now, 1, 2**53) and integer(g["verified_at"], now-300, now) and
         integer(g["expires_at"], now+1, g["verified_at"]+300), "stale_grant")
    need(g["account_plan"] == "free" and g["hard_zero_cost"] is True and
         g["visibility_locked"] is True and g["approved_artifact"] is True and
         g["verified_training_run"] is True and
         integer(g["remaining_private_bytes"], budget, 100_000_000_000) and
         integer(g["reserved_free_bytes"], budget, g["remaining_private_bytes"]), "cost_acl_or_capacity")


def stage(directory, manifest_sha256, *, repo, parent, authority=None, hub=None, journal=None,
          reconcile_revision=None, clock=None):
    """Operator API. The grant binds a durable one-shot journal and held privacy/budget lease."""
    need(repo_id(repo) and oid(parent) and h256(manifest_sha256), "target_and_pins")
    files = prepare(directory, manifest_sha256, verified_run_required=(hub is not None and
                    getattr(hub, "offline_test_double", False) is not True))
    need(authority is not None and hub is not None, LIVE)
    need(isinstance(journal, IntentJournal), "durable_intent_journal_required")
    need(reconcile_revision is None or oid(reconcile_revision), "immutable_reconcile_revision")
    now = clock or (lambda: int(time.time()))
    budget = bytes_required(files)
    p = prefix(files)
    intent = {"schema_version":1, "endpoint":ENDPOINT, "repo_type":"model",
              "repo":repo, "version":p, "parent":parent, "manifest_sha256":manifest_sha256,
              "payload":{k:{"size_bytes":len(v),"sha256":digest(v)} for k,v in files.items()}}
    with authority(repo, parent, manifest_sha256, budget) as grant:
        verify_grant(grant, repo, parent, manifest_sha256, budget, now(), hub.fingerprint, journal.journal_id)
        # An independently obtained candidate OID is strictly read-only. No fallback write.
        if reconcile_revision is not None:
            return verify_version(hub, repo, reconcile_revision, files)
        prior = journal.prior(intent)   # Fail closed on a missing, wrong or inconsistent ledger.
        info = hub.info(repo, "main")
        verify_snapshot(info, repo)
        if any(k.startswith(p) for k in info["entries"]):
            return verify_version(hub, repo, info["sha"], files)
        if prior:
            # A stale listing/old head does not prove an earlier transmission failed.
            raise Blocked("intent_reserved_reconcile_only")
        need(info["sha"] == parent, "head_changed_no_retry")
        verify_grant(grant, repo, parent, manifest_sha256, budget, now(), hub.fingerprint, journal.journal_id)
        if not journal.reserve(intent):
            raise Blocked("intent_reserved_reconcile_only")
        # reserve() returned only after durable commit. Never release this marker:
        # a crash even here is indistinguishable from an unacknowledged transfer.
        verify_grant(grant, repo, parent, manifest_sha256, budget, now(), hub.fingerprint, journal.journal_id)
        try:
            revision = hub.commit(repo, parent, {p+k: files[k] for k in PATHS})
        except Exception:
            raise Blocked("unknown_commit_outcome_reconcile_without_rebase") from None
        need(oid(revision) and revision != parent, "unknown_commit_receipt")
        return verify_version(hub, repo, revision, files)


def select_version(directory, manifest_sha256, *, repo, receipt, hub):
    """Rollback is consumer selection, never a write/reset. Supply previously trusted pinned receipt."""
    files = prepare(directory, manifest_sha256)
    require_keys(receipt, ("schema_version","repo_id","repo_type","revision","subfolder",
                           "provenance_sha256","verification"))
    need(receipt["repo_id"] == repo and receipt["provenance_sha256"] == digest(files[PROVENANCE]),
         "selection_binding")
    verified = verify_version(hub, repo, receipt["revision"], files)
    need(canonical(verified) == canonical(receipt), "selection_binding")
    return verified


class HuggingFaceHub:
    """Optional SDK binding, not constructed by CLI. Explicit already-authorized client only."""
    def __init__(self, api, *, download, add):
        need(getattr(api, "endpoint", None) == ENDPOINT and
             type(getattr(api, "token", None)) is str and bool(api.token), "explicit_hub_client_required")
        self.api, self.download, self.add = api, download, add
        self.fingerprint = digest(api.token.encode())

    @classmethod
    def from_client(cls, api):
        from huggingface_hub import CommitOperationAdd, __version__, hf_hub_download
        need(__version__ == "0.36.0", "unsupported_sdk")
        return cls(api, download=hf_hub_download, add=CommitOperationAdd)

    def info(self, repo, revision):
        data = self.api.model_info(repo_id=repo, revision=revision, files_metadata=True)
        siblings = data.siblings
        need(type(siblings) is list, "unknown_listing")
        entries = {f.rfilename: f.size for f in siblings}
        need(len(entries) == len(siblings), "duplicate_remote_paths")
        return {"id": data.id, "type": "model", "private": data.private, "sha": data.sha, "entries": entries}

    def commit(self, repo, parent, paths):
        changes = [self.add(path_in_repo=k, path_or_fileobj=v) for k, v in paths.items()]
        result = self.api.create_commit(repo_id=repo, repo_type="model", revision="main", parent_commit=parent,
                                        create_pr=False, commit_message="Store verified immutable LoRA adapter",
                                        operations=changes)
        return result.oid

    def read(self, repo, revision, path, size):
        # The listing at this immutable commit bounds the download BEFORE it begins.
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory(prefix="aiw-hf-version-") as cache:
            f = self.download(repo_id=repo, filename=path, repo_type="model", revision=revision,
                              endpoint=ENDPOINT, token=self.api.token, cache_dir=cache)
            dest = Path(f).resolve(strict=True)
            need(dest.is_relative_to(Path(cache).resolve()) and dest.is_file() and dest.stat().st_size == size,
                 "unexpected_download")
            with dest.open("rb") as stream:
                return stream.read(size+1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("status")
    for name in ("plan", "publish"):
        p = subs.add_parser(name)
        p.add_argument("--bundle", required=True)
        p.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "status":
            print(json.dumps({"live_write": False, "status": LIVE, "account_remaining_bytes": None,
                              "account_verified": False}))
            return 0
        files = prepare(args.bundle, args.manifest_sha256)
        need(args.action == "plan", LIVE)
        print(json.dumps({"status": "offline_plan_only", "live_write": False,
                          "required_reserved_bytes": bytes_required(files),
                          "prefix": prefix(files), "members": sorted(files)}))
        return 0
    except (Blocked, KeyError, TypeError, OSError, OverflowError) as exc:
        reason = str(exc) if isinstance(exc, Blocked) else "invalid_or_inaccessible_input"
        print(json.dumps({"status":"blocked","reason":reason,"live_write":False}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
