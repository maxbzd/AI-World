"""№235: authenticated *read* operations; prepared Save/Cancel must never be sent here."""
import contextlib
import hashlib
import json
import math
import re
import sqlite3
import time
from importlib.metadata import version as package_version
from urllib.parse import urlsplit

import requests
from kagglesdk.kaggle_env import KaggleEnv
from kagglesdk.kaggle_http_client import KaggleHttpClient
from kagglesdk.kernels.services.kernels_api_service import KernelsApiClient
from kagglesdk.kernels.types import kernels_api_service as spec

BASE = "https://api.kaggle.com/v1/kernels.KernelsApiService/"
READ = {"GetAcceleratorQuotaStatistics", "GetKernel", "GetKernelSessionStatus", "ListKernelSessionOutput"}
STATE, RECEIPT = "result236/state.json", "result236/receipt.json"
CAP = {STATE: 1 << 20, RECEIPT: 4096}
RPC_LIMIT = 2 << 20
SOURCE_LIMIT = 512 << 10
INTENT = "private-qwen-4b-first-run-244"
HEX = re.compile(r"[0-9a-f]{64}")
REF = re.compile(r"[a-z0-9][a-z0-9-]{0,62}/[a-z0-9][a-z0-9-]{0,99}")
MODEL = re.compile(r"[a-z0-9-]+/[a-z0-9-]+/[a-z0-9-]+/[a-z0-9-]+/[1-9][0-9]*")


class Stop(ValueError):
    pass


def need(value, msg):
    if not value:
        raise Stop(msg)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def obj(raw):
    def pairs(items):
        out = dict(items)
        need(len(items) == len(out), "duplicate JSON key")
        return out
    def bad(_):
        raise Stop("nonfinite JSON")
    def finite(s):
        f = float(s)
        need(math.isfinite(f), "nonfinite JSON")
        return f
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=bad, parse_float=finite)
    except (UnicodeError, RecursionError, ValueError):
        raise Stop("invalid JSON") from None


def pos(n):
    return type(n) is int and 0 < n <= 2**53 - 1


def valid_ref(ref):
    need(isinstance(ref, str) and REF.fullmatch(ref), "dedicated slug")
    return ref.split("/")


def immutable(ref, ver):
    own, slug = valid_ref(ref)
    need(pos(ver), "positive immutable version required")
    return {"userName": own, "kernelSlug": slug, "versionLabel": f"v{ver}"}


def read_limited(response, limit, start):
    need(response.headers.get("Content-Encoding", "identity").strip().lower() == "identity", "compressed transfer refused")
    length = response.headers.get("Content-Length")
    need(length is None or (len(length) <= 10 and length.isascii() and length.isdigit() and int(length) <= limit), "response size")
    result = bytearray()
    for part in response.iter_content(chunk_size=8192):
        need(time.monotonic() - start < 30 and len(result) + len(part) <= limit, "stream budget")
        result.extend(part)
    need(0 < len(result) <= limit and time.monotonic() - start < 30, "empty/expired response")
    return bytes(result)


