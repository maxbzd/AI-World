"""End-to-end real R6 SQLite world controls and hand-off trace for #115."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import time
from urllib.error import HTTPError
from desktop import API, desktop, create, dump, probe


def denied(api, body, status):
    try:
        api(API, body)
    except HTTPError as err:
        assert err.code == status, err
    else:
        raise AssertionError("denied query succeeded")


def rss(proc):
    file = Path(f"/proc/{proc.pid}/status")
    if file.exists():
        return int(file.read_text().split("VmRSS:", 1)[1].split()[0])
    return None


def target(n, v=1):
    return dict(id=n, version=v)


def dispatch(n):
    return dict(kind="dispatch", **target(n))


def write(title, text, sources, t=None, reason="Афиша"):
    return dict(kind="write", target=t, title=title, body=text, reason=reason,
                citations=[dict(source=s, against=False) for s in sources])


class Trial:
    def __init__(self, api, world):
        self.api = api
        self.world = world
        self.log = []

    def read(self, actor=None, article=None, source=None):
        return self.api(API, dict(op="view", world_id=self.world, actor=actor,
                                  confirm_god=bool(actor), article=article, source=source))

    def envelope(self, actor, action):
        rev = self.api(API, dict(op="check", world_id=self.world))
        request = dict(world_id=self.world, actor=actor,
                       request_id=f"wiki-{rev['revision']}",
                       expected_minute=rev['now_minute'], expected_revision=rev['revision'],
                       action=action)
        return dict(op="command", world_id=self.world, actor=actor, confirm_god=True, request=request)

    def do(self, actor, action, expected="applied"):
        cmd = self.envelope(actor, action)
        rec = self.api(API, cmd)
        assert rec["reason"] == expected, (action, rec)
        assert rec["cost_minutes"] == rec["amount_minor"] == 0
        if expected != "applied":
            assert not rec["accepted"] and not rec["event_refs"]
            return
        n, = rec["event_refs"]
        assert rec["accepted"] and rec["revision"] == n == cmd["request"]["expected_revision"] + 1
        self.log.append([n, actor, action["kind"]])
        return n

    def story(self, seed, shift=0):
        choices = [p["id"] for p in self.read()["people"]]
        author, b, c, challenger, alice, bob, stranger = (choices[shift:]+choices[:shift])[:7]
        topic = f"Читальный двор №{seed}"
        initial, final = ("пятница", "суббота") if not shift else ("утро", "вечер")
        self.do(author, write(topic, "Нельзя без оснований", []), "no_source")
        root = dispatch(self.do(author, dict(kind="dispatch", text=f"Первая афиша: {initial}.")))
        self.do(b, write(topic, "Не видел", [root]), "unread")
        echoes = []
        for actor, text in ((b, "Вестник"), (c, "Колонка")):
            self.do(actor, dict(kind="inspect", source=root))
            echoes.append(dispatch(self.do(actor, dict(kind="dispatch", text=f"{text}: {initial}.", **{"from": root}))))
        for source in echoes:
            self.do(author, dict(kind="inspect", source=source))
        article = self.do(author, write(topic, f"Открытие: {initial}.", echoes))
        first = target(article)
        self.do(alice, dict(kind="read", target=first))
        assert "notebook" not in self.read(article=article)
        assert self.read(alice)["notebook"]["known"] == []
        self.do(alice, dict(kind="read", target=target(article, 2)), "stale")
        self.do(b, dict(kind="inspect", source=dispatch(article)), "no_source")
        point = self.read(article=article)["page"]["versions"][0]
        assert len(point["edition"]["citations"]) == 2 and point["roots"] == 1
        contrary = dispatch(self.do(challenger, dict(kind="dispatch", text=f"Сверил новое расписание: {final}.")))
        self.do(challenger, dict(kind="read", target=first))
        self.do(challenger, dict(kind="talk", target=first, text="Есть перенос",
                                 citation=dict(source=contrary, against=True)))
        assert not self.read(alice)["notebook"]["read"][0]["disputed"]
        self.do(alice, dict(kind="read", target=first))
        disputed = self.read(alice)["notebook"]["read"][0]
        assert disputed["disputed"]
        dossier = self.read(article=article)["page"]
        sources = {c["source"]["id"]:c["root"]["id"] for c in dossier["sources"]}
        cited = dossier["versions"][0]["edition"]["citations"]
        objections = [c["citation"] for c in dossier["comments"] if c["citation"]["against"]]
        alternatives = {
            "documents":[len(cited), len(objections)],
            "roots":[len({sources[c["source"]["id"]] for c in group}) for group in (cited, objections)]
        }
        assert alternatives == {"documents":[2,1], "roots":[1,1]}
        stale = self.envelope(bob, dict(kind="read", target=first))
        stale["request"]["request_id"] += "-late"
        self.do(challenger, write(topic, f"Открытие: {final}.", [contrary], first, "Перенос по расписанию"))
        assert self.api(API, stale)["reason"] == "stale"
        assert self.read(alice)["notebook"]["read"][0] == disputed
        corrected = target(article, 2)
        # A latest-only projection now reports v2 whereas the reader still remembers v1.
        alternatives["latest_vs_seen"]=[corrected["version"], disputed["target"]["version"]]
        self.do(bob, dict(kind="read", target=corrected))
        assert self.read(bob)["notebook"]["read"][0]["prior_version"] is None
        self.do(alice, dict(kind="read", target=corrected))
        changed = self.read(alice)["notebook"]["read"][0]
        assert changed["view_changed"] and not changed["disputed"]
        assert self.read(stranger)["notebook"] == dict(known=[], read=[])
        self.do(author, dict(kind="read", target=corrected))
        undo = dict(kind="revert", target=corrected, restore=1, reason="Испытание возврата")
        cmd = self.envelope(author, undo)
        denied(self.api, dict(cmd, confirm_god=False), 403)
        denied(self.api, dict(op="view", actor=author, world_id=self.world), 403)
        self.do(author, undo)
        repeated = self.api(API, cmd)
        assert repeated["reason"] == "replayed" and repeated["event_refs"] == [self.log[-1][0]]
        assert self.read(article=article)["page"]["versions"][-1]["edition"]["restored"] == 1
        trace = dict(seed=seed, world_id=self.world, article=article, sources=echoes,
                     alternatives=alternatives, common_root=root, opposition=contrary, before=disputed, after=changed, events=self.log)
        return article, author, alice, trace


def standard(rows):
    return [(at, kind, payload) for _, at, kind, payload in rows if kind != "wiki"]


def run(stock, binary, seed, shift):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        with desktop(stock, path, False) as (_, api, _):
            original = create(api, seed)
            old = api(f"/app/api/worlds/{original}/duplicate",{"name":"Проверочная копия"})["id"]
            api(f"/app/api/worlds/{old}/open",{})
            before = api("/api/world")
            ctrl = create(api, seed)
            api("/api/run", {"days": 7})
            reference = api("/api/world")
            reference_rows = standard(dump(path, ctrl))
        with desktop(binary, path, True) as (_, api, proc):
            api(f"/app/api/worlds/{old}/open", {})
            trial = Trial(api, old)
            assert trial.read()["pages"] == []
            assert before == api("/api/world")
            mem = rss(proc)
            start = time.monotonic()
            article, owner, reader, trace = trial.story(seed, shift)
            ms = round((time.monotonic() - start) * 1000, 2)
            wiki_rows = [r for r in dump(path, old) if r[2] == "wiki"]
            public = [r for r in api("/api/events?after=0&limit=500")["events"] if r["kind"]=="wiki"]
            assert len(wiki_rows) == len(public) == len(trial.log)
            assert all(r["subject"] is None and r["payload"] == {"type":"wiki"} for r in public)
            assert [(r[0],json.loads(r[3])["record"]["request"]["actor"]) for r in wiki_rows] == [
                (n,a) for n,a,_ in trial.log]
            snapshot = api("/api/world")
            assert before["residents"] == snapshot["residents"]
            assert before["now_minutes"] == snapshot["now_minutes"]
            assert before["digest"] != snapshot["digest"]
            revision = trial.read(reader, article)
            trace.update(timing_ms=ms, rss_kib=[mem, rss(proc)], payload_bytes=sum(len(r[3].encode()) for r in wiki_rows))
            start = time.monotonic()
            api("/api/run", {"days": 7})
            trace["step_ms"] = round((time.monotonic()-start)*1000,2)
            current = api("/api/world")
            assert current["residents"] == reference["residents"]
            assert standard(dump(path, old)) == reference_rows
            trace["ordinary_events"] = len(reference_rows)
            assert trial.read(reader,article)["page"] == revision["page"]
            final = current["digest"]
        with desktop(binary, path, False) as (_, api, _):
            api(f"/app/api/worlds/{old}/open", {})
            assert api("/api/world")["digest"] == final
            denied(api,dict(op="view",world_id=old),404)
        with desktop(binary, path, True) as (_, api, _):
            api(f"/app/api/worlds/{old}/open", {})
            trial = Trial(api, old)
            assert trial.read(reader,article)["notebook"] == revision["notebook"]
            assert trial.read(reader,article)["page"] == revision["page"]
            cross = trial.envelope(owner,dict(kind="close",target=target(article,3)))
            copied = api(f"/app/api/worlds/{old}/duplicate",{"name":"Ветка после правки"})["id"]
            api(f"/app/api/worlds/{copied}/open",{})
            denied(api,cross,409)
            fork = Trial(api,copied)
            assert fork.read(reader,article)["page"] == revision["page"]
            fork.do(owner,dict(kind="close",target=target(article,3)))
            assert fork.read()["pages"] == []
            api(f"/app/api/worlds/{original}/open",{})
            assert Trial(api,original).read()["pages"] == []
            api(f"/app/api/worlds/{ctrl}/open", {})
            denied(api,cross,409)
            assert Trial(api,ctrl).read(article=article)["page"] is None
            api(f"/app/api/worlds/{old}/open", {})
            assert trial.read(reader,article)["page"] == revision["page"]
            trial.do(owner,dict(kind="close",target=target(article,3)))
            assert trial.read(reader,article)["page"] is None and trial.read()["pages"] == []
            assert trial.read(reader)["notebook"]["read"] == []
            trace["digest"] = final
            return trace


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stock")
    parser.add_argument("binary")
    parser.add_argument("--fresh", action="store_true")
    args = parser.parse_args()
    seeds = [11071, 11072, 11073] if args.fresh else [11001, 11002, 11001]
    runs = []
    for n in seeds:
        original = probe(args.stock, n)
        off = probe(args.binary, n)
        assert all(off[k] == original[k] for k in ["seed","events","event_sha256","digest","endpoint"])
        trace = run(args.stock,args.binary,n,1+(n%6) if args.fresh else 0)
        trace.update(base=original,off=off)
        print(json.dumps(trace, ensure_ascii=False),flush=True)
        runs.append(trace)
    if not args.fresh:
        for k in ["before","after","events","digest","sources"]:
            assert runs[0][k] == runs[2][k], k
