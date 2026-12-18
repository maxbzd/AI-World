"""Exact-commit offline end-to-end comparator acceptance. All answers/votes invented.
Usage: python3 -B benchmark_v2.py /exact/benchmark /exact/public212.jsonl
"""
import copy
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

def h(x):return hashlib.sha256(x).hexdigest()

def checks(src, public):
    sys.path.insert(0,str(src))
    import bench as b, example as e, public212
    res=public212.audit(public.read_bytes())
    assert res["open_cases"]==192 and res["families"]==48 and res["languages"]=={"ru":96,"uk":96}
    assert sum(res["matching_envelopes"].values())==1152 and not res["model_inferences"] and not res["external_submissions"]
    with tempfile.TemporaryDirectory(prefix="independent-benchmark-v2-") as tmp:
        d=Path(tmp)
        def cli(file,*args,want=0,reason=None):
            proc=subprocess.run([sys.executable,"-B",str(src/file),*map(str,args)],capture_output=True,text=True,timeout=10)
            assert proc.returncode==want,(proc.args,proc.stderr,proc.stdout)
            if reason: assert reason in proc.stderr,proc.stderr
            return json.loads(proc.stdout) if want==0 else None
        def dump(path,rows):path.write_bytes(b.raw(rows)+b"\n");return h(path.read_bytes())
        s=e.spec();s["cases"]=[];s["arms"]={a:s["arms"][a] for a in ("gpt","rules")}
        for root in range(8):
            for language in ("ru","uk"):
                for n in range(2 if root==0 else 1):
                    s["cases"].append(dict(id=f"case-{root}-{language}-{n}",root=f"root-{root}",language=language,
                        observation="Нужен новый маршрут домой" if language=="ru" else "Потрібен новий маршрут додому",
                        allowed_tools=[],measures=["intent"]))
        spec=d/"spec.json";reg=d/"registration.json"
        dump(spec,s);reg_info=cli("bench.py","register",spec,reg)
        rh=h(reg.read_bytes());assert reg_info["registration_sha256"]==rh and reg_info["remote_submissions"]==0
        rows=[]
        for c in s["cases"]:
            rows.append(e.attempt(s,c,"rules",b.SUCCESS,b.controls(b.raw(b.view(c)))))
            rows.append(e.attempt(s,c,"gpt",b.SUCCESS,"Вымышленный текст, не результат модели."))
        rows.append(e.attempt(s,s["cases"][0],"gpt",b.SUCCESS,"Вымышленный запасной текст.","fallback"))
        attempt=d/"attempts.json";ah=dump(attempt,rows)
        pvt=d/"panel";args=[reg,rh,attempt,ah,pvt]
        pk=cli("panel.py","pack",*args);k=json.loads((pvt/"key.json").read_bytes())
        assert pk["packets"]==36 and all(set(k["maps"][0]).isdisjoint(other) for other in k["maps"][1:])
        ballots=[{}, {}, {}]
        for i in range(3):
            packet_path=pvt/f"reviewer-{i+1}.json"; packet= json.loads(packet_path.read_bytes())
            assert h(packet_path.read_bytes())==k["packet_sha256"][i]
            assert all(set(r)=={"ticket","visible","original","rubric","vote"} for r in packet)
            for ticket,(cid,arm,metric) in k["maps"][i].items():
                assert metric=="intent"
                is0=cid.startswith("case-0-")
                win=is0 if arm=="rules" else not is0
                if cid=="case-0-ru-0" and arm=="rules":
                    ballots[i][ticket]=win if i!=1 else not win # one genuine tie-break
                else:
                    ballots[i][ticket]=win if i<2 else None
        paths=[pvt/f"ballot-{i+1}.json" for i in range(3)]
        seals=lambda bs:[pk["key_sha256"]]+[dump(f,ballot) for f,ballot in zip(paths,bs)]
        # Conflict absent from first reader but third reader marked ballot: refuse, not skip.
        bad=copy.deepcopy(ballots)
        first=next(t for t,v in k["maps"][0].items() if v[:2]==["case-0-ru-0","rules"])
        bad[0][first]=None
        cli("panel.py","reconcile",*args,*seals(bad),want=2,reason="requires two present, disagreeing primaries")
        assert not (pvt/"evaluations.json").exists()
        out=cli("panel.py","reconcile",*args,*seals(ballots)); g=pvt/"evaluations.json";gh=h(g.read_bytes())
        assert out["grades"]==36 and out["sha256"]==gh
        votes=json.loads(g.read_bytes());assert sum(len(r["votes"])==3 for r in votes)==1
        def score(reg_file,reg_seal,att,att_seal,grades,grade_seal,**kw):
            return cli("bench.py","score",reg_file,reg_seal,att,att_seal,grades,grade_seal,**kw)
        report=score(reg,rh,attempt,ah,g,gh)
        assert report["stage"]=="fixture" and report["ranking"] is None and report["launch_authorized"] is False
        assert report["flow"]["gpt"]["fallback"]==1 and report["flow"]["gpt"]["primary"]=={"primary_text":18}
        # Independent analytical interval for range length 2, 8 root means and 480 contrasts.
        want_lo=max(-1,.75-math.sqrt(math.log(2*480/.05)/4))
        for scope,n in [("all",18),("ru",9),("uk",9)]:
            r=report["comparisons"]["gpt minus rules"][scope+"/intent"]
            assert r=={"decision":"fixture_only","eligible":n,"interval":[want_lo,1],"mean":.75,"missing":0,"observed_roots":8,"paired":n},r
        partial=d/"partial.json";ph=dump(partial,votes[:-1])
        partial_report=score(reg,rh,attempt,ah,partial,ph)
        entry=partial_report["comparisons"]["gpt minus rules"]["all/intent"]
        assert entry["decision"]=="no_data" and entry["missing"]==1 and entry["mean"] is None
        changed=copy.deepcopy(rows);changed[0]["text"]="Not an output of these deterministic rules."
        x=d/"wrong-rules.json";xh=dump(x,changed)
        score(reg,rh,x,xh,g,gh,want=2,reason="primary rules text differs from exact replay")
        new=copy.deepcopy(s);new["judges"]=["else-1","else-2","else-3"];new["cases"][0]["root"]="changed"
        dump(spec,new);new_reg=d/"new.json";cli("bench.py","register",spec,new_reg);nrh=h(new_reg.read_bytes())
        assert rh!=nrh
        score(new_reg,nrh,attempt,ah,g,gh,want=2,reason="attempt from another registration")
        changed=[dict(r,registration_sha256=nrh) for r in rows]; y=d/"different-reg.json";yh=dump(y,changed)
        score(new_reg,nrh,y,yh,g,gh,want=2,reason="grade from another registration")
        # Change the actual rubric file a reviewer would see, not the claimed rubric digest.
        clone=d/"modified-code";clone.mkdir()
        for n in ("bench.py","panel.py","protocol.json","registration-v2.json"):
            (clone/n).write_bytes((src/n).read_bytes())
        schema=json.loads((clone/"registration-v2.json").read_bytes())
        schema["rubric"]["intent"]="Is the answer unrelated to the person's stated objective?"
        dump(clone/"registration-v2.json",schema)
        failed=subprocess.run([sys.executable,"-B",str(clone/"panel.py"),"pack",*map(str,args[:-1]),str(d/"must-not-produce")],
                              text=True,capture_output=True,timeout=10)
        assert failed.returncode==2 and "schema or rubric drift" in failed.stderr and not (d/"must-not-produce").exists()
    return {"open_cases":192,"local_projections":1152,"independent_synthetic_slots":18,"synthetic_grade_rows":36,
            "negative_v1_regressions_passed":4,"changed_registration_rejects_attempts_and_grades":True,
            "incomplete_pair_suppresses_estimate":True,"root_weighted_fixture_difference":.75,
            "live_gradings":0,"models_run":0,"external_submissions":0}
if __name__=="__main__":
    print(json.dumps(checks(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve()),sort_keys=True))