class Transport:
    """The caller supplies an already-authenticated trusted requests session. No credential lookup."""
    def __init__(self, trusted_session):
        need(package_version("kagglesdk") == "0.1.40", "unreviewed SDK")
        self.session = trusted_session
        # Use the official request serializer but never initialize its authentication or start a job.
        self.http = KaggleHttpClient(env=KaggleEnv.PROD, verbose=False)
        self.http._session = trusted_session
        self.api = KernelsApiClient(self)

    def _prepare(self, method, request):
        req = self.http._prepare_request("kernels.KernelsApiService", method, request)
        need(req.method == "POST" and req.url == BASE + method, "unexpected SDK target")
        req.headers["Accept-Encoding"] = "identity"
        return req

    def _typed(self, method, fields):
        return getattr(spec, "Api" + method + "Request").from_dict(fields)

    def call(self, service, method, request, response_type):
        # Public generated service methods, fixed host, no redirects, retries, URL or auth override.
        need(service == "kernels.KernelsApiService" and method in READ, "mutation forbidden in №235")
        req = self._prepare(method, request)
        adapter = self.session.get_adapter(req.url)
        need(getattr(adapter.max_retries, "total", None) == 0, "automatic HTTP retry not allowed")
        try:
            start = time.monotonic()
            with self.session.send(req, allow_redirects=False, stream=True, timeout=(4, 5),
                                   verify=True, proxies={}) as resp:
                need(resp.status_code == 200, f"RPC HTTP {resp.status_code}; reconcile only")
                need(resp.headers.get("Content-Type", "").split(";")[0].strip() == "application/json", "RPC media type")
                raw = obj(read_limited(resp, RPC_LIMIT, start))
                need(type(raw) is dict and "code" not in raw and "error" not in raw, "RPC error")
                # Keep exact raw keys: protobuf defaults ≠ explicit pricing/privacy evidence.
                return raw
        except requests.RequestException:
            raise Stop("RPC unavailable; reconcile only") from None

    def query(self, method, fields):
        methods = {"GetAcceleratorQuotaStatistics": self.api.get_accelerator_quota_statistics,
                   "GetKernel": self.api.get_kernel, "GetKernelSessionStatus": self.api.get_kernel_session_status,
                   "ListKernelSessionOutput": self.api.list_kernel_session_output}
        return methods[method](self._typed(method, fields))

    def review_private(self, ref, script, expected, model_source, seconds):
        """Prepare, never dispatch. Digest and versioned model attachment come from an independent approval."""
        _, slug = valid_ref(ref)
        need(type(script) is bytes and 0 < len(script) <= SOURCE_LIMIT and digest(script) == expected, "source digest")
        need(isinstance(model_source, str) and MODEL.fullmatch(model_source), "versioned model attachment")
        need(pos(seconds) and 1 < seconds <= 1800, "server timeout")
        fields = {"slug": ref, "newTitle": slug.replace("-", " "), "language": "python", "kernelType": "script",
                  "text": script.decode("utf-8"), "isPrivate": True, "enableInternet": False, "enableTpu": False,
                  "machineShape": "NvidiaTeslaT4", "sessionTimeoutSeconds": seconds, "modelDataSources": [model_source]}
        req = self._prepare("SaveKernel", self._typed("SaveKernel", fields))
        b = obj(req.body)
        need(b == fields, "lossy SDK encoding")
        # Return ONLY safe content bytes, never request headers, a sendable request object or token.
        return req.body

    def prepared_private(self, ref, script, expected, model_source, seconds, approved_package):
        body = self.review_private(ref, script, expected, model_source, seconds)
        need(digest(body) == approved_package, "complete wire package not independently approved")
        return body

    def quota(self):
        raw = self.query("GetAcceleratorQuotaStatistics", {})
        gpu = raw.get("gpuQuota")
        need(type(gpu) is dict and gpu.get("isPayToScaleEnabled") is False, "pay-to-scale unknown/enabled")
        fields = ("totalTimeAllowed", "timeUsed", "timeReserved")
        need(all(k in gpu for k in fields), "quota figures missing")
        def seconds(k):
            val = gpu[k]
            need(type(val) is str and re.fullmatch(r"(?:0|[1-9]\d{0,11})(?:\.\d{1,9})?s", val), "duration")
            from decimal import Decimal
            return Decimal(val[:-1])
        amount = seconds(fields[0]) - seconds(fields[1]) - seconds(fields[2])
        need(amount >= 0, "inconsistent quota")
        return {"remaining_seconds_floor": int(amount), "refresh_time": raw.get("quotaRefreshTime"),
                "price_verified": False, "launch_allowed": False}

    @staticmethod
    def saved_version(raw, expected_ref):
        """Parse raw SaveKernelResponse JSON from a trusted HTTP success; never authorize an action."""
        blocked = "ambiguous save result; reconcile only"
        valid_ref(expected_ref)
        need(type(raw) is bytes and 0 < len(raw) <= 32768, blocked)
        try:
            d = obj(raw)
        except Stop:
            raise Stop(blocked) from None

        # Use the pinned 0.1.40 wire schema, not from_dict(): protobuf silently
        # ignores unknown fields (including code/message from an error envelope).
        invalid = {"invalidTags", "invalidDatasetSources", "invalidCompetitionSources",
                   "invalidKernelSources", "invalidModelSources"}
        known = {"ref", "url", "versionNumber", "kernelId", "error"} | invalid
        need(type(d) is dict and d.keys() <= known and d.get("ref") == expected_ref
             and pos(d.get("versionNumber")) and pos(d.get("kernelId")), blocked)
        need(d.get("error") in (None, "")
             and all(type(d[k]) is list and not d[k] for k in invalid & d.keys()), blocked)

        # When present, the display URL cannot point at another notebook. Never open it.
        url = d.get("url", "")
        need(type(url) is str and url in ("", f"/code/{expected_ref}",
             f"https://www.kaggle.com/code/{expected_ref}", f"https://kaggle.com/code/{expected_ref}"), blocked)
        return {"ref": expected_ref, "version": d["versionNumber"], "kernel_id": d["kernelId"], "session_id": None}

    def identity(self, ref, ver, source):
        raw = self.query("GetKernel", immutable(ref, ver))
        meta, blob = raw.get("metadata"), raw.get("blob")
        need(type(meta) is dict and type(blob) is dict and meta.get("ref") == ref
             and meta.get("isPrivate") is True and pos(meta.get("currentVersionNumber"))
             and meta["currentVersionNumber"] == ver and blob.get("slug") == ref
             and type(blob.get("source")) is str and digest(blob["source"].encode()) == source, "unbound private version")
        return {"ref": ref, "version": ver, "source_sha256": source, "session_id": None}

    def status(self, ref, ver):
        raw = self.query("GetKernelSessionStatus", immutable(ref, ver))
        s = raw.get("status")
        need(not raw.get("failureMessage") and s in {"QUEUED", "RUNNING", "COMPLETE", "ERROR", "CANCEL_REQUESTED",
                                                     "CANCEL_ACKNOWLEDGED", "NEW_SCRIPT"}, "status unknown/error")
        return s

    def prepared_cancel(self, ref, ver, source, witness):
        """Serialize an externally *verified* session binding; never send. No public binding resolver found."""
        self.identity(ref, ver, source)
        need(type(witness) is dict and witness.get("ref") == ref and pos(witness.get("version")) and witness.get("version") == ver
             and witness.get("source_sha256") == source and pos(witness.get("session_id")), "no specific session binding")
        return self._prepare("CancelKernelSession", self._typed("CancelKernelSession",
                             {"kernelSessionId": witness["session_id"]})).body

    def results(self, ref, ver, source, trusted_hashes, *, make_session=requests.Session):
        """trusted_hashes must come from independent trusted provenance, not from downloaded files."""
        need(type(trusted_hashes) is dict and set(trusted_hashes) == set(CAP)
             and all(type(v) is str and HEX.fullmatch(v) for v in trusted_hashes.values()), "no independent digests")
        self.identity(ref, ver, source)
        need(self.status(ref, ver) == "COMPLETE", "not complete")
        raw = self.query("ListKernelSessionOutput", {**immutable(ref, ver), "pageSize": 3})
        files = raw.get("files")
        need(not raw.get("nextPageToken") and isinstance(files, list) and len(files) == 2
             and all(type(f) is dict and type(f.get("fileName")) is str for f in files)
             and {f["fileName"] for f in files} == set(CAP), "unexpected files/pages")
        values = {}
        for f in files:
            name, url = f["fileName"], f.get("url")
            need(type(url) is str and len(url) <= 8192 and not any(ord(c) < 33 or ord(c) == 127 for c in url), "download URL")
            u = urlsplit(url)
            need(u.scheme == "https" and u.netloc == "storage.googleapis.com" and u.path.startswith("/")
                 and u.path != "/" and not u.fragment and "\\" not in url, "unsupported signed origin")
            # Separate empty session for each signed URL. No redirects, cookies, netrc, proxy or bearer.
            with make_session() as clean:
                clean.trust_env = False
                need(not clean.auth and not clean.cookies and "Authorization" not in clean.headers, "download session not clean")
                start = time.monotonic()
                try:
                    with clean.get(url, stream=True, timeout=(4,5), allow_redirects=False, verify=True,
                                   headers={"Accept-Encoding":"identity"}) as response:
                        need(response.status_code == 200, f"output HTTP {response.status_code}")
                        body = read_limited(response, CAP[name], start)
                except requests.RequestException:
                    raise Stop("output unavailable") from None
            need(digest(body) == trusted_hashes[name], "independent output digest mismatch")
            values[name] = body
        receipt, state = obj(values[RECEIPT]), obj(values[STATE])
        need(type(receipt) is dict and type(state) is dict and receipt.get("schema") == 1
             and type(receipt["schema"]) is int and receipt.get("state_sha256") == trusted_hashes[STATE]
             and type(receipt.get("state_bytes")) is int and receipt["state_bytes"] == len(values[STATE])
             and receipt.get("runner_sha256") == source and receipt.get("status") == state.get("status")
             and type(state.get("status")) is str, "result receipt mismatch")
        rows = state.get("primary")
        need(type(rows) is list and len(rows) <= 12 and all(type(r) is dict and type(r.get("case_id")) is str for r in rows)
             and len({r["case_id"] for r in rows}) == len(rows) and type(state.get("resources")) is dict, "result shape")
        primary_jsonl = b"".join(json.dumps(r, ensure_ascii=False, allow_nan=False).encode()+b"\n" for r in rows)
        return values, primary_jsonl, state["resources"]  # content transport, NOT a quality score or proof of execution


