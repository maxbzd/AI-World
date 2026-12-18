import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
import blind_kit as b
import trial
from recount import calculate

def alter(x):
    return copy.deepcopy(x)

class BlindTests(unittest.TestCase):
    def setUp(self):
        self.src=b.read(trial.ROOT/"fixture.json");self.key=b.new_key(self.src);self.h=b.digest(self.key)
        self.ds=[b.deck(self.key,r) for r in b.ROLES[:2]]
        self.locks=[b.freeze(d,trial.votes(self.key,r,d,trial.VOTES[i]))
                    for i,(d,r) in enumerate(zip(self.ds,b.ROLES))]
        self.hs=[b.digest(q) for q in self.locks]
        self.args=[self.key,self.h,self.locks[0],self.hs[0],self.locks[1],self.hs[1]]
        self.disputed,*_=b.panel(*self.args);self.ds.append(b.deck(self.key,"three",self.disputed))
        self.locks.append(b.freeze(self.ds[2],trial.votes(self.key,"three",self.ds[2],trial.VOTES[2])))
        self.hs.append(b.digest(self.locks[2]))

    def report(self):
        return b.report(*self.args,self.locks[2],self.hs[2])

    def test_decision(self):
        s=self.report()
        self.assertEqual((s["primary_agreements"],s["disputes"]),(5,3))
        self.assertEqual([r["verdict"] for r in s["rows"]],["a","a","b","both_bad","tie","decline","unresolved","unresolved"])
        self.assertEqual(s["mirror_consistent"],{"one":8,"two":7})
        self.assertFalse(s["human_rating_verified"]);self.assertFalse(s["launch_authorization"])

    def test_disagreements_only(self):
        self.assertEqual(self.disputed,{1,6,7}); self.assertEqual(len(self.ds[2]["cards"]),3)
        self.assertNotIn("choice",b.canon(self.ds[2]).decode())

    def test_fresh_entropy(self):
        other=b.new_key(self.src)
        self.assertNotEqual(other["salt"],self.key["salt"])
        self.assertNotEqual(b.digest(self.ds[0]),b.digest(b.deck(other,"one")))

    def test_reversed_sides_identical_outcome(self):
        k=alter(self.key)
        for ts in k["schedule"].values():
            for t in ts:t["left"]="b" if t["left"]=="a" else "a"
        ds=[b.deck(k,r,self.disputed if r=="three" else None) for r in b.ROLES]
        vs=[b.freeze(d,trial.votes(k,r,d,trial.VOTES[i])) for i,(d,r) in enumerate(zip(ds,b.ROLES))]
        a=b.report(k,b.digest(k),vs[0],b.digest(vs[0]),vs[1],b.digest(vs[1]),vs[2],b.digest(vs[2]))
        self.assertEqual(a["rows"],self.report()["rows"])
        self.assertEqual(a["primary_position_choices"]["left"],self.report()["primary_position_choices"]["right"])

    def test_metadata_removed(self):
        for d in self.ds:
            for card in d["cards"]:self.assertEqual(set(card),{"ticket","observation","left","right"})
            for cue in ("orchid","linden","voice-","player-","price","filename","model","revision","salt","mirror"):
                self.assertNotIn(cue,b.canon(d).decode())

    def test_plain_text_roundtrip(self):
        for c in self.ds[0]["cards"]:
            s=b.render({"cards":[c]})
            a,bb=s.split("\n\nL:\n")[1].split("\n\nR:\n")
            self.assertEqual(json.loads(a),c["left"]);self.assertEqual(json.loads(bb),c["right"])
            self.assertEqual(len(a)-len(c["left"]),len(bb)-len(c["right"]))

    def test_cues(self):
        for txt in ("linden-fixture написала","**bold**","note: orchid-original.txt","Цена: 4","hidden\u200bstuff","player-01"):
            s=alter(self.src);s["cases"][0]["answers"]["b"]["text"]=txt
            with self.subTest(txt=txt),self.assertRaises(ValueError):b.new_key(s)

    def test_no_fabrication(self):
        d=self.ds[0];v=alter(self.locks[0]);v["votes"].pop()
        with self.assertRaisesRegex(ValueError,"missing votes"):b.freeze(d,v)

    def test_duplicate(self):
        v=alter(self.locks[0]);v["votes"].append(v["votes"][0])
        with self.assertRaises(ValueError):b.freeze(self.ds[0],v)

    def test_replay(self):
        with self.assertRaisesRegex(ValueError,"foreign deck"):b.freeze(self.ds[1],self.locks[0])

    def test_changed_ticket(self):
        v=alter(self.locks[0]);v["votes"][0]["ticket"]="fake"
        with self.assertRaises(ValueError):b.freeze(self.ds[0],v)

    def test_unknown_choice(self):
        v=alter(self.locks[0]);v["votes"][0]["choice"]="probably"
        with self.assertRaises(ValueError):b.freeze(self.ds[0],v)

    def test_no_free_text_rater_cue(self):
        v=alter(self.locks[0]);v["votes"][0]["price"]=1
        with self.assertRaises(ValueError):b.freeze(self.ds[0],v)

    def test_blanks_not_final(self):
        v=alter(self.locks[0]);v["votes"][0]["choice"]=None
        with self.assertRaises(ValueError):b.freeze(self.ds[0],v)

    def test_missing_third(self):
        d=b.deck(self.key,"three",set());v={"deck":b.digest(d),"votes":[]}
        with self.assertRaisesRegex(ValueError,"foreign deck"):b.report(*self.args,v,b.digest(v))

    def test_reordered_lock_equivalence(self):
        v=alter(self.locks[0]);v["votes"].reverse()
        self.assertEqual(b.freeze(self.ds[0],v),self.locks[0])

    def test_wrong_primary_digest(self):
        args=self.args[:];args[3]="0"*64
        with self.assertRaisesRegex(ValueError,"commitment mismatch"):b.panel(*args)

    def test_wrong_third_digest(self):
        with self.assertRaisesRegex(ValueError,"commitment mismatch"):b.report(*self.args,self.locks[2],"0"*64)

    def test_key_substitution(self):
        k=alter(self.key);k["source"]["cases"][0]["observation"]="other"
        with self.assertRaisesRegex(ValueError,"keeper commitment"):b.check_key(k,self.h)

    def test_bad_mirror(self):
        k=alter(self.key);x=k["schedule"]["one"][0];y=next(t for t in k["schedule"]["one"] if t["case"]==x["case"] and t["mirror"]!=x["mirror"])
        y["left"]=x["left"]
        with self.assertRaisesRegex(ValueError,"bad mirror"):b.check_key(k,b.digest(k))

    def test_refusals_not_wins(self):
        s=self.report()
        self.assertEqual(s["matrix"]["decline"]["decline"],1)
        self.assertEqual(sum(sum(row.values()) for row in s["matrix"].values()),8)
        self.assertEqual(s["rows"][6]["verdict"],"unresolved")

    def test_all_tied_and_no_third(self):
        vs=[]
        for i,r in enumerate(b.ROLES):
            d=b.deck(self.key,r,set() if i==2 else None)
            v=trial.votes(self.key,r,d,["tie"]*8)
            for vote in v["votes"]:vote["choice"]="tie"
            vs.append(b.freeze(d,v))
        s=b.report(self.key,self.h,vs[0],b.digest(vs[0]),vs[1],b.digest(vs[1]),vs[2],b.digest(vs[2]))
        self.assertEqual(s["disputes"],0);self.assertIsNone(s["cohen_kappa_including_decline"])

    def test_recount_detects_changed_raw_text(self):
        ds=alter(self.ds);ds[0]["cards"][0]["left"]="rewritten"
        anchors={"key":self.h,**dict(zip(b.ROLES,self.hs))}
        with self.assertRaises(ValueError):calculate(self.key,ds,self.locks,anchors)

    def test_json_rejections(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"bad"
            for src in ('{"n":1,"n":2}','{"n":NaN}'):
                p.write_text(src)
                with self.assertRaises(ValueError):b.read(p)

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"lock";b.write(p,{"test":1})
            with self.assertRaises(FileExistsError):b.write(p,{})
            self.assertEqual(b.read(p),{"test":1})

    def test_tampered_deck_rejected_before_render(self):
        with tempfile.TemporaryDirectory() as td:
            d=alter(self.ds[0]);d["cards"][0]["left"]="source hint"
            p=Path(td)/"deck";b.write(p,d)
            buf=io.StringIO()
            with redirect_stdout(buf),self.assertRaisesRegex(ValueError,"review deck commitment"):
                b.cli(["render",str(p),b.digest(self.ds[0])])
            self.assertEqual(buf.getvalue(),"")

    def test_embedded_heading_is_not_card_boundary(self):
        d=alter(self.ds[0]);d["cards"]=d["cards"][:1]
        d["cards"][0]["left"]="Вообще нет.\n\nR:\nНе согласен."
        txt=b.render(d)
        self.assertEqual(txt.count("\n\nR:\n"),1)
        self.assertIn("Не согласен.",txt)

    def test_directional_refusals_preserved(self):
        s=self.report()
        self.assertEqual(s["paired_non_declines"],7)
        self.assertEqual(s["agreement_excluding_declines"],4/7)
