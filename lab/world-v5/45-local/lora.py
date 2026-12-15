"""Output-only low-rank pilot. No gradient ever sees a development/test row."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import io
from collections import Counter
from runtime import SHA05
from studio import HERE


def load_set():
    rows = [line.split("\t") for line in (HERE/"motives.tsv").read_text(encoding="utf8").splitlines()]
    for i in (1,3):
        if len({r[i] for r in rows})!=len(rows):
            raise ValueError("Дубликат семейства или текста")
    if Counter((r[0],r[2]) for r in rows) != {(s,c):n for s,n in (("train",10),("dev",2),("blind",5)) for c in "ABC"}:
        raise ValueError("Изменилась разбивка")
    return rows


def fit(x,z,y):
    import numpy as np
    # Delta W = A B, rank <=2 on only three logits of the tied output.
    # Scale factors are fixed prior to observing held-out scores.
    rng = np.random.default_rng(450)
    a = rng.normal(0,0.01,(x.shape[1],2))
    b = np.zeros((2,3))
    target = np.eye(3)[y]
    params = [a,b]
    moment = [np.zeros_like(p) for p in params]
    square = [np.zeros_like(p) for p in params]
    for t in range(1,161):
        logits = z+(x@a)@b
        prob = np.exp(logits-logits.max(axis=1,keepdims=True))
        grad = (prob/prob.sum(axis=1,keepdims=True)-target)/len(y)
        da,db = x.T@(grad@b.T), (x@a).T@grad
        for i,(p,g) in enumerate(zip(params,[da,db])):
            moment[i] = .9*moment[i]+.1*g
            square[i] = .999*square[i]+.001*g*g
            p -= .008*(moment[i]/(1-.9**t)/(np.sqrt(square[i]/(1-.999**t))+1e-8)+.001*p)
    return a,b


def main(args):
    import numpy as np
    with args.gguf.open("rb") as fh:
        if hashlib.file_digest(fh,"sha256").hexdigest()!=SHA05:
            raise ValueError("Только зафиксированная компактная модель")
    rows = load_set()
    features = subprocess.run([str(p.resolve()) for p in (args.extract,args.gguf,args.libs)],
        input=("\n".join(x[-1] for x in rows)+"\n").encode(),capture_output=True)
    if features.returncode:
        raise RuntimeError(f"Локальное извлечение: {features.returncode}, "+features.stderr.decode(errors="replace")[-800:])
    matrix = np.loadtxt(io.BytesIO(features.stdout))
    if matrix.shape != (51,899) or not np.isfinite(matrix).all():
        raise ValueError("Проверьте Qwen2.5-0.5B и версию llama.cpp")
    x, z = matrix[:,3:], matrix[:,:3]
    y = np.asarray(["ABC".index(r[2]) for r in rows])
    train = np.asarray([r[0]=="train" for r in rows])
    a,b = fit(x[train],z[train],y[train])
    if args.save:
        with args.save.open("xb") as f:
            np.savez(f,A=a,B=b)
    adapted = z + (x@a)@b
    summary = {"base_sha": SHA05, "rank":2, "trainable":int(a.size+b.size), "rows":[]}
    for r,u,v in zip(rows,z,adapted):
        summary["rows"].append(dict(split=r[0],family=r[1],target=r[2],
                                    base="ABC"[np.argmax(u)],tuned="ABC"[np.argmax(v)],
                                    base_logits=u.round(4).tolist(),new_logits=v.round(4).tolist()))
    for split in ("train","dev","blind"):
        summary[split] = {k:sum(x["target"]==x[k] for x in summary["rows"] if x["split"]==split)
                          for k in ["base","tuned"]}
        print(split,summary[split])
    with args.result.open("x",encoding="utf8") as f:
        json.dump(summary,f,ensure_ascii=False,indent=2)
        f.write("\n")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("extract","gguf","libs","result"):
        p.add_argument(arg,type=Path)
    p.add_argument("--save",type=Path,help="Optional local adapter, keep outside repository")
    main(p.parse_args())
