"""Name the disposable runtime precisely without pushing it, touching an index or creating a branch.
Replaces the declared core files and two pinned example/test includes. All remaining paths stay stock.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from halfyear import require

def stamp(repo,joint,manifest):
    base=manifest["base"]; inputs=dict(manifest["files"])
    adapter="core/examples/creative139.rs"
    inputs[adapter]=hashlib.sha256(Path(__file__).with_name("creative139.rs").read_bytes()).hexdigest()
    objects=Path(subprocess.check_output(["git","-C",str(repo),"rev-parse","--path-format=absolute","--git-path","objects"],text=True).strip())
    date=subprocess.check_output(["git","-C",str(repo),"show","-s","--format=%cI",base],text=True).strip()
    with tempfile.TemporaryDirectory(prefix="h139-core-identity-") as tmp:
        bare=Path(tmp)/"named.git"
        subprocess.run(["git","init","-q","--bare","--object-format=sha1",str(bare)],check=True)
        env={**os.environ,"GIT_DIR":str(bare),"GIT_ALTERNATE_OBJECT_DIRECTORIES":str(objects),
            "GIT_AUTHOR_NAME":"AI World acceptance lab","GIT_COMMITTER_NAME":"AI World acceptance lab",
            "GIT_AUTHOR_EMAIL":"lab@example.invalid","GIT_COMMITTER_EMAIL":"lab@example.invalid",
            "GIT_AUTHOR_DATE":date,"GIT_COMMITTER_DATE":date,"GIT_INDEX_FILE":str(Path(tmp)/"index")}
        def git(*args,buf=None):return subprocess.check_output(["git",*args],env=env,input=buf).decode().strip()
        git("read-tree",base)
        for path,expected in sorted(inputs.items()):
            p=Path(path);require(not p.is_absolute() and p.parts[0]=="core" and ".." not in p.parts,"not a core input")
            raw=(joint/p).read_bytes();require(hashlib.sha256(raw).hexdigest()==expected,"source mismatch: "+path)
            oid=git("hash-object","-w","--stdin",buf=raw)
            git("update-index","--add","--cacheinfo","100644,"+oid+","+path)
        # These are includes for upstream tests/examples, not gameplay changes. The
        # original pilot compiled only bins; the clean export exercised these too.
        for n,path in [(134,"lab/internet-2027/134-learn/run.rs"),(136,"lab/internet-2027/136-creative/common.rs")]:
            oid=git("rev-parse",manifest["pins"][str(n)]+":"+path)
            if (joint/path).is_file():
                require(git("hash-object","--stdin",buf=(joint/path).read_bytes())==oid,"wrong test include")
            git("update-index","--add","--cacheinfo","100644,"+oid+","+path)
        tree=git("write-tree"); commit=git("-c","commit.gpgSign=false","commit-tree",tree,"-p",base,"-m","AI World #139: reproducible four-module CLI test tree (not published)")
        return {"scope":"temporary Git identity, NOT a remote commit or an accepted desktop build",
                "base":base,"runtime_tree":tree,"runtime_commit":commit,"core_tree":git("rev-parse",tree+":core"),
                "adapter_sha256":inputs[adapter],"pins":manifest["pins"]}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("repo","joint","composition"):p.add_argument(key,type=Path)
    a=p.parse_args();print(json.dumps(stamp(a.repo.resolve(),a.joint.resolve(),json.loads(a.composition.read_text())),indent=2))
