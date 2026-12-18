"""All artifacts constructed inside temporary directories; all Hub calls are test doubles."""
import contextlib
from concurrent.futures import ThreadPoolExecutor
import inspect
import json
import os
import socket
import struct
import subprocess
import sys
from threading import Barrier
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import artifact as a
import storage as s
from intent_journal import IntentJournal

PARENT, REPO, NOW = "1"*40, "fictional-owner/test-vault", 100_000
BASE = {"repo_id": "Fixture/Small", "revision": "2"*40}
FINGERPRINT = a.digest(b"noncredential-unit-test")


def tensors(ch=1, edit=None, gap=b""):
    header, body = {"__metadata__": {"format": "pt"}}, b""
    for side in ("A", "B"):
        name = f"base_model.model.model.layers.0.self_attn.q_proj.lora_{side}.weight"
        # Real safetensors layout and real IEEE 16-bit float; fictional 2x2 matrices.
        chunk = struct.pack("<eeee", ch, 0, 0, ch)
        header[name] = {"shape":[2,2], "dtype":"F16", "data_offsets":[len(body),len(body)+len(chunk)]}
        body += chunk
    if edit:
        edit(header)
    encoded = a.canonical(header).rstrip(b"\n")
    encoded += b" "*(-len(encoded)%8)
    return struct.pack("<Q",len(encoded)) + encoded + body + gap


def fixture(path, *, ch=1, edit_cfg=None, edit_manifest=None, tensor_bytes=None, metrics=None):
    path.mkdir(exist_ok=True)
    cfg = {"peft_type":"LORA","task_type":"CAUSAL_LM","inference_mode":True,
           "base_model_name_or_path":BASE["repo_id"], "revision":None, "r":2,
           "lora_alpha":4,"lora_dropout":0.0,"bias":"none","target_modules":["q_proj"],
           "auto_mapping":None}
    if edit_cfg: edit_cfg(cfg)
    members = {a.WEIGHTS:tensor_bytes or tensors(ch), a.CONFIG:a.canonical(cfg),
               a.METRICS:a.canonical(metrics if metrics is not None else
                    {"synthetic_transport_fixture":True,"training_was_not_run":True})}
    m = {"schema_version":1,"run_id":"lora-"+a.digest(bytes([ch]))[:24],"base_model":BASE,
         "data":{"train_sha256":"3"*64,"validation_sha256":"4"*64},"code_sha":"5"*40,
         "recipe_sha256":"6"*64, "adapter_type":"lora",
         "measurements":{"status":"synthetic_fixture","cost_status":"not_measured"},
         "files":[{"name":k,"size_bytes":len(v),"sha256":a.digest(v)} for k,v in members.items()]}
    if edit_manifest: edit_manifest(m)
    members[a.MANIFEST] = a.canonical(m)
    for k,v in members.items(): (path/k).write_bytes(v)
    return a.digest(members[a.MANIFEST])


class MemoryHub:
    offline_test_double = True
    def __init__(self):
        self.head, self.versions = PARENT, {PARENT:{}}
        self.writes = self.attempts = 0
        self.fingerprint = FINGERPRINT
        self.private, self.repo, self.kind = True, REPO, "model"
        self.lose = self.race = self.corrupt = self.timeout_before_visible = False

    def info(self, repo, ref):
        key = self.head if ref == "main" else ref
        return {"id":self.repo,"private":self.private,"type":self.kind,"sha":key,
                "entries":{k:len(v) for k,v in self.versions[key].items()}}

    def read(self, repo, revision, path, size):
        b = self.versions[revision][path]
        return b[:-1]+b"\0" if self.corrupt else b

    def commit(self, repo, parent, files):
        self.attempts += 1
        if self.timeout_before_visible:
            raise TimeoutError()
        if self.race:
            self.head = "f"*40
            self.versions[self.head] = dict(self.versions[parent])
        if self.head != parent:
            raise RuntimeError("conflict")
        self.writes += 1
        self.head = str(self.writes+6)*40
        self.versions[self.head] = dict(self.versions[parent], **files)
        if self.lose:
            raise TimeoutError()
        return self.head


