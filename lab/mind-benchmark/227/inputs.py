"""Pin read surfaces before Python import; independent commit-based offline staging."""
import hashlib, json, sys, subprocess
from pathlib import Path
from functools import lru_cache
FILES={}
def group(n,rev,path,items):
    for name,src,sha in items: FILES[name]=(n,rev,path+src,sha)
group(203,"522d9169de703aadf66ebd86b2e2e42409e6036b","lab/mind-free/203/data/",[
("train203.jsonl","train.jsonl","75651370f2a28c902a1083cae6ac463e521e8b4fbe58516f4a91a113f0aa24e8"),
("targets203.jsonl","train_targets.jsonl","a98903674ac00b8ddd65dabaf9cb1efc10a6762b0f4287e3d50cc3df0de532be")])
group(204,"30d1d95ea8cacd3e07ecbe86d30795d5837b4e5f","lab/mind-free/204/",[("train204.py","train204.py","7ce01e6e5f7e94bb861305ebc524aca94f55a1c04f02c645a0bd26f6aa652a60")])
group(208,"0d68d876ae702ad0e0276fa5a38aca76d3457fb1","lab/mind-benchmark/208/",[
("registry.json","registry.json","9b111803ca9e0df1af35b6ddacf62daa5f343f68ebb6cbb093dacadcc8ec75ae"),("eligibility.json","eligibility.json","fcc3679c25d0eeab7f859f43152f549ad79f21efab0f5e157c9a52a40b384037")])
group(209,"90e62743041c8d3593af5984a1c852957359f6ee","lab/mind-benchmark/209/",[
("profiles.py","profiles.py","398f6ba9177904fb293577641b8adb94e806980ec64fec02337133be0d11b497"),("engine.py","engine.py","177fb5620cfb87eb5b59663ec8658bbb6e563b37bdd84ef1c73a56943b2321a0"),("handoff.json","handoff.json","ecf32a0a4244fa24162806865ee61f2b97755df0bdea9801cbbd0394fb23a90f")])
group(226,"9d59662d68e4cc377d0df9992c330931567fdbb7","lab/mind-benchmark/226/",[
("data-manifest.json","data-manifest.json","44f6512fa3303bd30ecba7f2aebf0be89a3fa7eaf15c91fbdc0033099b9ac042"),("train.jsonl","train.jsonl","956ad7930e8df6dd3a8def624b548417ae070234787abea2ccd4df6fd59c0d5b"),("validation.jsonl","validation.jsonl","1e2aad3fd83668466b8cb76aa4fd37a6b30047ab3f273dedbb8d0aa64105cc84")])
def sha(b):return hashlib.sha256(b).hexdigest()
def need(v,why):
    if not v:raise ValueError(why)
def verify(d):
    for name,(_,_,_,h) in FILES.items():
        f=d/name
        need(f.is_file() and not f.is_symlink() and sha(f.read_bytes())==h,"input pin: "+name)
    need(set(f.name for f in d.iterdir())==set(FILES),"extraneous staged files")
def stage(repo,d):
    d.mkdir(exist_ok=False)
    for name,(_,rev,path,h) in FILES.items():
        b=subprocess.check_output(["git","-C",str(repo),"show",rev+":"+path]);need(sha(b)==h,name)
        (d/name).write_bytes(b)
    verify(d)
def rows(d,name):return [json.loads(s) for s in (d/name).read_text().splitlines()]
def data(d):
    verify(d)
    # Only pinned modules are importable from this directory. No datasets/remote code.
    sys.path.insert(0,str(d.resolve()))
    import train204 as old
    import profiles
    profiles_ = profiles.profiles(d)
    targets={r["case_id"]:old.entry(r["output"]) for r in rows(d,"targets203.jsonl")}
    pool=[]
    for i in rows(d,"train203.jsonl"):
        need(i["split"]=="train","foreign split")
        pool.append(("203",i["language"],"203:"+i["case_id"],i["input"],targets.pop(i["case_id"])))
    need(not targets and len(pool)==960,"203 count")
    train,val=rows(d,"train.jsonl"),rows(d,"validation.jsonl")
    need(not ({r["family_id"] for r in train}&{r["family_id"] for r in val}),"family overlap")
    for name,source in [("train",train),("validation",val)]:
        need(all(r["split"]==name for r in source),"bad split")
    def rec(i):return ("226",i["language"],"226:"+i["case_id"],i["observation"],old.entry(i["target"]))
    pool.extend(map(rec,train))
    return profiles_, pool,list(map(rec,val))
if __name__=="__main__":stage(Path(sys.argv[1]),Path(sys.argv[2]))
