"""Old stock world -> natural song -> explicit local player commands.

SQLite is inspected only for choosing a synthetic protagonist and independently
checking the effect. Every mutation goes through the installed aiworld CLI.
"""
import json
import os
import resource
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter
from baseline import cli


def facts(path):
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro",uri=True) as c:
        return list(c.execute("SELECT seq,t,kind,payload FROM events ORDER BY seq"))


def owners(rows):
    ready, songs = [], set()
    for _, _, kind, raw in rows:
        if kind == "action_resolved":
            for a in json.loads(raw)["actions"]:
                for actor, e in a["effects"]:
                    if a["ok"] and e["type"] == "start_work" and e["work"]["kind"] == "song":
                        songs.add((actor,e["work"]["id"]))
        elif kind == "work_monthly":
            e = json.loads(raw)
            ref = e["id"],e["work"]
            if ref in songs and e.get("finished_quality") is not None:
                ready.append(ref)
    return ready


def trial(stock, game, folder, seed):
    src = folder / "old.db"
    db = folder / "candidate.db"
    fork = folder / "fork.db"
    cli(stock, src, "new", "--seed", seed, "--residents", 36)
    cli(stock, src, "run", "--months", 5, "--parallel", 0)
    shutil.copyfile(src,db)
    old = facts(src)
    assert old == facts(db) and all(kind != "music" for _,_,kind,_ in old)
    assert cli(stock,src,"report","--sample",0) == cli(game,db,"report","--sample",0)
    cli(game,db,"run","--minutes",420,"--parallel",0)
    initial = facts(db)
    natural = owners(initial)
    assert natural, "No natural song: this path is not exercised."
    clock = []

    def ask(actor=None, body=None, *, file=db, enabled=True, deny=False, extra=()):
        cmd=[game,"music","--db",file,*extra]
        if actor is not None:
            cmd += ["--player",str(actor)]
        if body is not None:
            cmd += ["--apply",json.dumps(body)]
        begin = perf_counter()
        p=subprocess.run(cmd,env={**os.environ,"AIWORLD_MUSIC":"1" if enabled else "0"},
                         capture_output=True,text=True)
        clock.append((perf_counter()-begin)*1000)
        if deny:
            assert p.returncode != 0, p.stdout
            return json.loads(p.stdout) if p.stdout.strip() else None
        if p.returncode != 0 and "music unavailable" in p.stderr:
            return None
        assert p.returncode==0,p.stderr
        return json.loads(p.stdout)

    assert ask(enabled=False,deny=True) is None
    state=ask()
    assert state["releases"]==[] and "player" not in state
    assert state["name"]=="Spotify" and state["price_minor"]==5 and state["minutes"]==3
    for actor,work in natural:
        data=ask(actor)
        if data and any(w["kind"]=="song" and w["id"]==work for w in data["player"]["works"]):
            break
    else:
        raise AssertionError("No eligible artist")
    assert facts(db)==initial

    def req(view,who,key,kind,**args):
        return dict(world_id=view["world_id"],actor=who,request_id=key,
                    expected_revision=view["revision"],expected_minute=view["now_minute"],
                    action=dict(kind=kind,**args))

    issue=req(state,actor,"publish","release",service="spotify",song=work)
    published=ask(actor,issue)
    release=published["event_refs"][0]
    assert ask(actor,issue)["reason"]=="replayed"
    assert ask(actor,issue,enabled=False,deny=True) is None
    shelf=ask(extra=("--artist",str(actor)))
    card,=shelf["releases"]
    assert card["artist"]==actor and card["song"]==work and card["media"]=="description_only"
    assert card["service_listeners"]==0
    assert "author_minor" not in card
    cli(game,db,"fork","--out",fork)
    assert ask(file=fork)["world_id"]!=state["world_id"]
    for listener in range(1,37):
        if listener==actor or ask(listener) is None:
            continue
        start=req(shelf,listener,f"session-{listener}","start",release=release,limit_minutes=3)
        assert ask(listener,start,file=fork,deny=True)["reason"]=="unavailable"
        p=subprocess.run([game,"music","--db",db,"--player",str(listener),"--apply",json.dumps(start)],
                         env={**os.environ,"AIWORLD_MUSIC":"1"},capture_output=True,text=True)
        out=json.loads(p.stdout)
        if out["accepted"]:
            assert p.returncode==0
            break
        assert p.returncode!=0 and out["reason"] in ["busy","insufficient_funds"]
    else:
        raise AssertionError("No eligible listener")
    first=out["event_refs"][0]
    waiting=ask(listener)
    assert waiting["player"]["pending"]["start"]==first
    assert ask(listener,req(waiting,listener,"premature","close",start=first,cancel=False),deny=True)["reason"]=="too_early"
    cli(game,db,"run","--minutes",3,"--parallel",0)
    now=ask(listener)
    close=req(now,listener,"settle","close",start=first,cancel=False)
    receipt=ask(listener,close)
    assert receipt["result"]["result"]["end"]=="complete" and receipt["amount_minor"]==5
    assert ask(listener,close)["reason"]=="replayed"
    assert ask(actor)["releases"][0]["author_minor"]==5
    end=ask()
    assert end["releases"][0]["visible_releases"]["unique"]==1
    assert ask(actor,req(end,actor,"withdraw","remove",target=release))["accepted"]
    assert ask()["releases"]==[]
    assert ask(file=fork)["releases"][0]["service_listeners"]==0
    final=facts(db)
    music=[(seq,t,json.loads(payload)["record"]) for seq,t,k,payload in final if k=="music"]
    assert len(music)==4 and music[2][1]-music[1][1]==3
    assert [m[2]["request"]["actor"] for m in music]==[actor,listener,listener,actor]
    assert facts(src)==old
    assert ask(enabled=False,deny=True) is None
    cli(game,db,"report","--sample",0)
    assert facts(db)==final
    return dict(seed=seed,natural_songs=len(natural),assigned=True,artist=actor,work=work,
                listener=listener,sources=[seq for seq,_,_ in music], paid_minor=5,
                minutes=3,old_events=len(old),base_unchanged=True,fork_unchanged=True,
                full_processes_measured=len(clock),median_open_ms=round(sorted(clock)[len(clock)//2],1),
                child_hwm_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


if __name__=="__main__":
    assert __debug__ and len(sys.argv)>=4
    for seed in map(int,sys.argv[3:]):
        with tempfile.TemporaryDirectory() as name:
            print(json.dumps(trial(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),Path(name),seed)),flush=True)
