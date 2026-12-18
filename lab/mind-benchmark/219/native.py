"""Run pinned *separate* native components with synthetic stores; no clones, providers or uploads."""
import argparse, hashlib, io, json, os, re, subprocess, tarfile
from pathlib import Path
from world import need, dump
BASE="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
PINS={"81":"34e80b0d2b83758c0cc26cd01c91ae3189a4a01c","89":"a2cc4943e7a79b3207d872422760e954a6301959","104":"301e55c94ed8b87bad9bcc0131b243a8e9abe7d8","112":"0a1951e91063fcd0a099b30a9560766257c3b351","211":"213b0c311d43d9e4e118c4194d90b493cf4de68e"}
def stage(repo,root,k):
    sha=PINS[k]; out=root/k; out.mkdir(); env=dict(os.environ,GIT_NO_LAZY_FETCH="1",GIT_TERMINAL_PROMPT="0")
    ls=subprocess.check_output(["git","-C",repo,"ls-tree","-rz","--name-only",sha],env=env).decode().strip("\0").split("\0")
    extras={"lab/idea_diversity/refinements.txt","lab/idea_diversity/methods.txt","lab/idea_diversity/local.txt","lab/initiatives/weights.json","lab/study-v1.json","data/initiative-needs/needs.jsonl","data/initiative-needs-atlas/needs.jsonl"}
    def choose(p):
        if k=="89":return p.startswith(("lab/world-v7-social/89-boundaries/","core/src/social/boundaries/"))
        if k=="211":return p.startswith("lab/mind-benchmark/211/")
        return (p in extras or p in {"Cargo.toml","Cargo.lock","server/Cargo.toml","app/Cargo.toml"}
              or p.startswith(("core/","server/src/","app/src/","data/world/kyiv-2019/"))
              or (p.startswith("lab/") and p.endswith((".rs","Cargo.toml","Cargo.lock"))))
    paths=[p for p in ls if choose(p)]
    for i in range(0,len(paths),200):
        b=subprocess.check_output(["git","-C",repo,"archive",sha,"--",*paths[i:i+200]],env=env)
        with tarfile.open(fileobj=io.BytesIO(b)) as t: t.extractall(out,filter="data")
    return out
def adapt(source):
    for a,b in [("for actor in 2..=11 {","for actor in 2..=4 {"),("ensure!(trace.len() == 11);","ensure!(trace.len() == 4);")]:
        need(source.count(a)==1,"changed upstream example; refuse to patch")
        source=source.replace(a,b)
    return source
def test_names(log):
    names=re.findall(r"^test (\S+) \.\.\. ok$",log,re.M)
    counts=re.findall(r"^test result: ok\. (\d+) passed; (\d+) failed;",log,re.M)
    need(names and counts and sum(int(n) for n,_ in counts)==len(names) and all(int(f)==0 for _,f in counts) and not re.search(r"\bFAILED\b",log) and len(names)==len(set(names)),"incomplete native tests")
    return sorted(names)
def project_account(a):
    return {k:a[k] for k in ("world_id","seed","audience","chain","reopened_revision","after_revocation","approved","public","locked","confirmed_actions")}
def run(repo,root,only=False):
    root.mkdir(); raw=root/"inputs"; raw.mkdir()
    binenv=dict(os.environ,CARGO_NET_OFFLINE="true",CARGO_INCREMENTAL="0",CARGO_BUILD_JOBS="1",CARGO_PROFILE_DEV_DEBUG="0",CARGO_PROFILE_TEST_DEBUG="0",FORMS_SEED="219001")
    binenv.setdefault("CARGO_TARGET_DIR",str(root/"cargo"))
    def cargo(n,*args):
        return subprocess.check_output(["cargo",*args],cwd=raw/n,env=binenv,text=True)
    if only:
        stage(repo,raw,"89")
        output=cargo("89","test","--offline","--locked","--manifest-path","lab/world-v7-social/89-boundaries/Cargo.toml","--","--test-threads=1")
        test_names(output)
        (root/"boundaries.txt").write_text(output)
        return
    for k in PINS:stage(repo,raw,k)
    account=project_account(json.loads(cargo("81","run","-q","--offline","--locked","-p","aiworld-core","--example","social81","--","control","219001")))
    forms=test_names(cargo("104","test","--offline","--locked","-p","aiworld-core","--test","forms104","--","--test-threads=1"))
    boundaries=test_names(cargo("89","test","--offline","--locked","--manifest-path","lab/world-v7-social/89-boundaries/Cargo.toml","--","--test-threads=1"))
    f=raw/"112"/"lab/internet-2027/112-sources/run.rs"
    f.write_text(adapt(f.read_text()))
    dest=root/"three"
    news=json.loads(cargo("112","run","-q","--offline","--locked","-p","aiworld-core","--example","sources112","--",str(dest),"219001"))["result"]
    a=(dest/"219001-a/trace.json").read_bytes()
    need(a==(dest/"219001-aa/trace.json").read_bytes(),"real repeated trace mismatch")
    result={"account":account,"forms":forms,"boundaries":boundaries,"news":news,"trace":json.loads(a)}
    (root/"native.json").write_text(dump(result)+"\n")
    return result
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("repo",type=Path);ap.add_argument("fresh_dir",type=Path);ap.add_argument("--boundaries-only",action="store_true");a=ap.parse_args()
    run(a.repo.resolve(),a.fresh_dir.resolve(),a.boundaries_only)
