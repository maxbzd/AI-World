"""Verify checksums; optional separate pinned-source files staged under repo paths."""
import hashlib,json,sys
from pathlib import Path

def require(b,why):
    if not b:raise ValueError(why)

def verify(root,proj=None):
    m=json.loads((root/"manifest.json").read_text())
    for name,info in m["files"].items():
        data=(root/name).read_bytes()
        require(len(data)==info["bytes"] and hashlib.sha256(data).hexdigest()==info["sha256"],name)
    if proj is not None:
        selected={}
        for name,row in m["inputs"].items():
            data=(proj/row["path"]).read_bytes()
            require(hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()==row["git_blob"],name)
            selected[name]=data
        plan=[json.loads(x) for x in selected["211-plan.jsonl"].splitlines()]
        attempts=[json.loads(x) for x in selected["211-attempts.jsonl"].splitlines()]
        require(len(plan)==2 and len(attempts)==1 and len({x["method_id"] for x in plan})==1,
                "upstream incomplete single method fixture is not rateable")
        audit=json.loads(selected["229-audit-plan.json"])
        require(all(k in audit["negative"] for k in ["model_name_in_menu","dropped_failure","empty_success"]),"audit contract")
        stats=json.loads(selected["230-protocol.json"])
        require(stats["refs"]["contract"]==m["inputs"]["211-plan.jsonl"]["sha"] and
                stats["protocol"]=="aiworld-230/open-screen/1","statistics revision")
    return True

if __name__=="__main__":
    try:
        verify(Path(__file__).resolve().parent,Path(sys.argv[1]) if len(sys.argv)>1 else None)
        print("package OK; " + ("pinned sources verified" if len(sys.argv)>1 else "optional source bytes not requested"))
    except (ValueError,KeyError,OSError) as exc:
        print("verification failed:",exc,file=sys.stderr);sys.exit(2)
