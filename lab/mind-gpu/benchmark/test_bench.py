import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import bench as b
import example as ex
import panel as p

D=Path(__file__).resolve().parent
class Bench(unittest.TestCase):
    def setUp(self):
        self.s,self.rs=ex.data()
        self.c=self.s["cases"][0]
    def test_equal_input(self):
        expected=b.raw(b.view(self.c)).decode()
        for a in self.s["arms"].values():
            w=b.make_wire(a,self.c);self.assertEqual(w["visible_sha256"],b.digest(expected.encode()))
            body=w["body"]
            self.assertIn(expected,[body.get("input"),body.get("visible_json"),
                (body.get("messages") or [{}])[0].get("content"),
                (body.get("contents") or [{"parts":[{}]}])[0]["parts"][0].get("text")])
            self.assertEqual(w["transport"],"disabled")
            self.assertNotIn("demo-ru",str(w));self.assertNotIn("secrets",str(w))
    def test_rules_no_reserved_syntax(self):
        a=b.controls(b.raw(b.view(self.c)));self.assertIn("без зрителей",a)
        self.c.update(observation="Нужно сверить расписание.")
        self.assertIn("расписание",b.controls(b.raw(b.view(self.c))))
    def test_reject_leaks(self):
        for field in ["oracle","expected","family_answer","split"]:
            with self.subTest(field=field):
                s=copy.deepcopy(self.s);s["cases"][0][field]="1"
                with self.assertRaises(ValueError): b.freeze(s)
    def test_reject_unregistered_mode(self):
        self.s["arms"]["gpt"]["mode"]="live.fetch"
        with self.assertRaises(ValueError): b.freeze(self.s)
    def test_reject_aliased_custody_and_rules(self):
        for modify in [lambda s:s.update(train_owner=s["data_owner"]),
                       lambda s:s["arms"]["rules"].update(revision="0"*64),
                       lambda s:s["judges"].__setitem__(1,s["judges"][0])]:
            s=copy.deepcopy(self.s);modify(s)
            with self.assertRaises(ValueError): b.freeze(s)
    def test_empty_and_hidden_tool(self):
        self.c["allowed_tools"]=["not a name"]
        with self.assertRaises(ValueError):b.freeze(self.s)
    def test_wrong_source_revision_or_input(self):
        for field in ["visible_sha256","arm_sha256","run"]:
            rows=copy.deepcopy(self.rs);rows[0][field]="x"
            with self.assertRaises(ValueError):b.ledger(self.s,rows,[])
    def test_duplicate_primary(self):
        with self.assertRaises(ValueError):b.ledger(self.s,self.rs+self.rs[:1],[])
    def test_preserve_absent(self):
        o=b.report(self.s,[],[])
        self.assertEqual(o["flow"]["gpt"]["primary"],{"no_record":2})
    def test_fallback_never_used(self):
        o=b.report(self.s,self.rs,[])
        self.assertEqual(o["flow"]["own"],{"planned":2,"primary":{"error":2},"fallback":2,"retry":0})
        self.assertEqual(o["comparisons"]["own minus rules"]["all/intent"]["decision"],"no_data")
        self.assertEqual(o["flow"]["gpt"]["primary"],{"not_sent":2})
        self.assertIsNone(o["ranking"])
    def test_broken_status(self):
        self.rs[0]["status"]="not_sent"
        with self.assertRaises(ValueError):b.ledger(self.s,self.rs,[])
    def grade(self,m="intent",a="rules"):
        r=next(r for r in self.rs if r["arm"]==a)
        return {"registration_sha256":b.registration_sha256(self.s),"case":r["case"],"arm":a,"run":r["run"],"metric":m,"text_sha256":b.digest((r["text"] or "").encode()),"votes":[True,True],"event":None}
    def test_no_self_reported_effect(self):
        with self.assertRaises(ValueError):b.ledger(self.s,self.rs,[self.grade("effect")])
    def test_wrong_engine_receipt_rejected(self):
        self.s["engine_sha"]="a"*40
        r=ex.attempt(self.s,self.c,"rules","primary_text",b.controls(b.raw(b.view(self.c))))
        self.rs=[r]
        g=self.grade("effect");g["event"]={"engine_sha":"b"*40,"replay_sha256":"1"*64,"source":"independently_verified_replay"}
        with self.assertRaises(ValueError):b.ledger(self.s,self.rs,[g])
        g["event"]["engine_sha"]=self.s["engine_sha"]
        b.ledger(self.s,self.rs,[g])
        self.s["engine_sha"]=None
        new_reg=b.registration_sha256(self.s)
        g["registration_sha256"]=r["registration_sha256"]=new_reg
        with self.assertRaisesRegex(ValueError,"only engine evidence"):b.ledger(self.s,self.rs,[g])
    def test_mock_cannot_be_a_custodied_candidate(self):
        self.s["stage"]="custodied"
        with self.assertRaises(ValueError):b.freeze(self.s)
    def test_failure_cannot_be_graded(self):
        with self.assertRaises(ValueError):b.ledger(self.s,self.rs,[self.grade(a="gpt")])
    def test_grade_binds_original_and_disagreement(self):
        for patch in [{"text_sha256":"0"*64},{"votes":[True,False]},{"votes":[True,True,True]},{"votes":[1,1]}]:
            with self.assertRaises(ValueError):b.ledger(self.s,self.rs,[dict(self.grade(),**patch)])
        b.ledger(self.s,self.rs,[dict(self.grade(),votes=[True,False,False])])
    def test_sparse_scopes(self):
        x=b.report(self.s,self.rs,[self.grade()])
        self.assertEqual(x["comparisons"]["gpt minus rules"]["ru/intent"]["missing"],1)
    def test_root_weighting_and_missing_gate(self):
        s=ex.spec();rows=[];grades=[]
        s["cases"]=[dict(self.c,id=f"{i}-{j}",root=f"root-{i}",measures=["intent"])
                    for i in range(8) for j in range(9 if i==0 else 1)]
        registration=b.registration_sha256(s)
        for c in s["cases"]:
            first=c["root"]=="root-0"
            for a,val in [("gpt",not first),("rules",first)]:
                text=b.controls(b.raw(b.view(c))) if a=="rules" else "invented"
                r=ex.attempt(s,c,a,"primary_text",text); rows.append(r)
                grades.append({"registration_sha256":registration,"case":c["id"],"arm":a,"run":s["run"],"metric":"intent",
                               "votes":[val,val],"text_sha256":b.digest(text.encode()),"event":None})
        cell=lambda:slice_value(s,rows,grades)
        self.assertEqual(cell()["mean"],.75);self.assertEqual(cell()["decision"],"fixture_only")
        grades.pop();self.assertEqual(cell()["decision"],"no_data");self.assertIsNone(cell()["mean"])
    def test_panel_no_method_metadata(self):
        keys,packets=p.packets(self.s,self.rs)
        self.assertEqual(len(packets[0]),8);self.assertFalse(set(keys[0]) & set(keys[1]))
        for packet in packets:
            self.assertEqual(set(packet[0]),{"ticket","visible","original","rubric","vote"})
            self.assertNotIn("demo-ru",str(packet));self.assertNotIn("receipt",str(packet))
    def test_ballots_disagreement(self):
        keys,packets=p.packets(self.s,self.rs)
        bs=[{t:x for t in k} for k,x in zip(keys,[True,False,None])]
        self.assertEqual(p.bind(self.s,self.rs,keys,bs),[])
        bs[2]={k:False for k in keys[2]}; self.assertEqual(len(p.bind(self.s,self.rs,keys,bs)),8)
        bs[1]={k:True for k in keys[1]}
        with self.assertRaises(ValueError):p.bind(self.s,self.rs,keys,bs)
    def test_rules_primary_bytes_cannot_be_substituted(self):
        for text in ["Invented rules output", self.rs[0]["text"] + " ", self.rs[0]["text"].swapcase()]:
            rows=copy.deepcopy(self.rs)
            rows[0]["text"]=text
            with self.assertRaisesRegex(ValueError,"exact replay"):
                b.ledger(self.s,rows,[])
        b.ledger(self.s,self.rs,[])
    def test_attempt_and_grade_bound_to_each_registration_change(self):
        grade=self.grade()
        for clone,change in [
            ("judges",lambda s:s.update(judges=["r4","r5","r6"])),
            ("roots",lambda s:s["cases"][0].update(root="other-root")),
            ("eligibility",lambda s:s["cases"][0]["measures"].remove("effect")),
        ]:
            with self.subTest(change=clone):
                alt=copy.deepcopy(self.s); change(alt)
                self.assertNotEqual(b.registration_sha256(alt), b.registration_sha256(self.s))
                with self.assertRaisesRegex(ValueError,"attempt from another registration"):
                    b.ledger(alt,self.rs,[])
                # Fresh attempts legitimately acquired on the changed plan cannot reuse an old grade.
                fresh=[dict(r,registration_sha256=b.registration_sha256(alt)) for r in self.rs]
                b.ledger(alt,fresh,[])
                with self.assertRaisesRegex(ValueError,"grade from another registration"):
                    b.ledger(alt,fresh,[grade])
    def test_v1_and_changed_claimed_rubric_are_not_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"registration.json"
            for f in [{"protocol_sha256":b.digest(b.PBYTES),"plan":self.s},
                      dict(b.freeze(self.s),rubric_sha256="0"*64)]:
                file.write_bytes(b.raw(f)+b"\n")
                with self.assertRaises(ValueError): b.reopen(file,b.digest(file.read_bytes()))
    def test_changed_rubric_source_fails_closed_with_existing_registration(self):
        with tempfile.TemporaryDirectory() as tmp:
            pth=Path(tmp)
            for f in ("bench.py","panel.py","example.py","protocol.json","registration-v2.json"):
                shutil.copy(D/f,pth/f)
            def run(name,*args):
                return subprocess.run([sys.executable,"-B",str(pth/name),*map(str,args)],capture_output=True,text=True)
            data=pth/"data";self.assertEqual(run("example.py",data).returncode,0)
            reg=pth/"reg.json";self.assertEqual(run("bench.py","register",data/"spec.json",reg).returncode,0)
            registered=b.digest(reg.read_bytes()); ar=data/"attempts.json";ah=b.digest(ar.read_bytes())
            schema=pth/"registration-v2.json"; orig=schema.read_text()
            schema.write_text(orig.replace("preserve the resident", "ignore the resident"))
            corrupted=run("panel.py","pack",reg,registered,ar,ah,pth/"private")
            self.assertEqual(corrupted.returncode,2,corrupted.stderr)
            self.assertIn("rubric drift",corrupted.stderr)
            self.assertFalse((pth/"private").exists())
            self.assertEqual(run("bench.py","register",data/"spec.json",pth/"bad.json").returncode,2)
    def test_third_vote_on_any_missing_primary_is_rejected(self):
        keys,_=p.packets(self.s,self.rs)
        def ballots(vs): return [{t:v for t in k} for k,v in zip(keys,vs)]
        for present in [[None,True],[False,None],[None,None]]:
            self.assertEqual(p.bind(self.s,self.rs,keys,ballots(present+[None])),[])
            for extra in [True,False]:
                with self.assertRaisesRegex(ValueError,"two present"):
                    p.bind(self.s,self.rs,keys,ballots(present+[extra]))
    def test_nonfinite_duplicate_json(self):
        for x in ['{"a":1,"a":2}','{"a":NaN}']:
            with self.assertRaises(ValueError):b.parse(x)
    def test_operator_cli_and_context_substitution(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);x=d/"data";k=d/"private"
            def run(file,args,good=True):
                res=subprocess.run([sys.executable,"-B",str(D/file),*map(str,args)],capture_output=True,text=True)
                self.assertEqual(res.returncode,0 if good else 2,res.stderr)
                return res.stdout
            run("example.py",[x]); spec=x/"spec.json";reg=x/"registration.json"
            run("bench.py",["register",spec,reg]);run("bench.py",["register",spec,reg],False)
            rh=b.digest(reg.read_bytes()); ar=x/"attempts.json"; ah=b.digest(ar.read_bytes()); ev=x/"evaluations.json";eh=b.digest(ev.read_bytes())
            for arm in self.s["arms"]: run("bench.py",["wire",reg,rh,"demo-ru",arm])
            run("bench.py",["rules",reg,rh,"demo-uk"]); run("bench.py",["wire",reg,"0"*64,"demo-ru","gpt"],False)
            s=json.loads(run("bench.py",["score",reg,rh,ar,ah,ev,eh]));self.assertEqual(s["flow"]["claude"]["planned"],2)
            run("bench.py",["score",reg,rh,ar,ah,ev,"0"*64],False)
            args=[reg,rh,ar,ah,k];o=json.loads(run("panel.py",["pack",*args]));seals=[o["key_sha256"]]
            for i in range(3):
                items=b.parse((k/f"reviewer-{i+1}.json").read_bytes())
                data=b.raw({t["ticket"]:True if i<2 else None for t in items})
                (k/f"ballot-{i+1}.json").write_bytes(data);seals.append(b.digest(data))
            alt=x/"alternate.json";alt.write_bytes(b.raw(self.rs[:-1]))
            run("panel.py",["reconcile",reg,rh,alt,b.digest(alt.read_bytes()),k,*seals],False)
            grades=json.loads(run("panel.py",["reconcile",*args,*seals]));self.assertEqual(grades["grades"],8)
            eva=k/"evaluations.json"; self.assertTrue(all(g["registration_sha256"]==rh for g in b.parse(eva.read_bytes())))
            self.assertEqual(json.loads(run("bench.py",["score",reg,rh,ar,ah,eva,grades["sha256"]]))["registration_sha256"],rh)
    def test_full_positive_paired_cli_replay(self):
        # Invented, double-judged outputs for both languages repeated in each of eight roots.
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            def write(path,obj):
                path.write_bytes(b.raw(obj)+b"\n")
                return b.digest(path.read_bytes())
            def run(file,*args):
                r=subprocess.run([sys.executable,"-B",str(D/file),*map(str,args)],capture_output=True,text=True)
                self.assertEqual(r.returncode,0,r.stderr)
                return json.loads(r.stdout)
            s=ex.spec();s["cases"]=[dict(c,id=f"{c['id']}{i}",root=f"root-{i}",measures=["intent"])
                                   for i in range(8) for c in s["cases"]]
            s["arms"]={a:arm for a,arm in s["arms"].items() if a in {"rules","own"}}
            src=d/"spec";write(src,s);reg=d/"registration"
            r=run("bench.py","register",src,reg)["registration_sha256"]
            attempts=[]
            for c in s["cases"]:
                observed=run("bench.py","rules",reg,r,c["id"])
                self.assertEqual(observed["registration_sha256"],r)
                attempts += [ex.attempt(s,c,"rules",b.SUCCESS, observed["text"]),
                             ex.attempt(s,c,"own",b.SUCCESS,"Условный пример: репетиция наедине, без приглашений.")]
            path=d/"attempts";a=write(path,attempts);private=d/"private"
            cp=run("panel.py","pack",reg,r,path,a,private)
            seals=[]
            for i in range(3):
                inputs=b.parse((private/f"reviewer-{i+1}.json").read_bytes())
                values={row["ticket"]:row["original"].startswith("Условный") if i<2 else None for row in inputs}
                seals.append(write(private/f"ballot-{i+1}.json",values))
            reconcile=run("panel.py","reconcile",reg,r,path,a,private,cp["key_sha256"],*seals)
            self.assertEqual(reconcile["grades"],32)
            res=run("bench.py","score",reg,r,path,a,private/"evaluations.json",reconcile["sha256"])
            cells=res["comparisons"]["own minus rules"]
            for scope,n in [("all",16),("ru",8),("uk",8)]:
                one=cells[f"{scope}/intent"]
                self.assertEqual((one["decision"],one["paired"],one["observed_roots"],one["mean"]),("fixture_only",n,8,1.0))
            self.assertFalse(res["launch_authorized"]);self.assertIsNone(res["ranking"])
def slice_value(s,rs,gs): return b.report(s,rs,gs)["comparisons"]["gpt minus rules"]["all/intent"]
if __name__=="__main__":unittest.main()