class Journal:
    """One durable intent per ENTIRE wave, not per digest/worker. Never reissues a mutation."""
    def __init__(self, path):
        self.path = path

    @contextlib.contextmanager
    def db(self):
        need(str(self.path) not in {"", ":memory:"}, "durable journal path required")
        with contextlib.closing(sqlite3.connect(self.path, timeout=10)) as con, con:
            con.execute("pragma synchronous=FULL")
            con.execute("create table if not exists intents (k text primary key, ref text, sha text, package text, owner_proof text, account_alias text, revision text, phase text)")
            yield con

    def reserve(self, ref, sha, package, owner_proof, account_alias, revision):
        valid_ref(ref)
        need(all(type(v) is str and HEX.fullmatch(v) for v in (sha, package, owner_proof, account_alias))
             and type(revision) is str and re.fullmatch(r"[0-9a-f]{40}",revision), "incomplete intent binding")
        with self.db() as db:
            try:
                db.execute("insert into intents values(?,?,?,?,?,?,?,?)",
                           (INTENT, ref, sha, package, owner_proof, account_alias, revision, "RESERVED_NO_SEND"))
            except sqlite3.IntegrityError:
                raise Stop("existing wave intent; reconcile only") from None

    def reconcile(self, client, expected_version):
        with self.db() as db:
            row = db.execute("select ref,sha from intents where k=?", (INTENT,)).fetchone()
            need(row is not None, "no intent")
            ref, sha = row
        # Never guess latest/next version, never cancel on kernelId. Unknown stays quarantined.
        result = client.identity(ref, expected_version, sha)
        return {**result, "status": client.status(ref, expected_version), "resubmitted": False}


if __name__ == "__main__":
    print('{"launch_allowed":false,"reason":"no installed approved transport or service-backed session binding","jobs":0}')
    raise SystemExit(2)
