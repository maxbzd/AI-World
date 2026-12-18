"""Run the exact 218 process on an isolated synthetic world (never an existing save)."""
import json, pathlib, sqlite3, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[3]
binary = pathlib.Path(sys.argv[1]).resolve()
pack = ROOT / 'data/world/kyiv-2019'
with tempfile.TemporaryDirectory() as tmp:
    db = pathlib.Path(tmp) / 'old.db'
    def run(mode, inp=None, lost=False):
        r = subprocess.run([binary,pack,db,mode], input=inp, text=True, check=True,
                           stdout=subprocess.DEVNULL if lost else subprocess.PIPE)
        if not lost: return json.loads(r.stdout)
    def observe():
        with sqlite3.connect(db) as c:
            count = c.execute("select count(*) from events where kind='action_resolved'").fetchone()[0]
        people = run('read')['people']
        return [people[1]['cash'], people[0]['cash'],count]
    run('init'); before=observe()
    op=json.dumps({'who':2,'intent_id':'single-confirmation-239','op':{'kind':'transfer','to':1,'amount_minor':12345}})
    run('step',op,lost=True); once=observe(); run('step',op); twice=observe()
    assert once==[before[0]-12345,before[1]+12345,before[2]+1]
    assert twice==[once[0]-12345,once[1]+12345,once[2]+1]
    print(json.dumps({'source':'218 original standalone client + unchanged game core','note':'unknown supplied intent_id ignored by legacy wrapper; no established shipping GUI bug','sender_recipient_event_count':[before,once,twice]},indent=2))
