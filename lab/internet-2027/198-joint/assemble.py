"""Assemble #92 + #93 without touching the caller's index or working tree."""
import argparse, hashlib, json, re, subprocess, tempfile
from pathlib import Path

BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
REG = "ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e"
HIST = "bbd2eb8b5303f1bf03f07ca97df45d8e76129bd0"
HERE = Path(__file__).resolve().parent
CONFLICTS = {"core/src/store.rs": 2, "core/src/studio.rs": 1, "core/src/world.rs": 2, "server/src/events_db.rs": 1}

def git(repo, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check)

def resolve(repo):
    conflicts = git(repo,"diff","--name-only","--diff-filter=U").stdout.splitlines()
    if set(conflicts) != CONFLICTS.keys():
        raise ValueError(f"Unexpected conflict list: {conflicts}")
    for p, count in CONFLICTS.items():
        f = repo / p
        index = 0
        def resolve_one(match):
            nonlocal index
            a,b = match.groups()
            index += 1
            if p.endswith("store.rs"):
                return a + "\n" + b if index == 1 else a
            if p.endswith("studio.rs"):
                return a  # identical seq, alternate local variable name
            if p.endswith("world.rs"):
                return (a + b.split("pub journal_revision: i64,\n")[1]) if index == 1 else (a + "        };\n" + b)
            return b.split("        public_effects(&mut payload);")[0] + a
        out = re.sub(r"^<<<<<<< [^\n]+\n(.*?)^=======\n(.*?)^>>>>>>> [^\n]+\n", resolve_one, f.read_text(), flags=re.M | re.S)
        if index != count: raise ValueError(f"Unexpected conflict count: {p}: {index}")
        f.write_text(out)
        git(repo,"add","--",p)

def assemble(source, dest):
    dest.mkdir(parents=False, exist_ok=False)
    for sha in [BASE, REG, HIST]:
        if git(source,"cat-file","-e",sha+"^{commit}",check=False).returncode:
            raise ValueError(f"Missing pinned commit: {sha}. Fetch the pinned PR heads first.")
    if git(source,"merge-base",REG,HIST).stdout.strip() != BASE: raise ValueError("Wrong merge base")
    git(dest,"clone","--shared","--no-checkout",str(source),".")
    git(dest,"sparse-checkout","set","core","server","app","lab","data/world/kyiv-2019","data/world/cities","data/taxonomy","data/initiative-needs","data/initiative-needs-atlas",".cargo","viewer/app")
    git(dest,"checkout","--detach",REG)
    r=git(dest,"-c","user.name=joint-lab","-c","user.email=lab@example.invalid","-c","merge.conflictstyle=merge","merge","--no-commit","--no-ff",HIST,check=False)
    if r.returncode != 1: raise ValueError(f"Expected merge conflicts: {r.stdout} {r.stderr}")
    resolve(dest)
    tree=git(dest,"write-tree").stdout.strip()
    expected=json.loads((HERE/"manifest.json").read_text())["joint_tree"]
    if tree != expected: raise ValueError(f"Unexpected assembled tree {tree}, expected {expected}")
    for name in ["joint198.rs", "off198.rs"]:
        (dest/"core/examples"/name).write_bytes((HERE/name).read_bytes())
    print(f"Verified joint tree {tree}; working copy {dest}")

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    assemble(args.repo.resolve(), args.out.resolve())
