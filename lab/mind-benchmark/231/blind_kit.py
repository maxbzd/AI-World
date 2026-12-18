"""Offline paired blind ballot kit. No network, model, or external evaluator."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import unicodedata

CHOICES = ("left", "right", "tie", "both_bad", "decline")
CATS = ("a", "b", "tie", "both_bad", "decline")
ROLES = ("one", "two", "three")
ATLAS = {"06", "19", "25", "27"}
KIND = "blind231/v1"


def ok(test, why):
    if not test:
        raise ValueError(why)


def canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf8")


def digest(x):
    return hashlib.sha256(canon(x)).hexdigest()


def pairs(items):
    d = {}
    for k, v in items:
        ok(k not in d, "duplicate JSON field")
        d[k] = v
    return d


def read(p):
    def bad(_):
        raise ValueError("nonfinite JSON")
    return json.loads(Path(p).read_text(encoding="utf8"), object_pairs_hook=pairs, parse_constant=bad)


def write(p, x):
    """Never overwrite even a finalized ballot or interrupted run."""
    with open(p, "x", encoding="utf8") as g:
        g.write(canon(x).decode() + "\n")


def fields(obj, keys):
    ok(isinstance(obj, dict) and set(obj) == set(keys.split()), "unexpected or missing fields")


def tag():
    return secrets.token_hex(16)


def visible(text, needles):
    ok(type(text) is str and 0 < len(text) <= 12000 and text.strip(), "invalid plain text")
    ok(all(c == "\n" or unicodedata.category(c)[0] != "C" for c in text), "control character")
    folded = unicodedata.normalize("NFKC", text).casefold()
    ok(not any(unicodedata.normalize("NFKC", q).casefold() in folded for q in needles), "source cue")
    # Reject obvious markup/paths and metadata rather than rewriting story content.
    ok(not re.search(r"[<>]|!\[|\]\(|\*\*|__|\x60|https?://|(?:^|\n)\s*(?:[#>*]|[-+]\s)|(?:^|\n)\s*(?:model|модель|ціна|цена|cost|filename|revision)\s*[:=]", text, re.I), "non-neutral format")
    return text


def source(x):
    fields(x, "methods cases")
    ms, cases = x["methods"], x["cases"]
    fields(ms, "a b")
    ok(all(type(s) is str and len(s.strip()) >= 3 for s in ms.values()) and
       ms["a"].casefold() != ms["b"].casefold(), "two distinct method labels required")
    ok(type(cases) is list and 1 <= len(cases) <= 5000, "case count")
    ids = set()
    for c in cases:
        fields(c, "case_id section observation answers")
        cid = c["case_id"]
        ok(isinstance(cid,str) and 3 <= len(cid) <= 100 and cid not in ids, "case ID")
        ids.add(cid)
        ok(c["section"] in ATLAS, "section")
        fields(c["answers"], "a b")
        for arm in ("a","b"):
            v = c["answers"][arm]
            fields(v, "text filename price")
            ok(type(v["filename"]) is str and len(v["filename"].strip()) >= 3 and
               type(v["price"]) is int and v["price"] >= 0, "metadata")
    needles = set(ms.values()) | ids | {v["filename"] for c in cases for v in c["answers"].values()}
    for c in cases:
        for t in (c["observation"], *(v["text"] for v in c["answers"].values())):
            visible(t, needles)
    return cases


def new_key(src, rng=None, token=tag):
    """Production CLI always uses OS randomness after sources are frozen."""
    cases = source(src)
    rng = rng or secrets.SystemRandom()
    table = {}
    for role in ROLES:
        tickets = []
        for i in range(len(cases)):
            bit = rng.randrange(2)
            for mirror in ([0,1] if role != "three" else [0]):
                tickets.append(dict(case=i, left="ab"[bit ^ mirror], mirror=mirror, ticket=token()))
        rng.shuffle(tickets)
        table[role] = tickets
    return dict(version=KIND, salt=token()+token(), source=src, schedule=table)


def check_key(k, anchor):
    ok(digest(k) == anchor and k["version"] == KIND, "keeper commitment")
    cases = source(k["source"])
    seen = set()
    for role in ROLES:
        ts = k["schedule"][role]
        counts = Counter()
        sides = {}
        for t in ts:
            i,m,side,ticket=t["case"],t["mirror"],t["left"],t["ticket"]
            ok(type(i) is int and 0 <= i < len(cases) and type(m) is int and m in (0,1)
               and side in ("a","b") and re.fullmatch(r"[0-9a-f]{32}",ticket)
               and ticket not in seen, "schedule")
            seen.add(ticket)
            counts[(i,m)] += 1
            sides[(i,m)] = side
        expected={(i,m):1 for i in range(len(cases)) for m in ([0] if role=="three" else [0,1])}
        ok(dict(counts)==expected,"incomplete schedule")
        if role!="three":
            ok(all(sides[i,0] != sides[i,1] for i in range(len(cases))),"bad mirror")


def deck(k, role, indices=None):
    cards=[]
    for t in k["schedule"][role]:
        i, side = t["case"], t["left"]
        if indices is not None and i not in indices:
            continue
        c=k["source"]["cases"][i]
        cards.append(dict(ticket=t["ticket"], observation=c["observation"],
                          left=c["answers"][side]["text"], right=c["answers"]["b" if side=="a" else "a"]["text"]))
    return {"version":KIND,"cards":cards}


def freeze(deck_, answers):
    fields(answers, "deck votes")
    ok(answers["deck"] == digest(deck_), "foreign deck")
    ok(isinstance(answers["votes"],list),"vote format")
    expect={c["ticket"] for c in deck_["cards"]}
    found={}
    for v in answers["votes"]:
        fields(v, "ticket choice")
        t=v["ticket"]
        ok(t in expect and t not in found and v["choice"] in CHOICES, "unknown/duplicate/bad vote")
        found[t]=v["choice"]
    ok(set(found)==expect,"missing votes: use decline, never silently omit")
    return {"deck":answers["deck"],"votes":[{"ticket":t,"choice":found[t]} for t in sorted(found)]}


def decoded(k,role,locked):
    lookup={t["ticket"]:t for t in k["schedule"][role]}
    result={}
    for row in locked["votes"]:
        t=lookup[row["ticket"]]
        c=row["choice"]
        val=t["left"] if c=="left" else ("b" if t["left"]=="a" else "a") if c=="right" else c
        result[t["case"],t["mirror"]]=val
    return result


def checked(k,role,record,anchor,indices=None):
    frozen=freeze(deck(k,role,indices),record)
    ok(digest(frozen)==anchor,"vote commitment mismatch")
    return frozen


def panel(k, key_hash, p1, h1, p2, h2):
    check_key(k,key_hash)
    one=decoded(k,"one",checked(k,"one",p1,h1))
    two=decoded(k,"two",checked(k,"two",p2,h2))
    # Mirrors diagnose order; they are not new people or extra votes.
    disputed={i for i in range(len(k["source"]["cases"])) if one[i,0]!=two[i,0]}
    return disputed,one,two


def report(k,key_hash,p1,h1,p2,h2,third,h3):
    dispute,v1,v2=panel(k,key_hash,p1,h1,p2,h2)
    v3=decoded(k,"three",checked(k,"three",third,h3,dispute))
    rows=[]
    matrix={i:{j:0 for j in CATS} for i in CATS}
    mirrors={r:0 for r in ("one","two")}
    position={c:0 for c in CHOICES}
    length={s:0 for s in ("longer","shorter","equal","non_directional")}
    for role,v,locked in [("one",v1,p1),("two",v2,p2)]:
        byticket={row["ticket"]:row["choice"] for row in locked["votes"]}
        for t in k["schedule"][role]:
            if t["mirror"]:
                continue
            i=t["case"]
            mirrors[role]+=int(v[i,0]==v[i,1])
            choice=byticket[t["ticket"]]; position[choice]+=1
            if v[i,0] not in ("a","b"):
                length["non_directional"]+=1
            else:
                texts=k["source"]["cases"][i]["answers"]
                l=len(texts[v[i,0]]["text"]); other=len(texts["b" if v[i,0]=="a" else "a"]["text"])
                length["equal" if l==other else "longer" if l>other else "shorter"]+=1
    for i,c in enumerate(k["source"]["cases"]):
        a,b=v1[i,0],v2[i,0]
        matrix[a][b]+=1
        tie_break=v3.get((i,0))
        verdict=a if a==b else tie_break if tie_break!="decline" and tie_break in (a,b) else "unresolved"
        rows.append(dict(case_id=c["case_id"],section=c["section"],one=a,two=b,
                         three=tie_break,verdict=verdict))
    n=len(rows)
    answered=sum(matrix[c][d] for c in CATS[:-1] for d in CATS[:-1])
    obs=sum(matrix[c][c] for c in CATS)/n
    exp=sum(sum(matrix[c].values())*sum(matrix[r][c] for r in CATS) for c in CATS)/(n*n)
    return dict(stage="open_ballot_method",evidence="fixture_or_unverified_operator_supplied",
                human_rating_verified=False,launch_authorization=False,method_labels=k["source"]["methods"],
                cases=n,primary_agreements=n-len(dispute),disputes=len(dispute),
                paired_non_declines=answered, agreement_excluding_declines=None if not answered else sum(matrix[c][c] for c in CATS[:-1])/answered,
                agreement_including_decline=obs,cohen_kappa_including_decline=None if exp==1 else (obs-exp)/(1-exp),
                mirror_consistent=mirrors,mirror_denominator_per_judge=n,
                primary_position_choices=position,primary_length_choices_codepoints=length,
                matrix=matrix,rows=rows)


def render(deck_):
    """Plain text only. Same literal labels on both sides; no metadata or padding."""
    return ("Выберите предпочтительный ответ по наблюдению, а не по длине. / "
            "Оцініть відповідь за спостереженням, не за довжиною. "
            "left | right | tie (одинаково приемлемы) | both_bad (оба неприемлемы) | decline (не оцениваю).\n\n")+ "\n\n".join("["+c["ticket"]+"]\n"+json.dumps(c["observation"],ensure_ascii=False)+"\n\nL:\n"+json.dumps(c["left"],ensure_ascii=False)+"\n\nR:\n"+json.dumps(c["right"],ensure_ascii=False) for c in deck_["cards"])


def cli(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="cmd",required=True)
    for command,names in [("prepare","input keeper review1 review2"),("render","deck deck_hash"),
                           ("blank","deck deck_hash out"),("lock","deck deck_hash filled sealed"),
                           ("panel","keeper key_hash record1 hash1 record2 hash2 review3"),
                           ("reveal","keeper key_hash record1 hash1 record2 hash2 record3 hash3 out")]:
        sub=subs.add_parser(command)
        for name in names.split():
            sub.add_argument(name)
    args=vars(parser.parse_args(argv)); cmd=args["cmd"]
    if cmd=="prepare":
        src=read(args["input"]); k=new_key(src); h=digest(k); check_key(k,h)
        paths=[Path(args[s]).resolve() for s in ("keeper","review1","review2")]
        ok(len(set(paths))==3 and not any(x.exists() for x in paths),"fresh output paths required")
        # Key never accompanies a review file; operator must distribute decks separately.
        write(paths[0],k); write(paths[1],deck(k,"one")); write(paths[2],deck(k,"two"))
        print(json.dumps({"key":h,"one":digest(deck(k,"one")),"two":digest(deck(k,"two"))},sort_keys=True))
    elif cmd in ("render","blank","lock"):
        d=read(args["deck"])
        ok(digest(d)==args["deck_hash"],"review deck commitment")
        if cmd=="render":
            print(render(d))
        elif cmd=="blank":
            write(args["out"],dict(deck=digest(d),votes=[dict(ticket=c["ticket"],choice=None) for c in d["cards"]]))
        else:
            v=freeze(d,read(args["filled"]));write(args["sealed"],v);print(digest(v))
    else:
        k=read(args["keeper"])
        vals=(k,args["key_hash"],read(args["record1"]),args["hash1"],read(args["record2"]),args["hash2"])
        if cmd=="panel":
            disputed,_,_=panel(*vals);third=deck(k,"three",disputed);write(args["review3"],third);print(digest(third))
        else:
            score=report(*vals,read(args["record3"]),args["hash3"]);write(args["out"],score)
    return 0


if __name__=="__main__":
    os.umask(0o077)
    try:
        sys.exit(cli())
    except (ValueError,KeyError,TypeError,OSError,IndexError) as e:
        print("Rejected:",str(e),file=sys.stderr);sys.exit(2)
