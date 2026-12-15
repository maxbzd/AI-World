"""Separate negative controls: replay published model texts, no new inference."""
import argparse
import ast
from collections import Counter
import hashlib
from pathlib import Path
from evaluate import rows
from studio import studio, replay


def previous(exe, c35, d35, c37, d37):
    def prompts(path, var, k):
        # Parse literals only. Do not import another PR or execute its Python.
        code = ast.parse(path.read_text(encoding="utf8"))
        expr, = [stmt.value for stmt in code.body if isinstance(stmt,ast.Assign)
                 and getattr(stmt.targets[0],"id","") == var]
        return [ast.literal_eval(v.elts[k]) for v in expr.elts]
    a = [prompts(c35,"CREATE",k) for k in (0,1)]
    b = prompts(c37,"dev_create",2)
    assert hashlib.sha256(d35.read_bytes()).hexdigest()=="3cbd472ecac1b2b4bee524ef4f493dea5cd41c090095d5e3926593df004611d6"
    assert hashlib.sha256(d37.read_bytes()).hexdigest()=="b550604323b9b377d56211092aae4fc014ef4c083e029683e700c8829b6c12c8"
    result = Counter()
    with studio(exe) as app:
        for r in rows(d35)+rows(d37):
            case = r["id"]
            if case.startswith("C") and case.endswith((".0",".1")) and 1<=int(case[1:3])<=10:
                label = r["model"]
                text = a[int(case[-1])][int(case[1:3])-1]
            elif case.startswith("D") and "arm" in r:
                label = "3b "+r["arm"]
                text = b[int(case[1:])-1]
            else:
                continue
            if not r.get("text"):
                result[label,"no response"] += 1
                continue
            _, code, response = replay(app,text,r["text"],r.get("finish","stop"))
            result[label,"dossier" if response.get("person") else "question" if code==200 else code] += 1
    print(result)
    return result


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Уберите ключ -O")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("files",nargs=5,type=Path,metavar="exe|cases35|answers35|cases37|control37")
    previous(*p.parse_args().files)