def grant(repo, parent, pin, budget, journal_id):
    return {"repo_id":repo,"owner":repo.split("/")[0],"credential_scope":[repo],
            "credential_sha256":FINGERPRINT, "grant_manifest_sha256":pin,"expected_parent":parent,
            "verified_at":NOW,"expires_at":NOW+60,"account_plan":"free","reserved_free_bytes":budget,
            "remaining_private_bytes":budget+200,"intent_journal_id":journal_id,"hard_zero_cost":True,"visibility_locked":True,"approved_artifact":True,"verified_training_run":True}


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"bundle"
        self.pin = fixture(self.path)
        self.hub = MemoryHub()
        self.journal = IntentJournal.provision(Path(self.tmp.name)/'intents.sqlite')
        # No tests call a network service; additionally deny accidental socket use.
        self.net = patch.object(socket.socket, "connect", side_effect=AssertionError("network forbidden"))
        self.net.start(); self.addCleanup(self.net.stop)

    def stage(self, change=None, parent=PARENT, **kw):
        @contextlib.contextmanager
        def authority(*args):
            g = grant(*args,self.journal.journal_id)
            if change: change(g)
            yield g
        return s.stage(self.path, self.pin, repo=REPO, parent=parent, authority=authority,
                       hub=self.hub, clock=lambda:NOW, journal=kw.pop("journal",self.journal), **kw)

    def test_entrypoint(self):
        script = str(Path(__file__).with_name("storage.py"))
        for action, code in (("status",0),("plan",0),("publish",2)):
            cmd=[sys.executable,"-B",script,action]
            if action != "status": cmd += ["--bundle",str(self.path),"--manifest-sha256",self.pin]
            res = subprocess.run(cmd,capture_output=True,text=True,check=False,timeout=10,
                                 env={"PATH":os.defpath,"HF_HUB_OFFLINE":"1","HOME":self.tmp.name})
            self.assertEqual(res.returncode,code,res.stderr)
            self.assertIs(json.loads(res.stdout or res.stderr)["live_write"],False)

    def test_synthetic_record_never_admitted_to_production_binding(self):
        self.hub.offline_test_double=False
        with self.assertRaisesRegex(a.Blocked,"not_a_verified_training_run"): self.stage()
        self.assertEqual(self.hub.writes,0)
        # Simulated upstream real-run *metadata* on the same fake backend, not real training.
        def measured(m):
            m["measurements"]={"status":"verified_local_run","cost_status":"provider_unverified"}
        # Defect found by the independent audit: a correct A/B artifact plus conflicting fixture metrics.
        self.pin=fixture(self.path,edit_manifest=measured)
        with self.assertRaisesRegex(a.Blocked,"not_a_verified_training_run"): self.stage()
        self.assertEqual(self.hub.attempts,0)
        common={"score_sha256":"0"*64}
        metrics={"scope":"paired_development_only","basis":"fixture test only",
                 "optimizer_steps":1,"probe_linf":0.01,"provider_billing_measured":False,
                 **{k:common for k in ("baseline","disabled","tuned","reloaded")}}
        for delta in ({"optimizer_steps":0},{"probe_linf":float("inf")},{"provider_billing_measured":True},
                      {"reloaded":{}},{"scope":"unmeasured"},{"training_was_not_run":False}):
            with self.subTest(delta=delta), self.assertRaises((a.Blocked, ValueError)):
                self.pin=fixture(self.path,edit_manifest=measured,metrics={**metrics,**delta})
                self.stage()
        self.assertEqual(self.hub.attempts,0)
        self.pin=fixture(self.path,edit_manifest=measured,metrics=metrics)
        with self.assertRaisesRegex(a.Blocked,"cost_acl_or_capacity"):
            self.stage(lambda g:g.update(verified_training_run=False))
        self.assertEqual(self.hub.attempts,0)
        self.assertEqual(self.stage()["revision"],self.hub.head)

    def test_no_backend_by_default(self):
        with self.assertRaisesRegex(a.Blocked,s.LIVE):
            s.stage(self.path,self.pin,repo=REPO,parent=PARENT)

    def test_stage_and_retry_then_rollback(self):
        receipt = self.stage()
        self.assertEqual(self.hub.writes,1)
        self.assertEqual(self.stage(),receipt)
        self.assertEqual(self.hub.writes,1)
        original = self.pin
        self.pin = fixture(self.path,ch=2)
        later = self.stage(parent=receipt["revision"])
        self.assertNotEqual(later["revision"],receipt["revision"])
        self.assertEqual(fixture(self.path),original)
        selected=s.select_version(self.path,original,repo=REPO,receipt=receipt,hub=self.hub)
        self.assertEqual(selected,receipt)
        self.assertEqual(self.hub.head,later["revision"])
        self.assertEqual(self.hub.writes,2)
        for k,v in {"revision":"main","subfolder":"foreign","repo_id":"other/repo",
                    "provenance_sha256":"0"*64}.items():
            with self.subTest(k=k), self.assertRaises(a.Blocked):
                s.select_version(self.path,original,repo=REPO,receipt={**receipt,k:v},hub=self.hub)

    def test_private_projection(self):
        files = a.prepare(self.path,self.pin)
        self.assertEqual(set(files),set(s.PATHS))
        combined=b"".join(files.values())
        for secret in (b"training_was_not_run",b"not_measured",b"auto_mapping"):
            self.assertNotIn(secret,combined)
        self.assertEqual(a.decode(files[a.CONFIG])["revision"],BASE["revision"])
        self.assertEqual(a.decode(files[a.PROVENANCE])["input_manifest_sha256"],self.pin)
        self.assertEqual(s.bytes_required(files),sum(map(len,files.values()))+s.RESERVE)

    def test_grant_unknown_stale_paid_broad_expired(self):
        fields={"repo_id":"wrong/repo","owner":"wrong","credential_scope":[REPO,"other/repo"],
                "credential_sha256":"c"*64, "grant_manifest_sha256":"d"*64,"expected_parent":"b"*40,
                "verified_at":NOW+1,"expires_at":NOW,"account_plan":"pro","reserved_free_bytes":0,
                "remaining_private_bytes":True, "hard_zero_cost":1,"visibility_locked":None,"approved_artifact":False,"verified_training_run":None}
        for k,v in fields.items():
            with self.subTest(k=k),self.assertRaises(a.Blocked): self.stage(lambda g:g.update({k:v}))
        self.assertEqual(self.hub.writes,0)

    def test_wrong_live_identity(self):
        for key,value in (("private",False),("private",None),("repo","old-owner/repo"),("kind","dataset")):
            self.hub = MemoryHub()
            setattr(self.hub,key,value)
            with self.subTest(key=key),self.assertRaises(a.Blocked): self.stage()
            self.assertEqual(self.hub.writes,0)

    def test_conflict_not_rebased(self):
        self.hub.race=True
        with self.assertRaisesRegex(a.Blocked,"unknown_commit"): self.stage()
        self.assertEqual(self.hub.writes,0)
        with self.assertRaisesRegex(a.Blocked,"intent_reserved_reconcile_only"): self.stage()
        self.assertEqual(self.hub.writes,0)
        self.assertEqual(self.hub.attempts,1)

    def test_lost_response_reconciles_verified_only(self):
        self.hub.lose=True
        with self.assertRaisesRegex(a.Blocked,"unknown_commit"): self.stage()
        self.assertEqual(self.hub.writes,1)
        self.hub.corrupt=True
        with self.assertRaisesRegex(a.Blocked,"readback_digest"): self.stage()
        self.hub.corrupt=False
        self.assertEqual(self.stage()["revision"],self.hub.head)
        self.assertEqual(self.hub.writes,1)

    def test_ambiguous_timeout_stale_head_after_process_restart_never_retransmits(self):
        self.hub.timeout_before_visible=True
        with self.assertRaisesRegex(a.Blocked,"unknown_commit"): self.stage()
        self.assertEqual(self.hub.head,PARENT)
        self.assertEqual(self.hub.attempts,1)
        self.hub.timeout_before_visible=False
        # Independent Python interpreter reads the on-disk journal, not a shared object/cache.
        program = """
import sys
from pathlib import Path
from test_storage import MemoryHub, grant, REPO, PARENT, NOW
from intent_journal import IntentJournal
from contextlib import contextmanager
import artifact, storage
hub=MemoryHub()
journal=IntentJournal(Path(sys.argv[1]),sys.argv[2])
@contextmanager
def issue(*args):
    yield grant(*args,journal.journal_id)
try:
    storage.stage(sys.argv[3],sys.argv[4],repo=REPO,parent=PARENT,authority=issue,
                  hub=hub,journal=journal,clock=lambda:NOW)
except artifact.Blocked as e:
    assert str(e)=="intent_reserved_reconcile_only", str(e)
    assert hub.attempts==0
else:
    raise AssertionError("repeat reached commit")
"""
        out=subprocess.run([sys.executable,"-B","-c",program,str(self.journal.path),self.journal.journal_id,
                            str(self.path),self.pin],capture_output=True,timeout=15,
                           cwd=Path(__file__).parent,env={**os.environ,"HF_HUB_OFFLINE":"1"})
        self.assertEqual(out.returncode,0,out.stderr.decode())
        with self.assertRaisesRegex(a.Blocked,"intent_reserved_reconcile_only"): self.stage()
        self.assertEqual(self.hub.attempts,1)

    def test_same_intent_races_one_hub_call(self):
        barrier=Barrier(2,timeout=10)
        reserve=IntentJournal.reserve
        self.hub.timeout_before_visible=True
        def simultaneous(journal,intent):
            barrier.wait()
            return reserve(journal,intent)
        def call():
            journal=IntentJournal(self.journal.path,self.journal.journal_id)
            try:
                self.stage(journal=journal)
            except a.Blocked as e:
                return str(e)
        with patch.object(IntentJournal,"reserve",simultaneous):
            with ThreadPoolExecutor(2) as pool:
                outcomes=list(pool.map(lambda _:call(),range(2)))
        self.assertCountEqual(outcomes,["unknown_commit_outcome_reconcile_without_rebase",
                                        "intent_reserved_reconcile_only"])
        self.assertEqual(self.hub.attempts,1)

    def test_late_independent_revision_recovers_despite_stale_main(self):
        self.hub.lose=True
        with self.assertRaisesRegex(a.Blocked,"unknown_commit"): self.stage()
        committed=self.hub.head
        self.hub.head=PARENT
        with self.assertRaisesRegex(a.Blocked,"intent_reserved_reconcile_only"): self.stage()
        with self.assertRaisesRegex(a.Blocked,"version_members"): self.stage(reconcile_revision=PARENT)
        self.hub.corrupt=True
        with self.assertRaisesRegex(a.Blocked,"readback_digest"): self.stage(reconcile_revision=committed)
        self.hub.corrupt=False
        self.assertEqual(self.stage(reconcile_revision=committed)["revision"],committed)
        self.assertEqual(self.hub.attempts,1)

    def test_durable_marker_survives_crash_before_transfer_and_blocks_parent_swap(self):
        with patch.object(self.hub,"commit",side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): self.stage()
        self.hub.head="9"*40
        self.hub.versions[self.hub.head]={}
        with self.assertRaisesRegex(a.Blocked,"intent_identity_conflict"): self.stage(parent=self.hub.head)
        with self.assertRaisesRegex(a.Blocked,"intent_reserved_reconcile_only"): self.stage()
        self.assertEqual(self.hub.attempts,0)

    def test_reject_missing_not_provisioned_or_wrong_journal(self):
        other=IntentJournal.provision(Path(self.tmp.name)/"other.sqlite")
        with self.assertRaisesRegex(a.Blocked,"unbound_grant"): self.stage(journal=other)
        wrong=IntentJournal(other.path,self.journal.journal_id)
        with self.assertRaisesRegex(a.Blocked,"wrong_intent_journal"): self.stage(journal=wrong)
        with self.assertRaisesRegex(a.Blocked,"durable_intent_journal"): self.stage(journal=None)
        self.journal.path.unlink()
        with self.assertRaisesRegex(a.Blocked,"intent_journal_unavailable"): self.stage()
        self.assertFalse(self.journal.path.exists())
        self.assertEqual(self.hub.attempts,0)

    def test_different_intent_at_stale_head_never_reserves_or_commits(self):
        self.hub.head="9"*40
        self.hub.versions[self.hub.head]={}
        with self.assertRaisesRegex(a.Blocked,"head_changed_no_retry"): self.stage()
        self.assertEqual(self.hub.attempts,0)
        self.hub.head=PARENT
        self.assertEqual(self.stage()["revision"],self.hub.head)
        self.assertEqual(self.hub.attempts,1)

    def test_remote_extra_and_partial(self):
        rec=self.stage(); p=rec["subfolder"]+"/"
        self.hub.versions[self.hub.head][p+"source.txt"]=b"unapproved"
        with self.assertRaisesRegex(a.Blocked,"version_members"): self.stage()
        del self.hub.versions[self.hub.head][p+"source.txt"]
        del self.hub.versions[self.hub.head][p+a.CONFIG]
        with self.assertRaisesRegex(a.Blocked,"version_members"): self.stage()
        self.assertEqual(self.hub.writes,1)

    def test_manifest_pin_artifact_tamper(self):
        with self.assertRaisesRegex(a.Blocked,"manifest_pin"): a.prepare(self.path,"f"*64)
        (self.path/a.METRICS).write_bytes(b'{"note":"changed"}')
        with self.assertRaises(a.Blocked): self.stage()
        self.assertEqual(self.hub.writes,0)

    def test_disallowed_sources(self):
        for key,val in (("schema_version",True),("base_model",{**BASE,"revision":"main"}),
                        ("code_sha","abc123"),("recipe_sha256","not-pinned"),("data",{"train_sha256":"f"*64,
                        "validation_sha256":"f"*64}),("adapter_type","full_weights")):
            with self.subTest(key=key),self.assertRaises(a.Blocked):
                pin=fixture(self.path,edit_manifest=lambda m:m.update({key:val}));a.prepare(self.path,pin)

    def test_extra_members_and_symlink(self):
        unknown=self.path/"train.jsonl"; unknown.write_bytes(b"never read")
        with self.assertRaisesRegex(a.Blocked,"bundle_members"): self.stage()
        unknown.unlink()
        dest=self.path.parent/"outside"; (self.path/a.METRICS).rename(dest); (self.path/a.METRICS).symlink_to(dest)
        with self.assertRaises(OSError): self.stage()
        self.assertEqual(self.hub.writes,0)

    def test_rejects_unknown_or_sensitive_peft_config(self):
        for key,val in (("auto_mapping",{"x":"forbidden.module"}),("trust_remote_code",True),("revision","main"),
                        ("base_model_name_or_path","/local/data"),("target_modules",["custom"]),
                        ("bias","all"),("use_rslora",True),("lora_alpha",True)):
            with self.subTest(key=key),self.assertRaises(a.Blocked):
                pin=fixture(self.path,edit_cfg=lambda c:c.update({key:val}));a.prepare(self.path,pin)

    def test_tensor_validation(self):
        key="base_model.model.model.layers.0.self_attn.q_proj.lora_A.weight"
        controls=[tensors(edit=lambda h:h.update({"readme":h.pop(key)})),
                  tensors(edit=lambda h:h.update(__metadata__={"format":"pt","text":"private"})),
                  tensors(edit=lambda h:h.pop(key)), tensors(edit=lambda h:h[key].update(shape=[0,2])),
                  tensors(edit=lambda h:h[key].update(dtype="U8")),tensors(edit=lambda h:h[key].update(data_offsets=[1,9])),
                  tensors(gap=b"trailing"), b"\x80\x04not a tensor", struct.pack("<Q",64)+b"{}"]
        for i,b in enumerate(controls):
            with self.subTest(i=i),self.assertRaises(a.Blocked):
                pin=fixture(self.path,tensor_bytes=b);a.prepare(self.path,pin)

    def test_duplicate_and_over_limit(self):
        with self.assertRaisesRegex(a.Blocked,"duplicate_key"):a.decode(b'{"name":1,"name":2}')
        with self.assertRaisesRegex(a.Blocked,"non_finite_json"):a.decode(b'{"x":NaN}')
        pin=fixture(self.path, edit_manifest=lambda m:m["files"][0].update(size_bytes=a.CAPS[a.WEIGHTS]+1))
        with self.assertRaises(a.Blocked): a.prepare(self.path,pin)


