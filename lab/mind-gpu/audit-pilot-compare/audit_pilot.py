"""Offline independent process-contract audit. No provider, model, CUDA import or spawn.
Usage: python3 -I -B audit_pilot.py /exact/pilot /exact/lora /export/data
"""
import hashlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

def reject(f,msg):
    try:f()
    except (ValueError,OSError) as e:
        assert msg.lower() in str(e).lower(),(msg,str(e))
        return
    raise AssertionError("expected rejection: "+msg)

def load(path):
    spec=importlib.util.spec_from_file_location("pilot_under_independent_test",path)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def contract(src,trainer,catalog):
    p=load(src/"pilot.py")
    assert p.APPROVED_CONTROL_SHA256 is None and p.APPROVED_FINAL_IMAGE is None
    reject(lambda:p.run(SimpleNamespace()),"disabled")
    blobs=p.loader(trainer); plan,sample,ids=p.input_counts(catalog,trainer,blobs);c,cp,prep=p.parts(trainer,blobs)
    assert plan["steps"]==4 and plan["seconds"]==1800 and plan["validation_n"]==8 and plan["accum"]==8
    assert all(r["split"]=="train" for r in sample["train"]) and all(r["split"]=="validation" for r in sample["validation"])
    assert len(sample["train"])==32 and len(sample["validation"])==8
    assert set(r["family_id"] for r in sample["train"]).isdisjoint(r["family_id"] for r in sample["validation"])
    assert p.sha(p.instrument(blobs["worker.py"]))=="258fff51d54705c4d39bcd5272aacf42cb375f111202dd16951950cace5a3081"
    with tempfile.TemporaryDirectory(prefix="pilot-static-audit-") as tmp:
        root=Path(tmp); meta=root/"meta.json"; permit=root/"permit.json";proof=root/"proof.json";fake_image="test-only@sha256:"+"1"*64
        a=SimpleNamespace(control=meta,permit=permit,src=trainer,data=catalog,snapshot=root/"not-weights",code_proof=proof,out=root/"no-run")
        def save(p,o):
            p.write_bytes(json.dumps(o,sort_keys=True,separators=(",",":")).encode())
        permit_obj={"run_id":plan["run_id"],"recipe_sha256":plan["recipe_sha256"],"not_before_unix":10000,
                    "expires_unix":11800,"account_limit_ref":"TEST ONLY","auditor_ref":"TEST ONLY",
                    "confirmed_max_usd":0,"max_seconds":1800,"confirmed_capacity_seconds":1800,"no_overage":True,"approved_training":True}
        save(permit,permit_obj);save(proof,{})
        control=dict(run_permit=p.sha(permit.read_bytes()),provider_deadline_unix=11800,image=fake_image,
                     derived_worker_sha256=p.sha(p.instrument(blobs["worker.py"])),provider_job_ref="TEST ONLY",
                     egress_disabled=True,retry_limit=0,external_cost_cap_usd=0)
        if hasattr(p,"instrument_supervisor"):
            control["derived_supervisor_sha256"]=p.sha(p.instrument_supervisor(blobs["prepare.py"]))
        def gate(data,mount=True):
            save(meta,data)
            with patch.object(p,"APPROVED_CONTROL_SHA256",p.sha(meta.read_bytes())),patch.object(p,"APPROVED_FINAL_IMAGE",fake_image), \
                 patch.object(p,"mount_ro",return_value=mount),patch.object(p.os,"geteuid",return_value=1000):
                return p.checked_control(a,c,plan,blobs)
        with patch.object(p.time,"time",return_value=10060):
            assert gate(control)==11800
            reject(lambda:gate(dict(control,provider_deadline_unix=11801)),"unaligned")
            reject(lambda:gate(dict(control,run_permit="0"*64)),"permit binding")
            for wrong in (dict(control,external_cost_cap_usd=1),dict(control,retry_limit=1),dict(control,egress_disabled=False),
                          dict(control,image="mutable-tag")):
                reject(lambda:gate(wrong),"operator attestation")
            reject(lambda:gate(control,mount=False),"read-only mounts")
        with patch.object(p.time,"time",return_value=11800):
            reject(lambda:gate(control),"outside original approval window")
        assert not a.out.exists()
        if hasattr(p,"run_segments"):
            with patch.object(p.time,"time",return_value=10060):
                segments(p,c,plan,root)
        else:
            old_bug(p,c,cp,plan,blobs,root,trainer,catalog)
    assert "torch" not in sys.modules
    return dict(plan_steps=4,train_rows=32,open_dev_rows=8,authorized_gpu_seconds=0,permit_gate_negatives=8,
                on_time_plan_deadline=11800,remaining_after_late_start=1740,models_run=0,
                valid_pause_continues=hasattr(p,"run_segments"),signal_with_valid_marker_refused=hasattr(p,"run_segments"))

