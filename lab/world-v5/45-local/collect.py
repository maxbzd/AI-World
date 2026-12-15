"""Collect 4 paired R6 controls + 20 block runs. Store all attempts, including failures."""
import argparse
import json
from pathlib import Path
from time import monotonic

from cases import prompt
from facts import parse,outline
from runtime import Local, SHA3, SHA05
from studio import studio,replay,compact
from scenes import generate


def main(a):
    with studio(a.exe) as app:
        batch = [replay(app,prompt(i))[0] for i in range(4)]
        if replay(app,prompt(0),'{"reply":"Вот","person":{"name":"Нина Тихова","age":41}}')[1]!=422:
            raise RuntimeError("Не сработал отрицательный контроль")
    out = a.destination
    previous = []
    if a.resume and out.is_file():
        previous = [json.loads(line) for line in out.read_text(encoding="utf8").splitlines()]
    done = {(r["index"],r["arm"]) for r in previous}
    with Local(a.server,a.weights,SHA05 if a.compact else SHA3,a.tmpfs,threads=a.threads) as model, out.open("a" if a.resume else "x",encoding="utf8") as f:
        for i in range(20):
            seq = ("BA" if i%2==0 else "AB") if i<4 else "B"
            for arm in seq:
                if (i,arm) in done or (a.blocks and arm == "A") or not a.begin <= i < a.end:
                    continue
                start = monotonic()
                seed = 45000+100*i
                if arm=="A":
                    result = [model.ask(dict(batch[i],seed=seed,max_tokens=1800))]
                else:
                    _, result = generate(model.ask,outline(parse(prompt(i))),seed)
                record = dict(index=i,arm=arm,calls=result,ms=round((monotonic()-start)*1000))
                print(compact(record),file=f,flush=True)
                print(i,arm,record["ms"],[(x.get("tokens"),x.get("problem"),x.get("error")) for x in result],flush=True)
                if model.proc.poll() is not None:
                    raise RuntimeError("Модель остановилась, сохранены выполненные попытки")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("server","weights","exe","destination"):
        p.add_argument(arg,type=Path)
    p.add_argument("--tmpfs",action="store_true",help="Research host only: weights already resident in RAM")
    p.add_argument("--compact",action="store_true",help="Qwen 0.5B instead of 3B")
    p.add_argument("--resume",action="store_true")
    p.add_argument("--threads",type=int,default=3)
    p.add_argument("--blocks",action="store_true",help="Only B on a secondary candidate")
    p.add_argument("--begin",type=int,default=0)
    p.add_argument("--end",type=int,default=20)
    args = p.parse_args()
    if args.resume:
        # Multiple batches may be queued on the same host. Re-read under an
        # exclusive file lock; never run an already recorded batch again.
        import os
        if os.name != "posix":
            p.error("--resume is for Linux collection; choose a fresh output")
        import fcntl
        with args.destination.open("a+",encoding="utf8") as target:
            fcntl.flock(target,fcntl.LOCK_EX)
            target.seek(0)
            done = {(r["index"],r["arm"]) for r in map(json.loads,target)}
            needed = {(i,arm) for i in range(args.begin,args.end)
                      for arm in ("AB" if i<4 and not args.blocks else "B")}
            if needed-done:
                main(args)
    else:
        main(args)
