"""Local-only synthetic workspace, persistence and independent receipt channel. No network or SDK."""
from pathlib import PurePosixPath
import json
import sqlite3
import struct
from types import SimpleNamespace
from operator_modal import META, SYNTHETIC_STATUS, LEGACY_SYNTHETIC_STATUS, blob, sha, insist


def bundle(req, cid, status=None):
    status = SYNTHETIC_STATUS if status is None else status
    header = blob({"fixture_weight": {"dtype":"F32","shape":[1],"data_offsets":[0,4]}})
    header += b" " * (-len(header) % 8)
    files = {"adapter_model.safetensors":struct.pack("<Q", len(header))+header+struct.pack("<f", 0),
             "adapter_config.json":blob({"fixture_only":True, "peft_type":"LORA"}),
             "metrics.json":blob({"real_training":False, "samples":0, "loss":None})}
    m = {k:req[k] for k in ("run_id","base_model","data","code_sha","recipe_sha256","adapter_type")}
    m.update(schema_version=1, measurements={"status":status,"cost_status":"not_measured"},
             files=[{"name":n,"size_bytes":len(b),"sha256":sha(b)} for n,b in sorted(files.items())])
    files[META] = blob(m)
    proof = {"provider":"modal","mode":"synthetic","private":True,"intent_id":req["run_id"],
             "job_spec_sha256":sha(blob(req)), "remote_job_id":cid, "remote_session_id":None,
             "state":"RECEIVED", "result_sha256":sha(files[META]),"actual_cost":None}
    return files, proof


class Fixture:
    def __init__(self, path, fault=None):
        self.db = sqlite3.connect(path)
        self.fault = fault
        self.db.execute("create table if not exists jobs (cid text primary key, intent text unique,"
                        " digest text, req text, proof text, cancelled integer)")
        self.db.commit()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def spawn(self, req):
        if self.fault == "pre":
            raise OSError("synthetic loss before acceptance")
        cid = "fc-" + sha(blob(req))[:32]
        _, proof = bundle(req, cid)
        self.db.execute("insert into jobs values (?,?,?,?,?,0)",
                        (cid,req["run_id"],sha(blob(req)),json.dumps(req),json.dumps(proof)))
        self.db.commit()
        if self.fault == "lost":
            raise OSError("synthetic lost acknowledgement")
        return SimpleNamespace(object_id=cid)

    def reconcile(self, intent, digest):
        rows = self.db.execute("select cid from jobs where intent=? and digest=?", (intent,digest)).fetchall()
        insist(len(rows) <= 1, "multiple matches")
        return rows[0][0] if rows else None

    def call_by_id(self, cid):
        def cancel(*, terminate_containers):
            insist(terminate_containers is False, "unexpected cancellation mode")
            q = self.db.execute("update jobs set cancelled=1 where cid=? and cancelled=0", (cid,))
            insist(q.rowcount == 1, "unbound or repeated cancellation")
            self.db.commit()
        return SimpleNamespace(cancel=cancel)

    def receipt(self, intent, cid):
        if self.fault == "hold":
            return None
        row = self.db.execute("select proof from jobs where intent=? and cid=? and cancelled=0", (intent,cid)).fetchone()
        return json.loads(row[0]) if row else None

    def read_file(self, path):
        parts = PurePosixPath(path).parts
        insist(len(parts) == 4 and parts[0] == "runs", "unsafe artifact path")
        _, intent, cid, name = parts
        row = self.db.execute("select req,proof from jobs where intent=? and cid=? and cancelled=0", (intent,cid)).fetchone()
        insist(row is not None, "no synthetic job")
        req, receipt = json.loads(row[0]), json.loads(row[1])
        files, current = bundle(req, cid)
        if current["result_sha256"] != receipt["result_sha256"]:
            # A fixture accepted before the upgrade still owns its original manifest bytes.
            files, legacy = bundle(req, cid, LEGACY_SYNTHETIC_STATUS)
            insist(legacy["result_sha256"] == receipt["result_sha256"], "unknown stored fixture manifest")
        data = files[name]
        if self.fault == "tamper" and name == "adapter_model.safetensors":
            data = data[:-1]+b"X"
        for i in range(0, len(data), 32):
            yield data[i:i+32]