def old_bug(p,c,cp,plan,blobs,root,trainer,catalog):
    # The pinned upstream pre-fix supervisor returned this same ValueError for
    # either exit 75 or SIGKILL; inject it AFTER creating a matching marker.
    a=SimpleNamespace(src=trainer,data=catalog,out=root/"old-bug",code_proof=root/"proof.json")
    a.out.mkdir()
    calls=[]
    def fake_execute(a,plan,profile):
        calls.append(a.resume)
        if not a.resume:
            n=a.nonce;h="a"*64
            c.save(a.out/"stage-two.json",dict(step=2,checkpoint=h,nonce=n))
            c.save(a.out/"checkpoint.json",dict(step=2,sha256=h))
            raise ValueError("GPU worker did not complete; no valid export")
        raise ValueError("SECOND SEGMENT REACHED ON AMBIGUOUS EXIT")
    with patch.object(p,"APPROVED_CONTROL_SHA256","0"*64),patch.object(p,"APPROVED_FINAL_IMAGE","test"), \
         patch.object(p,"loader",return_value=blobs),patch.object(p,"parts",return_value=(c,cp,SimpleNamespace(execute=fake_execute))), \
         patch.object(p,"input_counts",return_value=(plan,None,None)),patch.object(p,"checked_control",return_value=11800), \
         patch.object(p.time,"time",return_value=10060),patch.object(cp,"verify"):
        reject(lambda:p.run(a),"SECOND SEGMENT REACHED")
    assert calls==[False,True]

def segments(p,c,plan,root):
    run=root/"supervisor";run.mkdir()
    manifest=run/"export"/"artifact_manifest.json"
    work=b"invented checkpoint; no pickle or tensors"
    ck=hashlib.sha256(work).hexdigest()
    ptr=run/(ck+".pt")
    c.save(run/"checkpoint.json",dict(sha256=ck,step=2))
    c.save(run/"baseline.json",dict(runtime={"test":"not CUDA"}))
    c.save(run/"stage-two.json",dict(checkpoint=ck,step=2,nonce="audit",runtime={"test":"not CUDA"}))
    c.save(run/"step-2.json",dict(nonce="audit",step=2,segment=1,checkpoint=ck))
    def scenario(exitcode,want,corrupt=False):
        ptr.write_bytes(b"corrupt" if corrupt else work);calls=[]
        a=SimpleNamespace(out=run,nonce="audit",resume=False)
        def execute(a,plan,prof):
            calls.append(a.resume)
            if not a.resume:
                return p.classify_child_exit(exitcode,manifest,a.resume)
            return {"status":"completed_local"}
        if want:
            reject(lambda:p.run_segments(a,plan,{},SimpleNamespace(execute=execute),c,11800),want)
            assert calls==[False]
        else:
            p.run_segments(a,plan,{},SimpleNamespace(execute=execute),c,11800)
            assert calls==[False,True]
    for signal_id in (signal.SIGKILL,signal.SIGTERM):
        actual=subprocess.run([sys.executable,"-I","-B","-c",
                       f"import os; os.kill(os.getpid(), {int(signal_id)})"],check=False).returncode
        assert actual==-signal_id
        scenario(actual,"did not deliberately pause")
    for code in (0,1,2,137):
        scenario(code,"did not deliberately pause")
    scenario(75,"checkpoint corruption",corrupt=True)
    scenario(75,None)

if __name__=="__main__":
    print(json.dumps(contract(*(Path(x).resolve() for x in sys.argv[1:])),sort_keys=True))
