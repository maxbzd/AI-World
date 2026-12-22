"""Exercise QA's three counterexamples on truly issued, synthetic R6 receipts."""
import argparse,json,os,sqlite3,subprocess,tempfile
from contextlib import closing
from pathlib import Path
from productcheck import audit,Invalid,need
from run import manual
import editions

def copy_snapshot(src,dst):
    with closing(sqlite3.connect(src.resolve().as_uri()+"?mode=ro",uri=True)) as a,closing(sqlite3.connect(dst)) as b:
        a.backup(b)

def evidence(game,stock,fixture,seed):
    shop=game.with_name("aiworld-appstores");report=[]
    with tempfile.TemporaryDirectory(prefix="155-receipts-") as root:
        root=Path(root);original=root/"original.db";market=root/"market.db"
        manual_ok=manual(stock,game,seed,inspect_copy=lambda f:copy_snapshot(f,original))
        editions_ok=editions.test(game,stock,fixture,seed,inspect_copy=lambda f:copy_snapshot(f,market))
        good=audit(original,game_bin=game);real=audit(market,game_bin=game,store_bin=shop)
        p=next(x for x in good["projects"] if x["buyers"])
        buyer=p["buyers"][0]; founder=p["founder"]; stranger=next(i for i in range(1,31) if i not in (founder,buyer))
        store=real["storefronts"][0]
        def edit_event(db,seq,fn,subject=None):
            raw=db.execute("SELECT payload FROM events WHERE seq=?",(seq,)).fetchone();need(raw,"missing test input")
            obj=json.loads(raw[0]);fn(obj)
            need(db.execute("UPDATE events SET payload=? WHERE seq=?",(json.dumps(obj,ensure_ascii=False,separators=(',',':')),seq)).rowcount==1,"mutation missing")
            if subject is not None:db.execute("UPDATE events SET subject=? WHERE seq=?",(subject,seq))
        def fake_lead(db):
            def edit(e):
                e["id"]=stranger;e["effects"][0][0]=stranger
            edit_event(db,p["ready_seq"],edit,stranger)
        def divert(db):
            def edit(e):
                lines=[line for line in e["effects"] if line[1]["type"]=="cash" and line[1]["amount"]>0]
                need(len(lines)==1 and lines[0][0]==founder,"not a sole-recipient control")
                lines[0][0]=stranger
            edit_event(db,manual_ok["purchase_seq"],edit)
        def customers(db,phantom):
            # Preserve revisions, times, balances, existing receipt fields and all later genuine events.
            # One case has no such resident; the other has a real resident but no such accepted opening.
            for seq in store["visit_refs"]:
                def mutate(e):
                    q=e["record"]["request"];original_actor=q["actor"]
                    chosen=777777 if phantom else next(i for i in range(1,25) if i not in (q["product"]["owner"],original_actor))
                    q["actor"]=chosen
                edit_event(db,seq,mutate)
        def unseal(db):
            need(db.execute("DELETE FROM meta WHERE key='appstores149_seal_v1'").rowcount==1,"no seal to remove")
        for n,(name,source,edit,reason) in enumerate([
            ("outsider_ready_without_handover",original,fake_lead,"current lead"),
            ("divert_sole_owner_credit",original,divert,"entitled recipients"),
            ("nonexistent_repeat_visitor",market,lambda db:customers(db,True),"observed resident"),
            ("other_real_resident_not_in_receipt",market,lambda db:customers(db,False),"native storefront receipt replay"),
            ("removed_market_receipt_seal",market,unseal,"missing native storefront receipt seal")]):
            out=root/(str(n)+".db");copy_snapshot(source,out)
            with closing(sqlite3.connect(out)) as c:edit(c);c.commit()
            try:audit(out,game_bin=game,store_bin=shop)
            except Invalid as err:
                need(reason in str(err),f"{name}: unexpected refusal {err}");msg=str(err)
            else:raise Invalid("false acceptance: "+name)
            if source==original:cmd=[str(game),"report","--db",str(out),"--sample","0"]
            else:cmd=[str(shop),"--db",str(out),"view","--owner",str(store["owner"]),"--work",str(store["work"])]
            host=subprocess.run(cmd,capture_output=True,text=True,env=dict(os.environ,AIWORLD_APPSTORES="1"),timeout=60)
            need(host.returncode!=0,f"native accepted {name}")
            report.append({"case":name,"stand":"rejected","reason":msg,"native_replay":"rejected"})
        need(audit(original,game_bin=game)==good and audit(market,game_bin=game,store_bin=shop)==real,"positive control changed")
        return {"seed":seed,"original_work_seq":p["id"],"real_ready_seq":p["ready_seq"],
            "genuine_credit_seq":manual_ok["purchase_seq"],"genuine_buyer":buyer,
            "genuine_opens":store["visit_refs"],"genuine_returns":store["repeat_different_days"],
            "edition_control":editions_ok,"cases":report,"originals_unchanged":True}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("game","stock","fixture"):p.add_argument("--"+k,required=True,type=Path)
    p.add_argument("--seed",type=int,default=155031);a=p.parse_args()
    print(json.dumps(evidence(a.game.resolve(),a.stock.resolve(),a.fixture.resolve(),a.seed),indent=2))
