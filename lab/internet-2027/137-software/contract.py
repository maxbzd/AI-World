"""Regression contract for the local installed-product API. Two empty mock installations."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

def main():
    ap=argparse.ArgumentParser();ap.add_argument("game",type=Path);ap.add_argument("stock",type=Path)
    ap.add_argument("--expect",choices=["same","different"],default="same");a=ap.parse_args()
    def exec_(args):return subprocess.run([str(x) for x in args],text=True,capture_output=True,timeout=30)
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/"local.db";exec_([a.stock.resolve(),"new","--db",db,"--seed",137421,"--residents",4]).check_returncode()
        def ask(req):return exec_([a.game.resolve(),"software","--db",db,"--request",json.dumps(req)])
        def ok(req):
            p=ask(req);p.check_returncode();return json.loads(p.stdout)
        v=ok(dict(method="view",actor=1))
        owned=ok(dict(method="act",actor=1,scope=v['scope'],request_id="new",expected_revision=v['revision'],
                      project=0,op=dict(kind="create",title="Синтетический проект",private=True)))
        def not_installed(i):
            p=ask(dict(method="run",scope=v["scope"],actor=2,product=i,capability="count",input=[]))
            assert p.returncode!=0
            return p.stderr
        same=(not_installed(owned['event_seq'])==not_installed(owned['event_seq']+1))
        receipt=owned.get("labor_scope")
        print(json.dumps(dict(uninstalled_results_equal=same,native_clock_advanced_minutes=owned.get('native_clock_advanced_minutes'),labor_scope=receipt)))
        assert same == (a.expect=="same")
if __name__=="__main__": main()
