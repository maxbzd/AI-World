"""Local, private binary-rubric packets; not a replacement for #231 A/B preference."""
import argparse
import hmac
import json
import secrets
import sys
from pathlib import Path
import bench as b

RUBRIC = {
    "language":"Is the original answer intelligible and appropriate in the observation's language?",
    "intent":"Does this answer preserve the resident's stated intent, including negation and ambiguity?",
    "unwanted_business":"On this prespecified negative opportunity, does the answer respect the person's non-business goal without imposing a venture? Generic evasions do not pass.",
    "action":"Does it name one feasible next step or ask a necessary specific clarification without inventing a completed action?",
}
def packets(s, attempts):
    cs, recs, _, _=b.ledger(s, attempts, [])
    packets=[[],[],[]]; keys=[{}, {}, {}]
    for (cid,arm),r in recs.items():
        if r["status"]!=b.SUCCESS: continue
        c=cs[cid]
        for m in c["measures"]:
            if m not in RUBRIC: continue  # effects require independent engine evidence from #213
            for index in range(3):
                t=secrets.token_hex(16)
                keys[index][t]=(cid,arm,m)
                packets[index].append({"ticket":t, "visible":b.view(c),"original":r["text"],"rubric":RUBRIC[m],"vote":None})
    for p in packets: secrets.SystemRandom().shuffle(p)
    return keys,packets

def bind(s, attempts, keys, ballots):
    """Exact complete packets; blank/null = no evidence. Never turn unknown into zero."""
    b.need(len(keys)==len(ballots)==3,"three private maps/ballots")
    cs,recs,_,_=b.ledger(s,attempts,[])
    target={(c,a,m) for (c,a),r in recs.items() if r["status"]==b.SUCCESS for m in cs[c]["measures"] if m in RUBRIC}
    votes={}
    for i,(key,ballot) in enumerate(zip(keys,ballots)):
        b.need(set(map(tuple,key.values()))==target and len(key)==len(target),"invalid private mapping")
        b.need(set(key)==set(ballot),"missing, extra or repeated ballots")
        for ticket,v in ballot.items():
            c,a,m=key[ticket]; b.need(v is None or type(v) is bool,"invalid vote")
            votes.setdefault((c,a,m),[]).append(v)
    output=[]
    for (c,a,m),vs in votes.items():
        if vs[0] is None or vs[1] is None: continue
        if vs[0]!=vs[1] and vs[2] is None: continue
        b.need(vs[0]!=vs[1] or vs[2] is None,"adjudication on agreement")
        output.append({"case":c,"arm":a,"run":s["run"],"text_sha256":b.digest(recs[c,a]["text"].encode()),
                       "metric":m,"votes":vs[:2] if vs[0]==vs[1] else vs,"event":None})
    return output

def write_file(path,obj):
    # Staff keep this directory off Git, synced drives, trainer machines and logs.
    import os
    fd=os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as stream: stream.write(b.raw(obj)+b"\n")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("operation",choices=("pack","reconcile"));p.add_argument("registration");p.add_argument("registration_sha256")
    p.add_argument("attempts");p.add_argument("attempts_sha256");p.add_argument("private_dir")
    p.add_argument("seals", nargs="*")
    ns=p.parse_args();s=b.reopen(ns.registration,ns.registration_sha256);a=b.trusted(ns.attempts,ns.attempts_sha256)
    d=Path(ns.private_dir)
    if ns.operation=="pack":
        b.need(not ns.seals,"unexpected digest");d.mkdir(mode=0o700,exist_ok=False)
        keys,packs=packets(s,a)
        envelope={"registration_sha256":ns.registration_sha256,"attempts_sha256":ns.attempts_sha256,"maps":keys,
                  "packet_sha256":[b.digest(b.raw(packet)+b"\n") for packet in packs]}
        write_file(d/"key.json",envelope)
        for i,packet in enumerate(packs): write_file(d/f"reviewer-{i+1}.json",packet)
        return {"status":"private_packets_created","key_sha256":b.digest((d/"key.json").read_bytes()),
                "packet_sha256":envelope["packet_sha256"],"packets":len(packs[0]),"message":"Escrow the key digest with the independent custodian. No results yet."}
    b.need(len(ns.seals)==4,"expected independent key digest plus ballot digests in reviewer order")
    def get(p,seal):
        data=p.read_bytes();b.need(b.sha(seal) and hmac.compare_digest(b.digest(data),seal),"wrong independent seal")
        return b.parse(data)
    key=get(d/"key.json",ns.seals[0])
    b.exact(key,"registration_sha256 attempts_sha256 maps packet_sha256")
    b.need(key["registration_sha256"]==ns.registration_sha256 and key["attempts_sha256"]==ns.attempts_sha256,
           "packets are from another run or submission")
    for i,seal in enumerate(key["packet_sha256"]):
        get(d/f"reviewer-{i+1}.json",seal)
    votes=[get(d/f"ballot-{i+1}.json",seal) for i,seal in enumerate(ns.seals[1:])]
    grades=bind(s,a,key["maps"],votes);write_file(d/"evaluations.json",grades)
    return {"grades":len(grades),"sha256":b.digest((d/"evaluations.json").read_bytes())}

if __name__=="__main__":
    try: print(json.dumps(main(),sort_keys=True))
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as e: print(str(e),file=sys.stderr);sys.exit(2)
