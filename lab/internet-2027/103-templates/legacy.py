"""Create a profile on unmodified R6; only open copies in subsequent builds."""
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import shutil
import sys

from compare import records
from desktop import host, call, sync_playwright


def check(client, root, older, current, joint):
    old_home, old_binary = older
    with chdir(old_home), host(old_binary,root/"original",False,False) as base:
        created=call(client,base,"/app/api/worlds",dict(name="Старый мир",seed=103591,residents=40))
        assert created["opened"]
        world=created["id"]
        state=call(client,base,"/api/world")
        assert not state.get("templates") and not state.get("builder")
        actor=next(r["id"] for r in state["residents"] if r["age"]>=18)
    db=Path("worlds")/world/"world.db"
    initial=records(root/"original"/db)
    assert initial
    copies={}
    for name, (path, binary) in (("standalone",current),("joint",joint)):
        folder=root/name
        shutil.copytree(root/"original",folder)
        with chdir(path), host(binary,folder,True,name=="joint") as base:
            assert call(client,base,f"/app/api/worlds/{world}/open",{})["ok"]
            snapshot=call(client,base,"/api/world")
            assert snapshot.get("templates") and snapshot["residents"]==state["residents"]
            r=client.request.post(base+"/api/templates",data={"world_id":world,"goals":[]},
                        headers={"X-AIWorld":"1","X-Builder-Actor":str(actor)})
            assert r.ok and r.json()["actor"]==actor
            copies[name]=r.json()["proposal"]
        assert initial==records(folder/db)
    assert copies["standalone"]==copies["joint"] and initial==records(root/"original"/db)
    digest=hashlib.sha256(json.dumps(copies["standalone"],sort_keys=True).encode()).hexdigest()
    print(json.dumps(dict(seed=103591,actor=actor,copies=len(copies),
                          unchanged_events=len(initial),proposal_sha256=digest)))


if __name__=="__main__":
    if not __debug__ or len(sys.argv)!=7:
        raise SystemExit("give three pairs of absolute checkout and binary paths: base, solo, joint")
    args=[Path(arg).resolve(strict=True) for arg in sys.argv[1:]]
    with TemporaryDirectory() as root, sync_playwright() as pw:
        class Api:
            request=pw.request.new_context()
        check(Api,Path(root),args[0:2],args[2:4],args[4:6])
