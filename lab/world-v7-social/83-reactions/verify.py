"""Compare untouched synthetic R6 runs with the exact opt-in #81+#83 build.
Run from the patched checkout. Never accepts a world path as input.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

def run(executable, *args):
    out = subprocess.check_output([str(executable), *map(str, args)], text=True)
    return json.loads(out) if out.strip() else None


def rows(path):
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        return list(conn.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))


def digest(log):
    return hashlib.sha256(json.dumps(log, ensure_ascii=False).encode()).hexdigest()


def corrupt(path, binary, mutation):
    test = path.with_name(f"{mutation}.sqlite")
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as src, closing(sqlite3.connect(test)) as dst:
        src.backup(dst)
        if mutation in ("post", "recipient"):
            record_kind = "share" if mutation=="recipient" else "like"
            seq, raw = dst.execute("SELECT seq,payload FROM events WHERE kind='reaction_v7' AND json_extract(payload,'$.record.request.kind')=? LIMIT 1", (record_kind,)).fetchone()
            data = json.loads(raw)
            if mutation=="post":
                data["record"]["post_id"] += 1
            else:
                data["record"]["request"]["payload"]["recipient_account_id"] = None
        else:
            seq, raw = dst.execute("SELECT seq,payload FROM events WHERE kind='action_resolved' AND json_type(payload,'$.actions[0].reaction83')='object' LIMIT 1").fetchone()
            data=json.loads(raw)
            a=data["actions"][0]
            if mutation=="cost":
                a["minutes"]=0
            elif mutation=="effect":
                a["effects"].append([data["id"],{"type":"cash","amount":10000}])
            else:
                a["reaction83"]["event_id"]+=1
        dst.execute("UPDATE events SET payload=? WHERE seq=?", (json.dumps(data, ensure_ascii=False),seq))
        dst.commit()
    run(binary,test,"corrupt")


def one(stock,linked,probe,case,tmp):
    seed,n,days=case
    folder=tmp/str(seed)
    folder.mkdir()
    base=folder/"baseline.db"
    off=folder/"off.db"
    for binary,path in ((stock,base),(linked,off)):
        run(binary,path,seed,n,days)
    before=rows(base)
    assert rows(off)==before
    run(probe,base,"old")
    assert rows(base)==before
    posts=[delta for *_,raw in before for a in json.loads(raw).get("actions",[]) for _,delta in a["effects"] if delta["type"]=="post"]
    result={"seed":seed,"population":n,"days":days,"r6_events":len(before),"r6_posts":len(posts),
            "r6_likes":sum(x["likes"] for x in posts),"r6_comments":sum(x["comments"] for x in posts),
            "off_equals_r6_sha256":digest(before)}
    for mode in ("contract","on","control","split"):
        result[mode]=run(probe,folder/(mode+".db"),mode,seed,n,days)
    on=rows(folder/"on.db")
    assert on==rows(folder/"split.db")
    assert result["on"]["digest"]==result["split"]["digest"]
    assert result["on"]["decisions"]==result["split"]["decisions"]
    result["split_equals_full_sha256"]=digest(on)
    del result["split"]
    checked=[]
    for mutation in ("post","recipient","cost","effect","id"):
        src="contract.db" if mutation in ("post","recipient") else "on.db"
        corrupt(folder/src,probe,mutation)
        checked.append(mutation)
    result["both_replayers_rejected"]=checked
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--stock",type=Path,required=True)
    parser.add_argument("--examples",type=Path,required=True)
    parser.add_argument("--holdout",action="store_true")
    args=parser.parse_args()
    os.environ.pop("AIWORLD_SOCIAL",None)
    cases=[(83001,32,28)]
    if args.holdout:
        cases.extend([(83971,48,35),(83989,48,35)])
    with tempfile.TemporaryDirectory(prefix="social83-") as root:
        for case in cases:
            print(json.dumps(one(args.stock,args.examples/"social80",args.examples/"social83",case,Path(root)),ensure_ascii=False),flush=True)
