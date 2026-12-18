"""Offline Git-SHA-to-loaded-source proof. Bundle locally; requires no Git at GPU runtime."""
import argparse
import hashlib
import subprocess
from pathlib import Path
from contract import HERE, SRC, hexstr, loadjson, need, save

PARTS=("lab","mind-gpu","lora")


def gitsha(kind, payload):
    return hashlib.sha1(kind.encode()+b" "+str(len(payload)).encode()+b"\0"+payload).hexdigest()


def entry(tree, target, kind):
    at=0;match=[]
    while at<len(tree):
        split=tree.index(b" ",at);end=tree.index(b"\0",split+1)
        name=tree[split+1:end];mode=tree[at:split];oid=tree[end+1:end+21]
        need(len(oid)==20,"truncated Git tree")
        at=end+21
        if name==target.encode():
            need(mode==kind,"wrong Git path type")
            match.append(oid.hex())
    need(len(match)==1,"missing or ambiguous Git path")
    return match[0]


def verify(proof, sha, root=HERE):
    need(hexstr(sha,40) and set(proof)=={"commit_hex","tree_hex"} and len(proof["tree_hex"])==len(PARTS)+1,"bad source proof")
    commit=bytes.fromhex(proof["commit_hex"])
    need(gitsha("commit",commit)==sha and commit.startswith(b"tree "), "wrong Git commit")
    oid=commit.splitlines()[0][5:].decode("ascii");need(hexstr(oid,40),"root tree")
    for depth,h in enumerate(proof["tree_hex"]):
        tree=bytes.fromhex(h)
        need(gitsha("tree",tree)==oid,"unlinked Git tree")
        if depth<len(PARTS): oid=entry(tree,PARTS[depth],b"40000")
    for name in SRC:
        path=root/name
        need(not path.is_symlink() and gitsha("blob",path.read_bytes())==entry(tree,name,b"100644"),"working source differs: "+name)


def build(repo, sha):
    need(hexstr(sha,40),"exact SHA required")
    def obj(kind, oid):
        return subprocess.run(["git","-C",str(repo),"-c","protocol.allow=never","cat-file",kind,oid],
                              check=True,capture_output=True,timeout=20).stdout
    commit=obj("commit",sha)
    oid=commit.splitlines()[0][5:].decode("ascii"); trees=[]
    for n in (*PARTS,None):
        tree=obj("tree",oid);trees.append(tree.hex())
        if n is not None:oid=entry(tree,n,b"40000")
    proof={"commit_hex":commit.hex(),"tree_hex":trees}
    verify(proof,sha)
    return proof

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",type=Path,required=True);p.add_argument("--sha",required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();need(not a.out.exists(),"new private proof path required");save(a.out,build(a.repo,a.sha))
