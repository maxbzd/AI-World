"""Small, deterministic inspection sheets. No scorer-model and no external API."""
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
import re
from cases import corpus
from guided import case as guided_case
from replay import DATA,lines

def flatten(v):
    if isinstance(v,list):
        for x in v:
            yield from flatten(x)
    elif isinstance(v,dict):
        for x in v.values():
            yield from flatten(x)
    elif isinstance(v,str):
        yield v

def field(text):
    return re.sub(r"[^а-яёa-z0-9]+"," ",text.casefold()).strip()

def cards(data):
    for filename in ("control-map","prototype-map","test-map","guided"):
        for r in lines(data/(filename+".jsonl")):
            if r["id"][0] not in "DCQ":
                continue
            source = guided_case(int(r["id"][1:])-1) if r["id"][0]=="Q" else corpus()[r["id"]]
            try:
                obj = json.loads(r.get("text",""))
                if not isinstance(obj,dict):obj={}
            except ValueError:
                obj={}
            person=obj.get("person") or {}
            portrait=person.get("portrait") if isinstance(person,dict) else {}
            brief=source["message"]
            def hide(s):
                full_name=source["expected"]["name"]
                for part in (full_name,*full_name.split()):
                    s=s.replace(part,"‹имя›")
                return s
            excerpt=[]
            if isinstance(portrait,dict) and portrait:
                for k in ("biography","essence","daily_life","goals"):
                    excerpt.extend(flatten(portrait.get(k)))
            label=sha256((r["id"]+":"+r["arm"]+":R6").encode()).hexdigest()[:8]
            selected=hide(" / ".join(excerpt)) if excerpt else hide(str(obj.get("reply") or r.get("error") or "—"))
            yield {"id":r["id"],"key":label,"arm":r["arm"],"prompt":hide(brief),
                   "excerpt":selected,"phrases":[field(hide(x)) for x in flatten(portrait)],
                   "reply":field(hide(str(obj.get("reply",""))))}

def repeated(group):
    phrases=Counter()
    replies=Counter()
    for row in group:
        phrases.update(set(s for s in row["phrases"] if len(s.split())>=4))
        if row["reply"]:
            replies.update([row["reply"]])
    return dict(rows=len(group),with_portrait=sum(bool(r["phrases"]) for r in group),
                repeated_phrases={k:v for k,v in sorted(phrases.items()) if v>1},
                repeated_replies={k:v for k,v in sorted(replies.items()) if v>1})

def review(data,show=False,reveal=False):
    ordered=defaultdict(list)
    for row in cards(data):
        ordered[row["id"]].append(row)
    if show:
        for key in sorted(ordered):
            if key.startswith("C"):continue
            print(key,ordered[key][0]["prompt"])
            for row in sorted(ordered[key],key=lambda x:x["key"]):
                print(row["key"],row["arm"] if reveal else "",row["excerpt"])
    # In each block we compare different characters, never repeats of a prompt.
    groups=defaultdict(list)
    for key,rows in ordered.items():
        for row in rows:
            groups[key[0]+"."+row["arm"]].append(row)
    return {k:repeated(v) for k,v in sorted(groups.items())}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--reveal",action="store_true")
    p.add_argument("--summary",action="store_true")
    args=p.parse_args()
    info=review(DATA,not args.summary,args.reveal)
    if args.summary:
        print(json.dumps(info,ensure_ascii=False,indent=2))
