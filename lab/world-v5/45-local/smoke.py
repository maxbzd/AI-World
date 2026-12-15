"""Real R6 import + close/restart in a disposable desktop home, no player saves."""
import argparse
import contextlib
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from cases import prompt
from dossier import assemble, digest, plan
from runtime import local_port
from studio import HERE, ROOT, compact, post
from transfer import import_copy, url


@contextlib.contextmanager
def desktop(exe, directory):
    port = local_port()
    settings = directory / "settings.json"
    if not settings.exists():
        settings.write_text('{"check_updates":false,"mode":"mock"}',encoding="utf8")
    env = dict(os.environ, AIWORLD_HOME=str(ROOT), AIWORLD_NO_BROWSER="1",
               HTTPS_PROXY="http://127.0.0.1:1",HTTP_PROXY="http://127.0.0.1:1",
               NO_PROXY="127.0.0.1,localhost")
    proc = subprocess.Popen([str(exe.resolve()),"--port",str(port),"--no-browser","--data",str(directory)],env=env)
    try:
        for _ in range(180):
            if proc.poll() is not None:
                raise ValueError("R6 не запустилась")
            try:
                if post(url(port),"/app/api/ping",None)["pid"] == proc.pid:
                    break
            except OSError:
                pass
            time.sleep(.1)
        else:
            raise TimeoutError("R6")
        yield port
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=20)


def verify_saved(data,p):
    assert data["age"]==p["age"] and data["name"]==p["name"]
    assert data["portrait"]==p["portrait"], "После записи изменился портрет"
    assert data["work"]["profession"]==p["profession"]
    assert data["work"]["occupation"]==p["occupation"]
    assert data["work"]["wage_uah"]==p["wage"]


def smoke(exe):
    records = [json.loads(line) for line in (HERE/"evidence/selector.jsonl").read_text().splitlines()]
    cards = [assemble(plan(prompt(x["index"])), x["picks"],45000+100*x["index"])
             for x in records if x["arm"]=="C"]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with desktop(exe,folder) as port:
            base = url(port)
            def call(path,body=None):
                return post(base,path,body)
            def worlds():
                return call("/app/api/worlds")["worlds"]
            def close():
                call("/app/api/world/close",{})
            source = call("/app/api/worlds",dict(name="Стенд",seed=45013,residents=5,
                                                  studio=True,open=False))["id"]
            def db_hash():
                db, = folder.rglob(source+"/world.db")
                with db.open("rb") as f:
                    return hashlib.file_digest(f,"sha256").hexdigest()
            old = db_hash()
            failed = import_copy(port,source,cards[0],False,lambda *_:False)
            assert failed=={"status":"cancelled"} and len(worlds())==1
            asks = iter([True,False])
            stopped = import_copy(port,source,cards[0],False,lambda *_:next(asks))
            assert stopped["status"]=="copy_only" and len(worlds())==2
            ghost = call("/app/api/studio/"+stopped["copy"]+"/prepare",{"offline":True})
            assert len(ghost["people"])==5 and all(x["name"]!=cards[0]["name"] for x in ghost["people"])
            close()
            changed = deepcopy(cards[0])
            def change_on_confirm(msg,token):
                if token!="КОПИЯ":
                    changed["age"] += 1
                return True
            try:
                import_copy(port,source,changed,False,change_on_confirm)
                raise AssertionError("Записан непроверенный профиль")
            except ValueError as error:
                assert "изменилась" in str(error),str(error)
            close()
            first = import_copy(port,source,cards[0],False,lambda *_:True)
            assert first["status"]=="saved" and first["resident"]==6
            verify_saved(call("/api/resident/6"),cards[0])
            roster = call("/api/world")["residents"]
            assert len(roster)==6 and roster[-1]["cash_uah"]==cards[0]["cash"]
            close()
            original = first["copy"]
            second = import_copy(port,original,cards[1],True,lambda *_:True)
            assert second["status"]=="saved" and second["resident"]==7
            verify_saved(call("/api/resident/7"),cards[1])
            after = call("/api/world")["residents"]
            assert len(after)==7 and after[:-1]==roster and after[-1]["cash_uah"]==cards[1]["cash"]
            close()
            assert db_hash()==old
        with desktop(exe,folder) as port:
            base = url(port)
            call("/app/api/worlds/"+original+"/open",{})
            assert call("/api/world")["residents"]==roster
            close()
            call("/app/api/worlds/"+second["copy"]+"/open",{})
            assert call("/api/world")["residents"]==after
            verify_saved(call("/api/resident/6"),cards[0])
            verify_saved(call("/api/resident/7"),cards[1])
            assert db_hash()==old
            print("OK: отказ до копии, отказ после preview, смена карточки, 5→6→7, два открытия, исходная БД неизменна.")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Нужны проверки assert; уберите ключ -O")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    smoke(p.parse_args().exe)
