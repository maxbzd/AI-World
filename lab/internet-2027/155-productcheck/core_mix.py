"""Build a private CORE-only overlay on the reproducible #154 joint recipe. No merge or UI/server claim."""
import argparse,difflib,hashlib,json,shutil,subprocess
from pathlib import Path
from stage import version, git

def weave(a,current,incoming):
    a=a.splitlines(True); edits=[]
    for src in [current,incoming]:
        b=src.splitlines(True)
        for tag,l,r,x,y in difflib.SequenceMatcher(a=a,b=b,autojunk=False).get_opcodes():
            e=(l,r,b[x:y])
            if tag!="equal" and e not in edits:edits.append(e)
    out=[];end=0
    for l,r,lines in sorted(edits,key=lambda e:(e[0],e[1])):
        if l<end:raise ValueError(f"unresolved overlap at original line {l+1}")
        out.extend(a[end:l]);out.extend(lines);end=r
    return b"".join(out+a[end:])

def replace(old,pattern,repl):
    if old.count(pattern)!=1:raise ValueError("unrecognised pinned integration anchor: "+repr(pattern))
    return old.replace(pattern,repl)

def mix(staged,dst):
    if dst.exists():raise FileExistsError(dst)
    manifest=json.loads(Path(__file__).with_name("manifest.json").read_text())
    # The input is an already privately staged, *unmodified* final #154 recipe, not an arbitrary workspace.
    # Only copy the pinned, expected private recipe. Do not quietly include local builds,
    # journal files, symlinks or unrelated modifications from a user-supplied workspace.
    staged=staged.resolve(strict=True)
    files=[]
    for path in staged.rglob("*"):
        rel=path.relative_to(staged)
        if "__pycache__" in rel.parts:continue
        if path.is_symlink():raise ValueError("symlink in staged input")
        if path.is_file():files.append((rel.as_posix(),path))
    seal=hashlib.sha256()
    for name,p in sorted(files):
        seal.update(name.encode()+b"\0"+hashlib.sha256(p.read_bytes()).digest())
    if seal.hexdigest()!="dddc0535eda1cb4462f52cdf40d651018f6c91eb6f1a59e5042b7524a6cd9353":
        raise ValueError("selected tree differs from pinned #154 recipe; use a fresh, unbuilt stage")
    dst.mkdir()
    for name,p in files:
        out=dst/name;out.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,out)
    base=manifest["base"]
    for n,sha in [("148",manifest["cohort"]["148"]["sha"]),("152",manifest["cohort"]["152"]["sha"]),
                  ("153",manifest["cohort"]["153"]["sha"]),("97",manifest["catalog97"]["sha"])]:
        files=git("diff","--name-only",base,sha,"--","core/src").decode().splitlines()
        for f in files:
            p=dst/f; old=version(base,f); inc=version(sha,f)
            try:
                if old is None:
                    if p.exists():raise ValueError("path already exists")
                    p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(inc);continue
                cur=p.read_bytes()
                if f=="core/src/store.rs" and n=="153":
                    # The query on the previous pin already fetches kind and subject at offsets 3,4.
                    if b'SELECT t, payload, seq, kind, subject FROM events' not in cur:raise ValueError("unknown query")
                    extra=inc.split(b"            let service_header=",1)[1].split(b"            visit(row.get(2)?, t, ev)?;",1)[0]
                    anchor=b"            visit(row.get(2)?, t, ev)?;"
                    out=replace(cur,anchor,b"            let service_header="+extra+anchor)
                elif f=="core/src/events.rs" and n=="153":
                    added=b"Event::ServiceTransferV1 { .. } | "
                    rest=replace(inc,added,b"")
                    out=weave(old,cur,rest)
                    anchor=b"Event::WorldCreated { .. } | Event::Reseeded { .. }"
                    out=replace(out,anchor,added+anchor)
                else:out=weave(old,cur,inc)
                p.write_bytes(out)
            except Exception as e:raise RuntimeError(f"{n} {f}: {e}") from e
    print("core overlay staged; catalogue is diagnostic; advertising checkout has NO live wallet adapter; server not composed")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("upstream_stage",type=Path);p.add_argument("new_tree",type=Path)
    a=p.parse_args();mix(a.upstream_stage,a.new_tree)
