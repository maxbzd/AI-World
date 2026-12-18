import copy
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import code_proof

import contract as c
import prepare


def row(split, n):
    k=f"{split}-{n}"
    return dict(schema_version="gpu-resident-sft/v1",split=split,case_id=k,family_id=split+"-family",
                scene_or_world_id=split+"-world", language="ru" if n%2 else "uk",
                observation=("Кому передать ключ? " if n%2 else "Де залишити ключ? ")+k,
                target=dict(intent="Встреча",first_step="Спросить у соседа.",rationale="Он дома.",abstain=False),
                provenance=dict(source_id=split+"-source",causal_template=split+"-template",
                                translation_group=k,kind="authored_synthetic"))


def pack(root, data):
    root.mkdir(exist_ok=True)
    manifest={"schema_version":"gpu-resident-sft/v1","train_is_open":True,"validation_is_open":True,
              "closed_test_included":False,"files":{}}
    for split,rows in data.items():
        name=split+".jsonl"
        b="".join(c.canon(r)+"\n" for r in rows).encode()
        (root/name).write_bytes(b)
        manifest["files"][name]={"sha256":c.digest(b),"rows":len(rows)}
    c.save(root/"manifest.json",manifest)


class Tok:
    all_special_tokens=["<|end|>"]
    eos_token_id=999
    def apply_chat_template(self,messages,**kw):
        self.msg=messages
        assert kw=={"tokenize":True,"add_generation_prompt":True}
        return [101,102,103]
    def encode(self,ans,**kw):
        assert kw=={"add_special_tokens":False}
        self.answer=ans
        return [201,202]


