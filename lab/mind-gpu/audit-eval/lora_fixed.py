"""Independent small fixtures for the fixed LoRA permit/export contracts, not a model run.
Usage: python3 -B lora_fixed.py /exact/checkout/lab/mind-gpu/lora
"""
import ast
import copy
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

def rejects(f, containing):
    try:
        f()
    except (ValueError, OSError) as err:
        assert containing in str(err),(containing,str(err))
    else: raise AssertionError("should reject: "+containing)

def verify(src):
    sys.path.insert(0,str(src))
    import contract as c, prepare as p, transport_fixture as tf
    plan={"run_id":"lora-"+"a"*24,"recipe_sha256":"a"*64,"code_sha":"b"*40,"seconds":1800,
          "steps":2,"validation_n":3,"base_model":{"repo_id":"fixture","revision":"d"*40},
          "data":{"train_sha256":"e"*64,"validation_sha256":"f"*64},"adapter_type":"qlora"}
    permit=dict(run_id=plan["run_id"],recipe_sha256=plan["recipe_sha256"],expires_unix=11800,
                account_limit_ref="invented local test, not a grant",auditor_ref="independent dummy",
                confirmed_max_usd=0,max_seconds=1800,confirmed_capacity_seconds=1800,no_overage=True,approved_training=True)
    anchored='not_before_unix' in c.permit.__code__.co_consts
    if anchored: permit['not_before_unix']=10000
    intent=c.permit(plan,permit,now=10000)
    assert c.permit(plan,permit,now=10060,intent=intent)==intent
    assert intent["deadline_unix"]-10060==1740
    rejects(lambda:c.permit(plan,permit,now=11800,intent=intent),
            "outside original approval window" if anchored else "expired or altered")
    for applied,j in [(dict(permit,expires_unix=11900),intent),(permit,dict(intent,deadline_unix=11900))]:
        rejects(lambda:c.permit(plan,applied,now=10060,intent=j),"expired or altered")
    # Older heads treated writable local times as authority; the fixed contract does not.
    # No new account authorization or real reservation is created.
    loose=dict(permit,expires_unix=14000)
    anchor=c.permit(plan,loose,now=10000)
    changed=dict(anchor,started_unix=10060,deadline_unix=11860)
    if anchored:
        rejects(lambda:c.permit(plan,loose,now=10060,intent=changed),"expired or altered")
        rejects(lambda:c.permit(plan,loose,now=9999),"outside original approval window")
        assert c.permit(plan,loose,now=10060)["deadline_unix"]==11800
    else:
        assert c.permit(plan,loose,now=10060,intent=changed)["deadline_unix"]==11860
    with tempfile.TemporaryDirectory(prefix="lora-gate-audit-") as d:
        root=Path(d); fake=root/"fixture";tf.make(fake)
        m=c.loadjson(fake/"artifact_manifest.json")
        assert m["measurements"]=={"status":"synthetic_fixture","cost_status":"not_measured"}
        (fake/"artifact_manifest.json").unlink()
        rejects(lambda:c.artifact(plan,fake),"not verified training metrics")
        run=root/"run";run.mkdir(mode=0o700)
        staged=run/"export.tmp";staged.mkdir(mode=0o700)
        c.save(run/"intent.json",intent)
        snapshot=root/"snap";snapshot.mkdir()
        data=root/"data";data.mkdir()
        proof=root/"proof.json";c.save(proof,{})
        auth=root/"test-only-permit.json"
        a=SimpleNamespace(snapshot=snapshot,data=data,out=run,permit=auth,code_proof=proof,resume=True)
        c.save(auth,m)  # A local transport manifest is evidence of neither authorization nor $0.
        with patch.object(p.time,"time",return_value=10060), patch.object(p.mp,"get_context") as ctl:
            rejects(lambda:p.execute(a,plan,{}),
                    "outside original approval window" if anchored else "expired or altered")
            ctl.assert_not_called()
        c.save(auth,permit)
        class Process:
            exitcode=2
            def __init__(self,target,args): self.captured=args
            def start(self): assert self.captured[-1]==11800
            def is_alive(self): return False
            def join(self,timeout): pass
        case=SimpleNamespace(Process=Process)
        with patch("code_proof.verify"),patch.object(p.time,"time",return_value=10060), \
             patch.object(p,"memory_available",return_value=64*c.GIB), \
             patch.object(p.shutil,"disk_usage",return_value=SimpleNamespace(free=64*c.GIB)), \
             patch.object(p.mp,"get_context",return_value=case) as ctl:
            rejects(lambda:p.execute(a,plan,{"host_ram_gib":1}),"did not complete")
            ctl.assert_called_once_with("spawn")
        assert c.loadjson(run/"intent.json")==intent and not (run/"export").exists()
        stage_file=staged/"metrics.json"
        c.save(stage_file,{"original":True})
        with patch.object(c.os,"fsync",side_effect=OSError("simulated stop during metrics atomic write")):
            rejects(lambda:c.save(stage_file,{"interrupted":True}),"simulated stop")
        assert c.loadjson(stage_file)=={"original":True} and (staged/"metrics.json.tmp").exists()
        (staged/"artifact_manifest.json").write_text("{}")
        publish=run/"export"
        assert not publish.exists()
        if hasattr(c,"recover_export_stage"):
            c.recover_export_stage(staged)
            assert set(q.name for q in staged.iterdir())=={"metrics.json"}
            assert c.loadjson(stage_file)=={"original":True} and not publish.exists()
            trap=staged/"adapter_config.json.tmp";trap.symlink_to(stage_file)
            rejects(lambda:c.recover_export_stage(staged),"unexpected partial export")
            trap.unlink();(staged/"unplanned").write_text("x")
            rejects(lambda:c.recover_export_stage(staged),"unexpected partial export")
            (staged/"unplanned").unlink()
            stage_recovered=True
        else:
            # Run only the original stage setup and allowlist; no tensor/model calls.
            mod=ast.parse((src/"worker.py").read_text())
            fn=next(x for x in mod.body if isinstance(x,ast.FunctionDef) and x.name=="run")
            start=next(i for i,x in enumerate(fn.body) if isinstance(x,ast.Assign) and
                 any(isinstance(t,ast.Name) and t.id=="stage" for t in x.targets))
            isolated=ast.Module(body=fn.body[start:start+3],type_ignores=[])
            rejects(lambda:exec(compile(isolated,"worker-stage-before-fix","exec"),{"a":SimpleNamespace(out=run),"need":c.need}),
                    "unexpected partial export")
            stage_recovered=False
        artifact=root/"evidence";artifact.mkdir()
        (artifact/"adapter_model.safetensors").write_bytes(b"invented stub, never load")
        (artifact/"adapter_config.json").write_text("{}")
        metric=dict(scope="paired_development_only",optimizer_steps=2,provider_billing_measured=False,probe_linf=.1)
        for k,ce,char in [("baseline",3.5,"a"),("disabled",3.5,"a"),("tuned",3.6,"b"),("reloaded",3.6,"b")]:
            metric[k]=dict(dev_cases=3,response_tokens=13,mean_response_ce=ce,score_sha256=char*64)
        def put(i):
            c.save(artifact/"metrics.json",i)
            return dict(run_id=plan["run_id"],recipe_sha256=plan["recipe_sha256"],step=i["optimizer_steps"],
                     scores=[i[k]["score_sha256"] for k in ("baseline","disabled","tuned","reloaded")],
                     probe_linf=i["probe_linf"],loaded_weights_sha256=c.filehash(artifact/"adapter_model.safetensors"),
                     metrics_sha256=c.filehash(artifact/"metrics.json"))
        e=put(metric)
        rejects(lambda:c.artifact(plan,artifact),"missing or inconsistent live worker evidence")
        # Contract positive control only, not an attestable model result or saved artifact.
        assert c.artifact(plan,artifact,evidence=e)["measurements"]["cost_status"]=="provider_unverified"
        mutants=[dict(metric,optimizer_steps=1),dict(metric,probe_linf=0),dict(metric,training_was_not_run=True)]
        def both(k,v,left="tuned",right="reloaded"):
            return dict(metric,**{left:dict(metric[left],**{k:v}),right:dict(metric[right],**{k:v})})
        mutants += [both("dev_cases",2),both("response_tokens",12),both("mean_response_ce",-1),
                    dict(metric,disabled=dict(metric["disabled"],mean_response_ce=3.49)),
                    dict(metric,reloaded=dict(metric["reloaded"],mean_response_ce=3.61))]
        for mutant in mutants:
            e=put(mutant) # Recompute digests; rejection must be semantic, not checksum failure.
            rejects(lambda:c.artifact(plan,artifact,evidence=e),"not verified training metrics")
        e=put(metric)
        file=artifact/"metrics.json";good=file.read_bytes()
        file.write_bytes(good.replace(b"3.6",b"1e999")); rejects(lambda:c.artifact(plan,artifact,evidence=e),"not verified training metrics")
        file.write_bytes(good)
        for wrong in (dict(e,step=1),dict(e,loaded_weights_sha256="0"*64),dict(e,metrics_sha256="0"*64)):
            rejects(lambda:c.artifact(plan,artifact,evidence=wrong),"missing or inconsistent live worker evidence")
        # No Torch or worker is imported by the audit.
        assert "torch" not in sys.modules and "worker" not in sys.modules
    return {"exact_permit_remaining_seconds":1740,"permit_negative_controls":5 if anchored else 3,"metric_negative_controls":9,
            "receipt_negative_controls":4,"exact_synthetic_label":True,"local_manifest_as_permit_rejected_before_spawn":True,"resume_supervisor_deadline_unchanged":True,"stage_interruption_recovered":stage_recovered,
            "coordinated_local_deadline_mutation_rejected":anchored,"models_run":0,"usd":0}

if __name__=="__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()),sort_keys=True))