class SDKContract(unittest.TestCase):
    def test_pinned_real_sdk_signatures_and_atomic_ops_no_network(self):
        import huggingface_hub as hf
        self.assertEqual(hf.__version__,"0.36.0")
        self.assertTrue({"repo_id","revision","files_metadata"} <= set(inspect.signature(hf.HfApi.model_info).parameters))
        self.assertTrue({"repo_id","repo_type","parent_commit","revision","operations","create_pr"} <=
                        set(inspect.signature(hf.HfApi.create_commit).parameters))
        self.assertTrue({"repo_id","filename","revision","token","endpoint","cache_dir"} <=
                        set(inspect.signature(hf.hf_hub_download).parameters))
        with patch.object(socket.socket,"connect",side_effect=AssertionError("network forbidden")):
            api=hf.HfApi(endpoint=s.ENDPOINT,token="unit-only-placeholder-not-a-credential")
            hub=s.HuggingFaceHub.from_client(api)
            paths={f"p/{k}":b"x" for k in s.PATHS}
            with patch.object(api,"create_commit",return_value=SimpleNamespace(oid="8"*40)) as call:
                self.assertEqual(hub.commit(REPO,PARENT,paths),"8"*40)
            kw=call.call_args.kwargs
            self.assertEqual(kw["parent_commit"],PARENT);self.assertFalse(kw["create_pr"])
            self.assertEqual(kw["repo_type"],"model")
            self.assertEqual({x.path_in_repo:x.path_or_fileobj for x in kw["operations"]},paths)
            with patch.object(api,"model_info",return_value=SimpleNamespace(id=REPO,private=True,sha=PARENT,
                                  siblings=[SimpleNamespace(rfilename="p/x",size=1)])) as info:
                self.assertEqual(hub.info(REPO,PARENT)["entries"],{"p/x":1})
                info.assert_called_once_with(repo_id=REPO,revision=PARENT,files_metadata=True)
            def download(**q):
                self.assertEqual(q["revision"],PARENT)
                self.assertEqual(q["repo_type"],"model")
                self.assertEqual(q["endpoint"],s.ENDPOINT)
                p=Path(q["cache_dir"])/"fixture";p.write_bytes(b"x");return str(p)
            with TemporaryDirectory() as tmp:
                hub.download=download
                self.assertEqual(hub.read(REPO,PARENT,"p/x",1),b"x")
                with self.assertRaises(a.Blocked):hub.read(REPO,PARENT,"p/x",3)
                path=Path(tmp)/"outside";path.write_bytes(b"x")
                hub.download=lambda **_:str(path)
                with self.assertRaises(a.Blocked):hub.read(REPO,PARENT,"p/x",1)
            with self.assertRaises(a.Blocked):s.HuggingFaceHub.from_client(hf.HfApi(endpoint="https://invalid.invalid",token="x"))
            with self.assertRaises(a.Blocked):s.HuggingFaceHub.from_client(hf.HfApi(endpoint=s.ENDPOINT,token=None))


if __name__ == "__main__":
    unittest.main()