class Contracts(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.data={s:[row(s,i) for i in range(10)] for s in ["train","validation"]}
        pack(self.root,self.data)
        self.cargs=["--data",str(self.root),"--size","0.5B","--mode","lora","--code-sha","a"*40,
                    "--steps","1","--validation-n","2"]
    def paired(self):
        return c.verify_data(self.root)
    def cli(self,*args):
        return subprocess.run([sys.executable,"-B",str(c.HERE/"prepare.py"),*args],capture_output=True,text=True)
    def plan(self):
        d,h=self.paired()
        return c.recipe("0.5B","lora",1,1800,2,"a"*40,d,h)
    def test_modes_cli(self):
        ids=set()
        for size in ("0.5B","1.5B","4B"):
            for mode in ("lora","qlora"):
                r=self.cli("plan",*self.cargs,"--size",size,"--mode",mode)
                self.assertEqual(r.returncode,0,r.stderr)
                obj=json.loads(r.stdout);ids.add(obj["plan"]["run_id"])
                self.assertEqual(obj["resource_estimates"]["currently_authorized_gpu_hours"],0)
                self.assertEqual(obj["plan"]["data"]["train_sha256"],c.filehash(self.root/"train.jsonl"))
        self.assertEqual(len(ids),6)
    def test_plan_deterministic(self):
        self.assertEqual(self.cli("plan",*self.cargs).stdout,self.cli("plan",*self.cargs).stdout)
    def test_no_approval(self):
        r=self.cli("train",*self.cargs,"--out",str(self.root/"out"),"--snapshot",str(self.root/"missing"))
        self.assertEqual(r.returncode,2)
        self.assertIn("permit",r.stderr);self.assertFalse((self.root/"out").exists())
    def test_hash_mutation(self):
        p=self.root/"train.jsonl";p.write_bytes(p.read_bytes().replace(b"train-8",b"train-9",1))
        with self.assertRaises(ValueError):self.paired()
    def test_sha_only_cannot_cross_split(self):
        for k in ["case_id","family_id","scene_or_world_id","observation","source_id","causal_template","translation_group"]:
            ds=copy.deepcopy(self.data); key=k in ds["train"][0]
            d=ds["validation"][0] if key else ds["validation"][0]["provenance"]
            s=ds["train"][0] if key else ds["train"][0]["provenance"]
            d[k]="  "+s[k].upper()+"  "
            pack(self.root,ds)
            with self.subTest(k=k), self.assertRaisesRegex(ValueError,"cross-split"):self.paired()
    def test_not_test(self):
        p=self.root/"manifest.json"
        for field,value in [("closed_test_included",True),("train_is_open",False),("validation_is_open",False)]:
            pack(self.root,self.data);j=c.loadjson(p);j[field]=value;c.save(p,j)
            with self.subTest(field=field),self.assertRaises(ValueError):self.paired()
    def test_never_open_test(self):
        (self.root/"test.jsonl").symlink_to("/invalid")
        self.paired()
    def test_duplicate_keys(self):
        with self.assertRaises(ValueError):c.strict(r'{"m":{"x":1,"\u0078":2}}')
    def test_nonfinite_json(self):
        with self.assertRaises(ValueError):c.strict('{"x":NaN}')
    def test_count(self):
        p=self.root/"manifest.json";j=c.loadjson(p);j["files"]["train.jsonl"]["rows"]=True;c.save(p,j)
        with self.assertRaises(ValueError):self.paired()
    def test_mislabeled(self):
        self.data["train"][0]["split"]="test";pack(self.root,self.data)
        with self.assertRaises(ValueError):self.paired()
    def test_symlink(self):
        p=self.root/"train.jsonl";q=self.root/"other";p.rename(q);p.symlink_to(q)
        with self.assertRaises(ValueError):self.paired()
    def test_mask(self):
        t=Tok();r=self.data["train"][0]
        x,y=c.encode(t,r)
        self.assertEqual(x,[101,102,103,201,202,999]);self.assertEqual(y,[-100,-100,-100,201,202,999])
        self.assertEqual(t.msg,[dict(role="system",content=c.SYSTEM),dict(role="user",content=r["observation"])])
        self.assertEqual(json.loads(t.answer),r["target"])
    def test_special_token(self):
        t=Tok();self.data["train"][0]["observation"]+="<|end|>"
        with self.assertRaises(ValueError):c.encode(t,self.data["train"][0])
    def test_no_truncation(self):
        t=Tok();t.encode=lambda *a,**kw:[12]*1024
        with self.assertRaisesRegex(ValueError,"truncation"):c.encode(t,self.data["train"][0])
    def test_profile_boundaries(self):
        for opt,val in [("--steps","3"),("--seconds","21601"),("--validation-n","11"),("--code-sha","main")]:
            with self.subTest(opt=opt):self.assertEqual(self.cli("plan",*self.cargs,opt,val).returncode,2)
    def test_snapshot_mutation_extra_and_link(self):
        p=self.root/"snapshot";p.mkdir();f=p/"config.json";f.write_bytes(b"abcd")
        prof={"files":{"config.json":{"size":4,"digest":c.filehash(f,"git-blob-sha1"),"algorithm":"git-blob-sha1"}}}
        c.verify_snapshot(p,prof);f.write_bytes(b"dcba")
        with self.assertRaises(ValueError):c.verify_snapshot(p,prof)
        f.write_bytes(b"abcd");(p/"chat_template.jinja").write_text("extra")
        with self.assertRaises(ValueError):c.verify_snapshot(p,prof)
        (p/"chat_template.jinja").unlink();f.rename(self.root/"orig");f.symlink_to(self.root/"orig")
        with self.assertRaises(ValueError):c.verify_snapshot(p,prof)
    def test_gate(self):
        plan=self.plan();now=10000
        good=dict(run_id=plan["run_id"],recipe_sha256=plan["recipe_sha256"],confirmed_max_usd=0,
                  approved_training=True,not_before_unix=10000,expires_unix=12000,account_limit_ref="external audit A",
                  auditor_ref="review B",max_seconds=1800,confirmed_capacity_seconds=1850,no_overage=True)
        c.permit(plan,good,now)
        for key,v in [("run_id","wrong"),("recipe_sha256","0"*64),("confirmed_max_usd",0.01),("confirmed_max_usd",False),
                      ("expires_unix",10050),("approved_training",1),("account_limit_ref",""),("auditor_ref"," "),
                      ("max_seconds",1801),("confirmed_capacity_seconds",1799),("no_overage",0)]:
            with self.subTest(key=key), self.assertRaises(ValueError): c.permit(plan,{**good,key:v},now)
    def test_resume_uses_only_original_wall_and_same_permit(self):
        plan=self.plan()
        approval=dict(run_id=plan["run_id"],recipe_sha256=plan["recipe_sha256"],confirmed_max_usd=0,
                      approved_training=True,not_before_unix=10000,expires_unix=11800,account_limit_ref="A",auditor_ref="B",
                      max_seconds=1800,confirmed_capacity_seconds=1800,no_overage=True)
        intent=c.permit(plan,approval,10000)
        self.assertEqual(c.permit(plan,approval,10060,intent),intent)
        self.assertEqual(intent["deadline_unix"]-10060,1740)
        for now,bad,orig in [(11800,approval,intent),(10060,{**approval,"expires_unix":11801},intent),
                             (10060,approval,{**intent,"deadline_unix":11860}),
                             (10060,approval,{**intent,"recipe_sha256":"d"*64}),
                             (9999,approval,intent),(10060,approval,{**intent,"permit_sha256":"c"*64})]:
            with self.subTest(now=now),self.assertRaises(ValueError):c.permit(plan,bad,now,orig)
        long={**approval,"expires_unix":20000}
        bound=c.permit(plan,long,10000)
        # Both timestamps shifted together, matching each other and still within the outer permit TTL.
        with self.assertRaises(ValueError):
            c.permit(plan,long,10100,{**bound,"started_unix":10060,"deadline_unix":11860})
        self.assertEqual(c.permit(plan,long,10060)["deadline_unix"],11800)
    def test_export_allowlist(self):
        d=self.root/"export";d.mkdir();plan=self.plan()
        for name in ["adapter_model.safetensors","adapter_config.json","metrics.json"]: (d/name).write_bytes(b"synthetic not weights")
        c.save(d/"metrics.json",dict(synthetic_transport_fixture=True,training_was_not_run=True))
        with self.assertRaisesRegex(ValueError,"not verified"):c.artifact(plan,d)
        m=c.artifact(plan,d,synthetic=True);self.assertEqual({f["name"] for f in m["files"]},set(p.name for p in d.iterdir()))
        self.assertEqual(m["measurements"],{"status":"synthetic_fixture","cost_status":"not_measured"})
        metric={"score_sha256":"9"*64,"dev_cases":plan["validation_n"],"response_tokens":30,"mean_response_ce":1.1}
        c.save(d/"metrics.json",dict(scope="paired_development_only",optimizer_steps=1,probe_linf=0.01,
               provider_billing_measured=False,baseline=metric,tuned=metric,disabled=metric,reloaded=metric))
        with self.assertRaisesRegex(ValueError,"live worker evidence"):c.artifact(plan,d)
        e=dict(run_id=plan["run_id"],recipe_sha256=plan["recipe_sha256"],step=1,probe_linf=0.01,scores=["9"*64]*4,
               loaded_weights_sha256=c.filehash(d/"adapter_model.safetensors"),metrics_sha256=c.filehash(d/"metrics.json"))
        self.assertEqual(c.artifact(plan,d,evidence=e)["measurements"],{"status":"verified_local_run","cost_status":"provider_unverified"})
        with self.assertRaises(ValueError):c.artifact(plan,d,evidence={**e,"loaded_weights_sha256":"9"*64})
        for bad in [{**plan,"steps":2},{**plan,"validation_n":3}]:
            with self.assertRaisesRegex(ValueError,"not verified"):c.artifact(bad,d,evidence=e)
        valid=c.loadjson(d/"metrics.json")
        for key, value in [("mean_response_ce","1.0"),("mean_response_ce",-1),("response_tokens",0),("dev_cases",True)]:
            invalid=copy.deepcopy(valid)
            for kind in ("baseline","disabled","tuned","reloaded"):invalid[kind][key]=value
            c.save(d/"metrics.json",invalid)
            with self.assertRaisesRegex(ValueError,"not verified"):c.artifact(plan,d,evidence=e)
        c.save(d/"metrics.json",valid)
        with self.assertRaises(ValueError):c.artifact(plan,d,synthetic=True)
        (d/"optimizer.pt").write_text("private")
        with self.assertRaises(ValueError):c.artifact(plan,d)
    def test_resume_recovers_known_partial_export_only(self):
        d=self.root/"stage";c.recover_export_stage(d)
        for n in ("adapter_config.json.tmp","metrics.json.tmp","artifact_manifest.json.tmp","artifact_manifest.json"):
            (d/n).write_bytes(b"incomplete")
        (d/"adapter_model.safetensors").write_bytes(b"unverified previous step")
        c.recover_export_stage(d)
        self.assertEqual([x.name for x in d.iterdir()],["adapter_model.safetensors"])
        (d/"metrics.json.tmp").symlink_to(self.root/"train.jsonl")
        h=c.filehash(self.root/"train.jsonl")
        with self.assertRaises(ValueError):c.recover_export_stage(d)
        self.assertEqual(c.filehash(self.root/"train.jsonl"),h)
    def test_transport_fixture_has_two_complete_pairs(self):
        import struct
        from transport_fixture import make
        d=self.root/"demo";make(d)
        b=(d/"adapter_model.safetensors").read_bytes()
        length=struct.unpack("<Q",b[:8])[0];headers=c.strict(b[8:8+length])
        self.assertEqual(len(headers),4)
        for mod in ("q_proj","v_proj"):
            for side in ("A","B"):
                k=f"base_model.model.model.layers.0.self_attn.{mod}.lora_{side}.weight"
                self.assertIn(k,headers)
        self.assertEqual(c.loadjson(d/"artifact_manifest.json")["measurements"]["status"],"synthetic_fixture")
    def test_git_proof(self):
        def tree(entries):
            return b"".join(mode+b" "+name.encode()+b"\0"+bytes.fromhex(sha) for name,mode,sha in entries)
        t=tree([(n,b"100644",code_proof.gitsha("blob",(c.HERE/n).read_bytes())) for n in sorted(c.SRC)])
        trees=[t.hex()]
        for name in reversed(code_proof.PARTS):
            t=tree([(name,b"40000",code_proof.gitsha("tree",t))]);trees.insert(0,t.hex())
        commit=("tree "+code_proof.gitsha("tree",t)+"\n\nfixture\n").encode()
        proof={"commit_hex":commit.hex(),"tree_hex":trees}
        sha=code_proof.gitsha("commit",commit)
        code_proof.verify(proof,sha)
        for idx in range(len(trees)):
            bad=copy.deepcopy(proof);bad["tree_hex"][idx]+="00"
            with self.subTest(idx=idx),self.assertRaises(ValueError): code_proof.verify(bad,sha)
        with self.assertRaises(ValueError):code_proof.verify(proof,"0"*40)
    def test_no_local_path_peft(self):
        p=c.loadjson(c.HERE/"profiles.json")["4B"];conf=c.peft_config(p)
        self.assertEqual(conf["base_model_name_or_path"],"Qwen/Qwen3-4B-Instruct-2507")
        self.assertEqual(conf["revision"],p["revision"]);self.assertNotIn("auto_mapping",conf)
    def test_refuse_on_ram_before_output(self):
        plan=self.plan();allow=self.root/"permit.json"
        c.save(allow,dict(run_id=plan["run_id"],recipe_sha256=plan["recipe_sha256"],approved_training=True,
                          no_overage=True,max_seconds=1800,confirmed_capacity_seconds=1800,confirmed_max_usd=0,
                          not_before_unix=int(time.time()),expires_unix=int(time.time())+3000,account_limit_ref="FAKE:unit-test",auditor_ref="FAKE:unit-test"))
        # Outside input tree; no child process or CUDA imports.
        with tempfile.TemporaryDirectory() as outside:
            out=Path(outside)/"private"
            from types import SimpleNamespace
            a=SimpleNamespace(code_proof=self.root/"manifest.json",data=self.root,snapshot=Path(outside)/"snapshot",out=out,permit=allow,resume=False)
            with patch("code_proof.verify"),patch("prepare.memory_available",return_value=0),self.assertRaisesRegex(ValueError,"cgroup memory"):
                prepare.execute(a,plan,{"host_ram_gib":8})
            self.assertFalse(out.exists())


if __name__=="__main__": unittest.main()
