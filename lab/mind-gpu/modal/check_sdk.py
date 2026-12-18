"""Optional offline check of official wheel SHA and SDK call signatures; never imports the SDK."""
import argparse
import ast
import hashlib
from pathlib import Path
import zipfile

WHEEL_SHA256 = "12e5827e87753722bae8bd8aa21f07ca1e39cadc07e06c37cf18baadf8ee2fc6"
# Keys: member name, class, method. Validate the positional/keyword API actually used by the wire.
EXPECTED = [
    ("modal/_functions.py", "_Function", "spawn", ["self"], [], "args", "kwargs"),
    ("modal/_functions.py", "_Function", "from_name", ["cls","app_name","name"], ["version","environment_name","client"], None,None),
    ("modal/_functions.py", "_FunctionCall", "from_id", ["cls","function_call_id","client"], [], None,None),
    ("modal/_functions.py", "_FunctionCall", "cancel", ["self","terminate_containers"], [], None,None),
    ("modal/volume.py", "_Volume", "from_id", ["volume_id","client"], [], None,None),
    ("modal/volume.py", "_Volume", "read_file", ["self","path"], [], None,None),
]


def verify(wheel):
    with Path(wheel).open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest() != WHEEL_SHA256:
            raise ValueError("wheel digest mismatch; no imports or execution")
    with zipfile.ZipFile(wheel) as z:
        for path,cls,name,pos,kw,vararg,varkw in EXPECTED:
            tree=ast.parse(z.read(path))
            owner=next(c for c in tree.body if isinstance(c,ast.ClassDef) and c.name==cls)
            method=next(m for m in owner.body if isinstance(m,(ast.FunctionDef,ast.AsyncFunctionDef)) and m.name==name)
            a=method.args
            signature=([p.arg for p in a.posonlyargs+a.args], [p.arg for p in a.kwonlyargs],
                       a.vararg and a.vararg.arg, a.kwarg and a.kwarg.arg)
            if signature != (pos,kw,vararg,varkw):
                raise ValueError(f"signature mismatch: {cls}.{name}")
    print("6 signatures matched pinned wheel; static check only, 0 RPCs")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("wheel")
    verify(p.parse_args().wheel)
