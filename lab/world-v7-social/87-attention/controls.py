"""Compare every OFF journal against an unmodified social80 and inspect a real opt-out."""
import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

from experiment import DAY, digest, dump, events, journal, run


def control(record):
    seed = record["seed"]
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder)/"stock.db"
        out = subprocess.check_output([os.environ["BASE_80"],db,str(seed),"60","90"],
                                      env=dict(os.environ, AIWORLD_SOCIAL="OFF"))
        assert not out and record["events"] == digest(journal(db)), ("stock OFF",seed)


def opt_out(record):
    # Supplemental witness, selected after inspection. The stricter original
    # search (a payday and a meeting in one unambiguous fixed week) may be null.
    seed, reader = 87110, 7
    rows, obs = run(seed,"C")
    assert digest(rows)==record["events"] and digest(obs)==record["decisions"]
    _,_,_,network,paid,met,labels = events(rows)
    assert reader not in network and not any(x["reader"]==reader for x in obs)
    a,b = 45*DAY,52*DAY
    assert not any(a<=t<b for t in labels[reader])
    assert any(a<=t<b for _,t,_ in met[reader])
    return dict(seed=seed,mode="C",reader=reader,interval=[a,b],feed_labels_90d=labels[reader],
                paid_90d=paid[reader],met_90d=met[reader],journal=digest(rows),
                adapter_decisions=0,stock_public_actions=0)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    p = argparse.ArgumentParser()
    p.add_argument("records",type=Path)
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    data=json.loads(args.records.read_text())
    off=[row for row in data if row["mode"]=="OFF"]
    assert len(off)==12
    for row in off:
        control(row)
    print("12/12 independent OFF journal digests match stock",off[0]["seed"],off[-1]["seed"])
    if args.out:
        record=next(x for x in data if x["seed"]==87110 and x["mode"]=="C")
        dump(args.out,opt_out(record))
