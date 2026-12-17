"""Additional stock-R6 path with the upstream #80 opt-in, not an OFF control."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
from run import rows, checksum, command


def inspect(folder, stock, reader, work):
    # Continue a duplicate of a real stock week, don't seed a synthetic follow.
    db = folder/'history.db'
    if db.exists():
        raise FileExistsError(db)
    shutil.copyfile(folder/'base.db',db)
    env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD")}
    subprocess.run([stock,"run","--db",db,"--days","21","--mind","mock","--parallel","0"],
                   cwd=work,env=dict(env,AIWORLD_SOCIAL="B"),capture_output=True,check=True)
    links=[]
    for seq,at,kind,subject,raw in rows(db):
        if kind != 'action_resolved':
            continue
        for a in json.loads(raw)['actions']:
            if a.get("follow_origin"):
                origin=a["follow_origin"]
                assert origin['reader']==subject
                links.append((seq,subject,origin['post'],origin['author']))
    assert links, 'No qualifying #80 decision'
    _,actor,_,_=links[0]
    before=checksum(db)
    body,cost=command(reader,db,"--owner-reader",str(actor))
    assert checksum(db)==before
    snapshot=json.loads(body)
    selected=snapshot["personal"]
    assert selected["actor"]==actor and not selected["actions"]
    expected=[(n,p,a) for n,r,p,a in links if r==actor]
    assert [(x['seq'],x['post'],x['author']) for x in selected['archive']]==expected
    (folder/"history.json").write_bytes(body)
    print(json.dumps({"seed":int(folder.name),"follow_origins":len(links),
                      "actor":actor,"verified":expected,"unchanged":True,**cost}))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Do not disable assertions")
    inspect(*(Path(x).resolve() for x in sys.argv[1:]))
