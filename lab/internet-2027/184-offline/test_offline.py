"""Unit and offline transport contracts; no fake result is a model-quality measurement."""
import contextlib
import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sp = importlib.util.spec_from_file_location("offline184", ROOT/"scripts/offline_world.py")
o = importlib.util.module_from_spec(sp)
sp.loader.exec_module(o)


class Fixture:
    """Transport fixture only. No model, weights, inference or simulator are claimed."""
    model = object()
    weight_id = "a"*64
    def __init__(self, topics=None):
        self.topics = topics or ["actions","time","decisions"]
        self.calls = 0
    def chat(self, *_):
        self.calls += 1
        return {"choices":[{"message":{"content":json.dumps({"topics":self.topics})}}]}


class Contracts(unittest.TestCase):
    def test_rules_offline(self):
        backend=o.Backend("rules",None,3)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"HTTPS_PROXY":"example","GROQ_API_KEY":"not-a-key","AIWORLD_NET_FAULT":"1"}):
            with mock.patch("socket.socket",side_effect=AssertionError("must not bind or connect")), o.engine_profile(backend,d) as (flags,env):
                self.assertEqual(flags, ["--mind","mock"])
                self.assertFalse(set(("HTTPS_PROXY","GROQ_API_KEY","AIWORLD_NET_FAULT")) & env.keys())
                self.assertEqual(list(Path(d).iterdir()),[])
    def test_weights_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"weights"; f.write_bytes(b"not a model")
            for val in [None, str(f), d, str(f)+".missing","https://example.invalid/w","//host/share/w",r"\\host\share\w"]:
                with self.subTest(val=val), self.assertRaises(o.OfflineError):
                    o.Backend("cpu",val,0)
            with self.assertRaises(o.OfflineError):
                o.Backend("rules",str(f),1)
    def test_missing_runtime_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"weights"; f.write_bytes(b"GGUF")
            with mock.patch.dict("sys.modules", {"llama_cpp":None}), self.assertRaisesRegex(o.OfflineError,"не установлен"):
                o.Backend("cpu",str(f),0)
    def test_no_silent_gpu_downgrade(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"weights"; f.write_bytes(b"GGUF")
            lib=mock.Mock(); lib.llama_supports_gpu_offload.return_value=False
            with mock.patch.dict("sys.modules",{"llama_cpp":lib}), self.assertRaisesRegex(o.OfflineError,"GPU"):
                o.Backend("gpu",str(f),0)
            lib.Llama.assert_not_called()
    def test_restricted_reading(self):
        state={"now_minute":1440,"event_counts":{},"last_carried_out":None,"actions_seen":0,"actions_carried_out":0}
        rules=o.render_reading(state); self.assertFalse(rules["published"])
        self.assertEqual(rules["selection_source"],"rules")
        self.assertNotIn("№",rules["retelling"])
        out=o.render_reading(state,Fixture())
        self.assertEqual(out["wording_source"],"event_templates")
        for choices in [["time"]*3,["time","actions","secret"],["time","actions",{}],["time"]]:
            with self.subTest(choices=choices), self.assertRaises(o.OfflineError):
                o.render_reading(state,Fixture(choices))
    def test_real_loopback_protocol_fake_backend(self):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture()
            with o.engine_profile(f,d) as (flags,env):
                import re
                conf=Path(flags[-1]).read_text()
                url=re.search(r'base_url="([^"]+)"',conf)[1]+"/chat/completions"
                self.assertTrue(url.startswith("http://127.0.0.1:"))
                body={"model":flags[1],"messages":[{"role":"user","content":"fixture"}],"max_tokens":16}
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                def send(key):
                    return opener.open(urllib.request.Request(url,data=json.dumps(body).encode(),headers={"Authorization":"Bearer "+key}),timeout=2)
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    send("wrong session")
                self.assertEqual(failure.exception.code,403); self.assertEqual(f.calls,0)
                with send(env["AIWORLD_OFFLINE_SESSION"]) as resp:
                    self.assertEqual(json.load(resp)["model"],flags[1]); self.assertEqual(f.calls,1)
            self.assertFalse(Path(flags[-1]).exists())
    def test_no_fabricated_events_or_private_text(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"fixture.sqlite"
            with contextlib.closing(sqlite3.connect(path)) as c:
                c.executescript("CREATE TABLE events(seq INTEGER,t INTEGER,kind TEXT,payload TEXT);CREATE TABLE llm_calls(kind TEXT,model TEXT);CREATE TABLE meta(key TEXT,value TEXT);")
                c.execute("INSERT INTO events VALUES(1,0,'world_created',?)",(json.dumps({"seed":2}),))
                c.execute("INSERT INTO meta VALUES('now','20')")
                for seq,ok in [(4,True),(6,False)]:
                    c.execute("INSERT INTO events VALUES(?,10,'action_resolved',?)",(seq,json.dumps({"actions":[{"ok":ok,"note":"PRIVATE-CONTENT","effects":[]}]})))
                c.commit()
            val=o.snapshot(path); self.assertEqual(val["last_carried_out"],{"seq":4,"at_minute":10})
            self.assertEqual((val["actions_seen"],val["actions_carried_out"]),(2,1))
            self.assertNotIn("PRIVATE-CONTENT",json.dumps(val))
            self.assertEqual(o.snapshot(path),val)
    def test_last_successful_action_is_chronological_then_seq(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"out_of_order.sqlite"
            with contextlib.closing(sqlite3.connect(path)) as c:
                c.executescript("CREATE TABLE events(seq INTEGER,t INTEGER,kind TEXT,payload TEXT);CREATE TABLE llm_calls(kind TEXT,model TEXT);CREATE TABLE meta(key TEXT,value TEXT);")
                c.execute("INSERT INTO events VALUES(1,0,'world_created',?)",(json.dumps({"seed":2}),))
                c.execute("INSERT INTO meta VALUES('now','30')")
                # Last seq and latest attempted minute are both *wrong*; use latest successful
                # minute and highest seq when more than one successful row shares that minute.
                data=[(3,20,[True]),(4,7,[True]),(5,20,[False,True]),(6,25,[False]),(7,8,[True])]
                for seq,at,oks in data:
                    c.execute("INSERT INTO events VALUES(?,?,'action_resolved',?)",
                              (seq,at,json.dumps({"actions":[{"ok":ok} for ok in oks]})))
                c.commit()
                original=c.execute("SELECT * FROM events ORDER BY seq").fetchall()
            actual=o.snapshot(path)
            self.assertEqual(actual["last_carried_out"],{"seq":5,"at_minute":20})
            self.assertEqual((actual["actions_seen"],actual["actions_carried_out"]),(6,4))
            reading=o.render_reading(actual)
            self.assertIn("№5, минута 20",reading["comment"])
            self.assertIn("№5, минута 20",reading["retelling"])
            self.assertNotIn("№7",reading["retelling"])
            with contextlib.closing(o.db_open(path)) as c:
                self.assertEqual(c.execute("SELECT * FROM events ORDER BY seq").fetchall(),original)

    def test_snapshot_uses_one_read_transaction(self):
        # A game may be progressing between queries. All report fields share a SQLite snapshot.
        queries=[]
        real=o.db_open
        def watched(path):
            con=real(path); con.set_trace_callback(queries.append); return con
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"empty.sqlite"
            sqlite3.connect(db).close()
            with mock.patch.object(o,"db_open",watched), self.assertRaises(sqlite3.Error):
                o.snapshot(db)
            self.assertTrue(queries and queries[0]=="BEGIN")

    def test_partial_native_failure_never_publishes_world(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); dest=d/"result"
            args=SimpleNamespace(output=dest,binary=__file__,pack=d,residents=12,days=1,seed=5,
                                 profile="rules",weights=None,age=29,sex="female",hero="Вымышленная",about="условный пример")
            def broken(binary,pack,db,cmd,args,env):
                if cmd=="new":
                    db.write_bytes(b"unfinished");return 1
                raise o.OfflineError("injected native failure")
            with mock.patch.object(o,"native",side_effect=broken), self.assertRaises(o.OfflineError):
                o.play(args)
            self.assertEqual(list(d.iterdir()),[])

    def test_missing_db_is_not_created(self):
        with tempfile.TemporaryDirectory() as d:
            missing=Path(d)/"missing.sqlite"
            with self.assertRaises(sqlite3.Error):
                o.snapshot(missing)
            self.assertFalse(missing.exists())


if __name__=="__main__":
    unittest.main(verbosity=2)
