"""Verify one *local synthetic* AI World build through its normal club menu API.
No target URL, credentials or external input/save are accepted. No raw content is emitted.
The supplied game always owns the temporary save; no SQL modifications.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from privacycheck import tokens, detect

STOCK = "afd987bde29818b5c8ed230717083658ca30a098056e0585aa23fa78d5740238"
SERVER = "010b5316cbf2a60d8a5c642646af2fc37d3993d46c14257a8560a5aa872cd6d2"
RUNTIME = "f4728b0649d204726e62eeae076afda8f72cfe65"
class RefuseRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("unexpected redirect in local game")
HTTP = build_opener(ProxyHandler({}), RefuseRedirect())


def need(ok, label):
    if not ok:
        raise ValueError(label)


@contextlib.contextmanager
def host(a, db, actor, enabled=True):
    env = os.environ | {"AIWORLD_MIND":"mock", "AIWORLD_CLUB_HERO":str(actor), "AIWORLD_CLUBS":str(int(enabled))}
    p = subprocess.Popen([a.server, "--db", str(db), "--static", a.viewer, "--pack", a.pack, "--port", "0"],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        import selectors
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout, selectors.EVENT_READ)
            need(bool(sel.select(12)), "local game did not start")
            line = p.stdout.readline().strip()
        prefix = "aiworld-server: http://127.0.0.1:"
        need(line.startswith(prefix) and line.endswith("/"), "wrong local startup message")
        port = int(line[len(prefix):-1])
        need(0 < port <= 65535, "invalid local port")
        def api(path, payload=None):
            req = Request(f"http://127.0.0.1:{port}" + path,
                          data=None if payload is None else json.dumps(payload).encode(),
                          headers={"Content-Type":"application/json"})
            with HTTP.open(req, timeout=8) as response:
                need(response.status == 200, "unavailable game surface")
                return json.load(response)
        yield api
    finally:
        p.terminate()
        try: p.wait(timeout=8)
        except subprocess.TimeoutExpired:
            p.kill(); p.wait()
        p.stdout.close()


def run(a, seed):
    marks = tokens(seed)
    kinds = ("public", "link", "private", "hidden")
    stages = []
    checks = {"room_views":0, "positive_private":0, "search":0, "public_event_receipts":0}
    def move(api, op, **kw):
        menu = api("/api/clubs")
        r = api("/api/clubs", {"scope":menu["scope"], "step":menu["step"]+1, "action":{"op":op, **kw}})
        need(r.get("applied") is True, "game did not commit intended step")
    with tempfile.TemporaryDirectory(prefix="world-171-") as tmp:
        db = Path(tmp)/"synthetic.sqlite"
        subprocess.run([a.stock,"new","--db",str(db),"--seed",str(seed),"--residents","8","--pack",a.pack],
                       env=os.environ|{"AIWORLD_MIND":"mock"}, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=40, check=True)
        with host(a, db, 2, False) as api:
            need(api("/api/clubs") == {"enabled":False}, "feature-off negative control")
        with host(a, db, 2) as api:
            need(api("/api/clubs")["joined"] == [], "save not empty at start")
            move(api,"story")
        with host(a, db, 1) as api:
            for n,kind in enumerate(kinds): move(api,"discuss",room=n,text=marks[kind])

        def capture(api, label, permitted):
            # Independent expectations. Direct public/link pages are readable even without membership.
            for n,kind in enumerate(kinds):
                body = api("/api/clubs?room="+str(n))
                need(body.get("enabled") is True and "open" in body, "invalid room view")
                if kind in permitted:
                    opened = body["open"]
                    need(isinstance(opened,dict) and opened.get("room")==n
                         and any(x.get("text")==marks[kind] for x in opened.get("lines",[])),
                         f"positive room control missing: {label}/{kind}")
                    if kind in ("private","hidden"): checks["positive_private"] += 1
                else:
                    need(body["open"] is None and not detect(body,marks[kind]), f"closed room projection: {label}/{kind}")
                for other in kinds:
                    if other not in permitted:
                        need(not detect(body, marks[other]), f"forbidden word in room metadata: {label}/{other}")
                checks["room_views"] += 1
            for term, expected in (("Городская афиша",[0]),("Независимое издательство",[]),("Комната эха",[])):
                body = api("/api/clubs?"+urlencode({"q":term}))
                need(isinstance(body.get("search"),list) and [it["room"] for it in body["search"]]==expected,
                     "directory positive/negative control")
                for kind in ("private","hidden"):
                    need(not detect(body["search"], marks[kind]), "private phrase in directory")
                    if kind not in permitted:
                        need(not detect(body, marks[kind]), "private phrase outside search list")
                checks["search"] += 1
            stages.append(label)
        ordinary = {"public","link"}
        with host(a, db, 2) as api:
            need(api("/api/clubs").get("link")==1, "story recipient missing scoped link")
            capture(api,"invited",ordinary)
            for n in (2,3): move(api,"accept",room=n)
            capture(api,"joined",set(kinds))
        with host(a, db, 1) as api:
            capture(api,"owner",set(kinds))
            for n in (2,3): move(api,"revoke",room=n,to=2)
        for actor,phase in ((2,"revoked"),(3,"outsider"),(0,"observer"),(2,"reopened")):
            with host(a, db, actor) as api:
                if actor in (0,3): need(api("/api/clubs").get("link") is None, "link exposed in unrelated recipient menu")
                capture(api,phase,ordinary)
        with host(a, db, 1) as api: move(api,"invite",room=2,to=2)
        with host(a, db, 2) as api:
            active = [i for i in api("/api/clubs")["invites"] if i["room"]==2]
            need(len(active)==1, "no pre-expiry control")
            api("/api/run",{"days":1})
            menu = api("/api/clubs")
            need(menu["now"]==active[0]["until"] and not any(i["room"]==2 for i in menu["invites"]),
                 "expiry boundary not observed")
            capture(api,"expired_invitation",ordinary)
        with sqlite3.connect(db) as c:
            seqs = [r[0] for r in c.execute("select seq from events where kind='club_move' and json_extract(payload,'$.record.action.op')='discuss' order by seq")]
            need(len(seqs)==4, "wrong count of actual game discussion receipts")
        with host(a, db, 0) as api:
            for seq in seqs[2:]:
                event = api(f"/api/events?after={seq-1}&limit=1")
                need(event.get("head_seq",0)>=seq and event.get("last_seq",0)>=seq
                     and event.get("events")==[{"seq":seq,"kind":"private","subject":None,"payload":{"type":"private"}}],
                     "public event receipt is not the expected redaction")
                need(all(not detect(event, marks[k]) for k in ("private","hidden")), "public event exposed text")
                checks["public_event_receipts"] += 1
        with host(a, db, 1) as api:
            for n in (2,3): move(api,"close",room=n)
        with host(a, db, 1) as api: capture(api,"closed_owner",ordinary)
        with host(a, db, 2, False) as api:
            need(api("/api/clubs")=={"enabled":False}, "disable after history")
        with sqlite3.connect(db) as c:
            club_events = c.execute("select count(*) from events where kind='club_move'").fetchone()[0]
        need(club_events==12, "reopening/reading changed event count")
        return {"scope":"isolated #164 actual local game", "seed":seed, "stages":stages,
                "checks":checks, "club_events":club_events,"private_event_seqs":seqs[2:],
                "sqlite_bytes":db.stat().st_size, "month_accepted":False}

def digest(p):
    with open(p,"rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("stock","server","viewer","pack"): p.add_argument("--"+name,required=True)
    p.add_argument("--seeds",nargs="+",type=int,required=True); a=p.parse_args()
    need(digest(a.stock)==STOCK and digest(a.server)==SERVER, "binary pin mismatch; qualify different binaries separately")
    for s in a.seeds:
        print(json.dumps(run(a,s)|{"runtime_sha":RUNTIME,"stock_sha256":STOCK,"server_sha256":SERVER},sort_keys=True),flush=True)
