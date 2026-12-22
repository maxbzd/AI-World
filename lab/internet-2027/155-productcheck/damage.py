"""Faults only in disposable, fictional, closed saves generated in this process."""
import argparse, json, shutil, sqlite3, tempfile
from contextlib import closing
from pathlib import Path
from productcheck import audit,Invalid,need
from run import cli,run,digest

def check(stock,game):
    with tempfile.TemporaryDirectory(prefix="155-damage-") as td:
        td=Path(td); db=td/"source.db"
        cli(stock,"new","--db",db,"--residents",20,"--seed",150001)
        run(game,db,10,True)
        reference=audit(db,game_bin=game);project=reference["projects"][0]
        source=project["id"];work=next(n["seq"] for n in project["trace"] if n["op"]=="work")
        edits=[
            ("missing_terms", "DELETE FROM founding_150_data WHERE seq=?", (source,)),
            ("header_actor", "UPDATE events SET subject=777777 WHERE seq=?", (source,)),
            ("wrong_cost", "UPDATE events SET payload=replace(payload,'-75','-74') WHERE seq=?", (work,)),
            ("invalid_project", "UPDATE founding_150_data SET product=777777 WHERE seq=?", (work,)),
            ("gap","DELETE FROM events WHERE seq=2",()),
            ("detached_tail","DELETE FROM events WHERE seq=(SELECT MAX(seq) FROM events)",()),
        ]
        result=[]
        for i,(name,sql,params) in enumerate(edits):
            out=td/f"fault-{i}.db";shutil.copyfile(db,out)
            with closing(sqlite3.connect(out)) as c:
                if name=="wrong_cost":
                    need("-75" in c.execute("SELECT payload FROM events WHERE seq=?",params).fetchone()[0],"fault did not match")
                need(c.execute(sql,params).rowcount==1,"fault was not injected");c.commit()
            try:audit(out,game_bin=game)
            except Invalid as e:reason=str(e)
            else:raise Invalid(f"corruption accepted: {name}")
            # Check the native player independently; don't assume it has the same boundary.
            import subprocess
            cmd=subprocess.run([str(game),"report","--db",str(out),"--sample","0"],capture_output=True,text=True,timeout=90)
            result.append({"fault":name,"audit":"refused","reason":reason,"native_report_refused":cmd.returncode!=0})
        need(digest(audit(db,game_bin=game))==digest(reference),"untouched control changed")
        return {"seed":150001,"control_sha256":reference["event_sha256"],"faults":result}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--stock",type=Path,required=True);p.add_argument("--game",type=Path,required=True)
    a=p.parse_args();print(json.dumps(check(a.stock.resolve(),a.game.resolve()),indent=2))
