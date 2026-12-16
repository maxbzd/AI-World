"""Rebuild the temporary #84/#105 source overlay from pinned Git objects."""
import difflib
from pathlib import Path
import subprocess as sp
import sys

BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
LIB = "bf4ae7232d5b95d4fd15c5825f887fa0f31043e6"
FORMATS = "556107e7084f6d724e47879422b252af8f212c35"


def git(*args):
    return sp.check_output(["git", *args])


def source(ref, path):
    return git("show", ref + ":" + path)


def export(ref, path):
    file = Path(path)
    if file.exists():
        assert file.read_bytes() == source(ref, path), file
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(source(ref, path))
    assert git("hash-object", str(file)) == git("rev-parse", ref + ":" + path)


def mount():
    assert not sys.flags.optimize
    assert sys.argv[1:] == ["--temporary-detached-copy"]
    assert git("rev-parse", "--abbrev-ref", "HEAD").strip() == b"HEAD"
    assert not git("status", "--porcelain").strip()
    # Neither the library PR nor our branch replaces any common registration
    # with a third version. Keep all disjoint edits and both insertions.
    for path in git("diff", "--name-only", BASE, LIB, "--", "core").decode().splitlines():
        if path.startswith(("core/src/library/", "core/tests/")):
            export(LIB, path)
            continue
        old = source(BASE, path).splitlines(True)
        changes = []
        for ref in (LIB, "HEAD"):
            new = source(ref, path).splitlines(True)
            matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
            for op, start, stop, j, k in matcher.get_opcodes():
                if op != "equal":
                    changes.append((start, stop, new[j:k]))
        pos = 0
        out = []
        for start, stop, value in sorted(changes, key=lambda x: x[:2]):
            assert start >= pos, ("overlapping edits", path, pos, start)
            out.extend(old[pos:start])
            out.extend(value)
            pos = stop
        Path(path).write_bytes(b"".join(out + old[pos:]))
    export(LIB, "lab/internet-2027/105-library/helpers.rs")
    export("HEAD", "viewer/app/cinema/channel.mjs")
    for path in ["viewer/app/formats/" + x + ".js" for x in
                 ("catalog", "extensions", "feed", "operations")]:
        export(FORMATS, path)
    for name in ("harness", "catalog.test", "formats.test", "extensions.test", "wire"):
        export(FORMATS, "lab/world-v7-social/84-formats/" + name + ".mjs")
    with Path("core/tests/joint125.rs").open("xb") as f:
        f.write(source("HEAD", "lab/internet-2027/125-cinema/joint.rs"))
    print("Temporary source bindings: #84", FORMATS, "#105", LIB)


if __name__ == "__main__":
    mount()
