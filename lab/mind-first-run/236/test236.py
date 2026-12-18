"""No-network, non-GPU acceptance plus deliberate negative controls; fixtures not results."""
import collections
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch, MagicMock
import jsonschema
import build236 as b
import run236 as r

D = Path(__file__).resolve().parent
M = json.loads((D/"manifest.json").read_bytes())


def schema(name):
    path=D/"audit-schema"/(name+".json")
    assert r.sha(path.read_bytes()) == M["provenance"]["contract211"]["sha256"][path.name]
    return jsonschema.Draft202012Validator(json.loads(path.read_bytes()))


def record(raw="ответ", reason="eos"):
    return dict(case_id="open209-00",raw_text=raw,token_ids=[12,14],stop_reason=reason,
                latency_ms=1.0,input_sha256="0"*64,prompt_sha256="1"*64)


class Suite(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.tmp=Path(self.temp.name)

    def test_empty_rebuild(self):
        for name in ("a","b"):
            out=self.tmp/name
            result=b.build(out)
            self.assertEqual(list(i.name for i in out.iterdir()),["run236.py"])
            self.assertEqual(result["sha256"],M["transfer"]["run236.py"]["sha256"])
            self.assertEqual((out/"run236.py").read_bytes(),(D/"run236.py").read_bytes())
            sub=subprocess.run([sys.executable,"-I",str(out/"run236.py"),"--check"],cwd=self.tmp,check=True,capture_output=True)
            self.assertEqual(json.loads(sub.stdout)["cases"],12)
            with self.assertRaisesRegex(ValueError,"not empty"):
                b.build(out)

    def test_no_extra_transfer(self):
        for name in ("manifest.json","job244.json","run236.py"):
            shutil.copy(D/name,self.tmp/name)
        manifest=json.loads((self.tmp/"manifest.json").read_bytes())
        manifest["transfer"]["private.txt"]={}
        (self.tmp/"manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError,"allowlist"):
            b.verified_payload(self.tmp)

    def test_reject_changed_script(self):
        for name in ("manifest.json","job244.json","run236.py"):
            shutil.copy(D/name,self.tmp/name)
        p=self.tmp/"run236.py"
        data=p.read_bytes()
        p.write_bytes(b"!"+data[1:])
        with self.assertRaisesRegex(ValueError,"runner digest"):
            b.verified_payload(self.tmp)

    def test_exact_open_inputs(self):
        rows=r.rows()
        self.assertEqual(r.sha(r.PUBLIC.encode()),M["provenance"]["inputs209"]["sha256"])
        self.assertEqual(collections.Counter(x["language"] for x in rows),{"ru":6,"uk":6})
        for x in rows:
            schema("public").validate(x)
        x=dict(rows[0],target="private-label")
        self.assertFalse(schema("public").is_valid(x))
        with patch.object(r,"PUBLIC","\n".join(map(json.dumps,[x]+rows[1:]))):
            with self.assertRaisesRegex(r.Stop,"case_shape"):
                r.rows()

    def test_prompt_and_token_substitution(self):
        t = "тест"
        lock = [r.sha(t.encode()),r.sha(r.canon([11,22]).encode())]
        with patch.dict(r.PROMPT_LOCKS,{"example":lock}):
            r.prompt_check("example",t,[11,22])
            for text,ids in ((t,[11,23]),(t+"!",[11,22])):
                with self.assertRaisesRegex(r.Stop,"prompt_or_tokens_changed"):
                    r.prompt_check("example",text,ids)

    def test_duplicate_case(self):
        rows=r.rows()
        with patch.object(r,"PUBLIC","\n".join(map(json.dumps,rows[:2]+rows[:2]+rows[4:]))):
            with self.assertRaisesRegex(r.Stop,"case_shape"):
                r.rows()

    def test_primary_free_prose_not_fabricated_object(self):
        rec=record()
        a=r.attempt(rec)
        schema("attempts").validate(a)
        self.assertEqual((a["status"],a["raw_output"],a["output"]),("invalid","ответ",None))
        self.assertEqual(a["event_refs"],[])

    def test_json_and_duplicate_keys_and_unfinished(self):
        x='{"intent":"Хочу","first_step":"Спрошу","rationale":"Уточню","abstain":false}'
        for raw,reason,want in [(x,"eos","ok"),(x,"length","invalid"),(x[:-1]+',"abstain":true}',"eos","invalid"),
                                ("","length","invalid"),(x.replace("false","true"),"eos","abstained")]:
            rec=record(raw,reason)
            a=r.attempt(rec)
            schema("attempts").validate(a)
            self.assertEqual(a["status"],want)

    def test_clean_model_view_and_corrupt_shard(self):
        src=self.tmp/"asset"; src.mkdir()
        name="model-00001-of-00003.safetensors"
        (src/name).write_bytes(b"abc")
        (src/"other.py").write_text("raise Exception()")
        locks={name:(3,r.sha(b"abc"))}
        dst=self.tmp/"v"; dst.mkdir()
        r.stage_bytes(src,dst,locks)
        self.assertEqual([p.name for p in dst.iterdir()],[name])
        (src/name).write_bytes(b"abd")
        bad=self.tmp/"b";bad.mkdir()
        with self.assertRaisesRegex(r.Stop,"file_digest"):
            r.stage_bytes(src,bad,locks)

    def test_short_shard_and_insufficient_disk(self):
        s=self.tmp/"s";s.mkdir();t=self.tmp/"t";t.mkdir()
        (s/"shard").write_bytes(b"a")
        with self.assertRaisesRegex(r.Stop,"file_size"):
            r.stage_bytes(s,t,{"shard":(3,r.sha(b"abc"))})
        with patch.object(shutil,"disk_usage",return_value=types.SimpleNamespace(free=4)):
            with self.assertRaisesRegex(r.Stop,"insufficient_disk"):
                r.stage_bytes(s,t,{"shard":(1,r.sha(b"a"))})

    def test_substituted_config_and_symlink(self):
        s=self.tmp/"s";s.mkdir(); t=self.tmp/"t";t.mkdir()
        (s/"config.json").write_text("b")
        lock={"config.json":(1,r.sha(b"a"))}
        with self.assertRaisesRegex(r.Stop,"file_digest"):
            r.stage_bytes(s,t,lock)
        (s/"config.json").unlink();(s/"config.json").symlink_to(t/"config.json")
        with self.assertRaisesRegex(r.Stop,"file_type"):
            r.stage_bytes(s,t,lock)

    def test_single_mount_only(self):
        root=self.tmp/"input";source=root/"model"/"framework";source.mkdir(parents=True)
        (source/"model.safetensors.index.json").write_text("{}")
        self.assertEqual(r.mount(root),source)
        (root/"second").mkdir()
        with self.assertRaisesRegex(r.Stop,"ambiguous_mount"):
            r.mount(root)

    def test_no_gpu_worker_mock(self):
        out=self.tmp/"out";out.mkdir()
        r.save(out,{"resources":{}})
        torch=types.SimpleNamespace(cuda=types.SimpleNamespace(device_count=lambda:0))
        with patch.dict(sys.modules,{"torch":torch}):
            self.assertEqual(r.worker(out,self.tmp,Path("/none"),0),"need_one_gpu")
        self.assertEqual(r.readstate(out)["resources"]["gpu_count"],0)

    def test_real_local_negative_and_no_restart(self):
        p=self.tmp/"out"
        args=[sys.executable,"-I",str(D/"run236.py"),"--local-negative",str(p)]
        proc=subprocess.run(args,capture_output=True)
        self.assertEqual(proc.returncode,2)
        state=r.readstate(p);receipt=json.loads((p/"receipt.json").read_bytes())
        self.assertIn(state["reason"],("torch_unavailable","need_one_gpu"))
        self.assertEqual([state[k] for k in ("started","primary","attempts")],[[],[],[]])
        data=(p/"state.json").read_bytes()
        self.assertEqual((receipt["state_sha256"],receipt["state_bytes"],receipt["status"]),(r.sha(data),len(data),"blocked"))
        self.assertNotEqual(subprocess.run(args,capture_output=True).returncode,0)
        self.assertEqual((p/"state.json").read_bytes(),data)

    def test_false_completion_duplicate_or_missing_rows(self):
        rows=r.rows(); ids=[x["case_id"] for x in rows]
        state=dict(started=ids,primary=rows,attempts=rows,weights_verified=True)
        r.complete_state(state,rows)
        for k,v in (("weights_verified",False),("started",[]),("primary",rows[:-1]),
                    ("attempts",rows[:-1]+rows[:1])):
            with self.assertRaisesRegex(r.Stop,"incomplete_rows"):
                r.complete_state(dict(state,**{k:v}),rows)

    def test_preserve_existing_device_mask_and_remove_credentials(self):
        seen={}
        def fail(*args,**kw):
            seen.update(kw["env"])
            raise OSError("fixture")
        with patch.dict(os.environ,{"CUDA_VISIBLE_DEVICES":"1","FAKE_PRIVATE_TOKEN_236":"synthetic-only"}),patch.object(subprocess,"Popen",side_effect=fail):
            self.assertEqual(r.supervise(self.tmp/"out",self.tmp),2)

        self.assertEqual(seen["CUDA_VISIBLE_DEVICES"],"1")
        self.assertNotIn("FAKE_PRIVATE_TOKEN_236",seen)

    def test_private_staging_outside_collectable_tmpdir(self):
        seen={}
        def fail(*args,**kw):
            seen.update(kw["env"])
            raise OSError("fixture")
        with patch.dict(os.environ,{"TMPDIR":str(self.tmp)}),patch.object(subprocess,"Popen",side_effect=fail):
            self.assertEqual(r.supervise(self.tmp/"out",self.tmp),2)

        self.assertEqual(Path(seen["TMPDIR"]).parent,Path("/tmp"))

    def test_deadline_preserves_durable_partial_and_hash(self):
        out=self.tmp/"out"
        def factory(*a,**kw):
            state=r.readstate(out)
            state["started"]=["open209-00"]
            state["primary"]=[record()]
            r.save(out,state)
            proc=MagicMock(pid=999999)
            proc.wait.side_effect=[subprocess.TimeoutExpired("mock",1),0]
            proc.poll.return_value=None
            return proc
        with patch.object(subprocess,"Popen",side_effect=factory),patch.object(os,"killpg") as kill:
            self.assertEqual(r.supervise(out,self.tmp,True),2)
        kill.assert_called_once_with(999999,r.signal.SIGKILL)
        state=r.readstate(out)
        self.assertEqual((state["status"],state["reason"]),("partial","wall_deadline"))
        self.assertEqual((len(state["primary"]),len(state["attempts"])),(1,0))
        self.assertEqual(json.loads((out/"receipt.json").read_bytes())["state_sha256"],r.sha((out/"state.json").read_bytes()))

if __name__=="__main__":
    unittest.main(verbosity=2)
