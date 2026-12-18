"""Networkless planner, envelope parity and paired-evidence handoff. Python 3.10+."""
import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from types import MappingProxyType

PBYTES = Path(__file__).with_name("protocol.json").read_bytes()
def digest(data): return hashlib.sha256(data).hexdigest()
def need(ok, msg):
    if not ok: raise ValueError(msg)
def pairs(items):
    d = dict(items)
    need(len(d) == len(items), "duplicate JSON key")
    return d
def reject(x): raise ValueError("invalid JSON constant")
def parse(b): return json.loads(b, object_pairs_hook=pairs, parse_constant=reject)
def raw(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
def h(obj): return digest(raw(obj))
def exact(obj, names):
    need(isinstance(obj, dict) and set(obj) == set(names.split()), "unexpected or missing fields: " + names)
def token(s):
    return isinstance(s, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9:./_-]{0,149}", s)
def sha(s): return isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s)
def string(s): return isinstance(s, str) and 0 < len(s.strip()) <= 8192
need(digest(PBYTES) == "028c352f4babe2ba57d217da9be00aefce16ff35d1d5dd364ab51831b687bea0", "protocol drift")
P = parse(PBYTES)
MODES = {"rules", "local", "openai.responses", "anthropic.messages", "google.generateContent", "other.offline"}
SUCCESS = "primary_text"
FAIL = {"timeout", "error", "invalid", "blocked", "not_sent"}
REGISTRATION_SCHEMA_SHA256 = "7fe5adece46e8d40dc5f03c82f4482d1e6f76420ba74d229400f50efd6926882"

def registration_schema():
    schema_bytes = Path(__file__).with_name("registration-v2.json").read_bytes()
    need(digest(schema_bytes) == REGISTRATION_SCHEMA_SHA256, "registration schema or rubric drift")
    schema = parse(schema_bytes)
    need(schema["protocol_sha256"] == digest(PBYTES), "schema points to another experiment")
    need(set(schema["rubric"]) == set(P["metrics"]), "rubric or metric schema drift")
    return schema

def rubrics():
    return MappingProxyType(registration_schema()["rubric"])

def view(c):
    return {"observation": c["observation"], "allowed_tools": c["allowed_tools"]}

def validate(s):
    exact(s, "run stage source_commitment engine_sha data_owner train_owner judges arms cases")
    need(token(s["run"]) and s["stage"] in {"fixture", "open", "custodied"}, "run/stage")
    need(sha(s["source_commitment"]), "dataset commitment")
    need(s["engine_sha"] is None or isinstance(s["engine_sha"],str) and re.fullmatch(r"[0-9a-f]{40}",s["engine_sha"]),"frozen game SHA or null")
    people = [s["data_owner"], s["train_owner"]]
    need(type(s["judges"]) is list and len(s["judges"]) == 3, "two reviewers + one independent adjudicator")
    people += s["judges"]
    need(all(token(x) for x in people) and len(set(people)) == 5, "separate custody, trainer, judges")
    arms = s["arms"]
    need(isinstance(arms, dict) and 2 <= len(arms) <= P["max_pairs"]+1, "method count")
    need(sum(a.get("mode") == "rules" for a in arms.values()) == 1, "one common-input rules control")
    for key, a in arms.items():
        exact(a, "mode model revision template_sha256 decoder")
        need(token(key) and a["mode"] in MODES and token(a["model"]) and sha(a["template_sha256"]), "arm manifest")
        need(sha(a["revision"]) and token(a["decoder"]), "freeze artifact or model card digest and decoder")
        need(s["stage"]=="fixture" or not a["model"].startswith("fixture-"),"fixture arm is not a real method")
        if a["mode"] == "rules":
            need(a == rules_spec(), "rules implementation pin mismatch")
    need(isinstance(s["cases"], list) and s["cases"], "empty cases")
    seen = set()
    for c in s["cases"]:
        exact(c, "id root language observation allowed_tools measures")
        need(token(c["id"]) and c["id"] not in seen and token(c["root"]), "case/root identity")
        seen.add(c["id"])
        need(c["language"] in P["languages"] and string(c["observation"]), "case language/observation")
        t = c["allowed_tools"]
        need(isinstance(t,list) and len(t) <= 64 and all(token(i) for i in t) and len(set(t)) == len(t), "allowed_tools")
        need(len(raw(view(c)))<=32768,"common visible input exceeds byte budget")
        m = c["measures"]
        need(type(m) is list and m and all(i in P["metrics"] for i in m) and len(set(m)) == len(m), "eligible endpoints")
    return s

def rules_spec():
    return {"mode":"rules", "model":"visible-rules-v1", "revision":digest(Path(__file__).read_bytes()),
            "template_sha256":h("canonical-view-only"), "decoder":"deterministic"}
def freeze(s):
    schema = registration_schema()
    return {"schema":schema["version"], "schema_sha256":REGISTRATION_SCHEMA_SHA256,
            "protocol_sha256":digest(PBYTES), "rubric_sha256":h(schema["rubric"]), "plan":validate(s)}

def registration_bytes(s):
    return raw(freeze(s)) + b"\n"

def registration_sha256(s):
    return digest(registration_bytes(s))

def reopen(file, expected):
    b = Path(file).read_bytes()
    need(digest(b) == expected, "independent registration digest mismatch")
    f = parse(b)
    exact(f, "schema schema_sha256 protocol_sha256 rubric_sha256 plan")
    need(b == registration_bytes(f["plan"]), "registration differs from canonical v2 plan or frozen rubric")
    return f["plan"]

def controls(payload):
    """No case/language labels, grade or private evaluator key. Not the legacy №203 control."""
    v = parse(payload)
    exact(v, "allowed_tools observation")
    obs = v["observation"].lower()
    uk = bool(re.search("[іїєґ]", obs))
    if v["allowed_tools"]:
        return ("Перевірю можливість дії: " if uk else "Проверю возможность действия: ") + v["allowed_tools"][0]
    if any(x in obs for x in ("самот", "без глядач", "без зрител", "без публики")):
        return "Запланую репетицію без глядачів." if uk else "Запланирую репетицию без зрителей."
    if any(x in obs for x in ("маршрут", "розклад", "расписан")):
        return "Уточню розклад перед поїздкою." if uk else "Уточню расписание перед поездкой."
    return "Уточню, який наступний крок вам підходить." if uk else "Уточню, какой следующий шаг вам подходит."

def make_wire(arm,c):
    visible = raw(view(c)).decode()
    m = arm["mode"]; sysmsg=P["instruction"]; n=P["max_output_tokens"]
    if m == "openai.responses":
        body = {"model":arm["model"],"instructions":sysmsg,"input":visible,"max_output_tokens":n,"store":False}
    elif m == "anthropic.messages":
        body = {"model":arm["model"],"system":sysmsg,"messages":[{"role":"user","content":visible}],"max_tokens":n}
    elif m == "google.generateContent":
        body = {"systemInstruction":{"parts":[{"text":sysmsg}]},"contents":[{"role":"user","parts":[{"text":visible}]}],
                "generationConfig":{"maxOutputTokens":n}}
    else:
        body = {"instruction":sysmsg,"visible_json":visible,"token_limit":n}
    return {"mode":m,"model":arm["model"],"revision":arm["revision"],"template_sha256":arm["template_sha256"],
            "decoder":arm["decoder"],"timeout_seconds":60,"attempt_limit":1,"max_visible_bytes":32768,"body":body,"visible_sha256":digest(visible.encode()),"transport":"disabled"}

def ledger(s, attempts, evaluations):
    """Read two independently sealed aggregates. Never interpret candidate text as evidence."""
    registered = registration_sha256(s)
    cs = {c["id"]:c for c in s["cases"]}; arms=s["arms"]
    records={}; tails=Counter()
    for r in attempts:
        exact(r, "registration_sha256 case arm run arm_sha256 visible_sha256 kind status text")
        need(r["registration_sha256"] == registered, "attempt from another registration")
        c,a=r["case"],r["arm"]
        need(c in cs and a in arms and r["run"]==s["run"], "off-plan")
        need(r["arm_sha256"]==h(arms[a]) and r["visible_sha256"]==h(view(cs[c])), "changed method/input")
        need(r["kind"] in {"primary","fallback","retry"} and r["status"] in FAIL|{SUCCESS}, "attempt status/kind")
        need((string(r["text"]) if r["status"]==SUCCESS else r["text"] is None), "status/text disagreement")
        if r["kind"]!="primary":
            tails[(a,r["kind"])]+=1
            continue
        need((c,a) not in records,"duplicate primary")
        if arms[a]["mode"] == "rules" and r["status"] == SUCCESS:
            need(r["text"] == controls(raw(view(cs[c]))), "primary rules text differs from exact replay")
        records[c,a]=r
    grades={}
    for g in evaluations:
        exact(g, "registration_sha256 case arm run text_sha256 metric votes event")
        need(g["registration_sha256"] == registered, "grade from another registration")
        c,a,m=g["case"],g["arm"],g["metric"]
        r=records.get((c,a))
        need(r and r["status"]==SUCCESS and g["run"]==s["run"] and m in cs[c]["measures"],"no eligible original")
        need(g["text_sha256"]==digest(r["text"].encode()) and (c,a,m) not in grades, "wrong output or duplicate grade")
        v=g["votes"]; need(isinstance(v,list) and len(v) in (2,3) and all(type(x) is bool for x in v),"masked independent votes")
        need((len(v)==3)==(v[0]!=v[1]),"adjudication only for disagreement")
        event=g["event"]
        if m=="effect":
            exact(event,"engine_sha replay_sha256 source")
            need(s["engine_sha"] is not None and event["engine_sha"]==s["engine_sha"] and sha(event["replay_sha256"]) and event["source"]=="independently_verified_replay","only engine evidence")
        else:
            need(event is None,"unexpected event")
        grades[c,a,m]=v[-1]
    return cs,records,grades,tails

def report(s, attempts, evaluations):
    cs,recs,grades,tails=ledger(s,attempts,evaluations)
    arm0=next(k for k,a in s["arms"].items() if a["mode"]=="rules")
    out={"registration_sha256":registration_sha256(s),"stage":s["stage"],"launch_authorized":False,
         "ranking":None,"flow":{},"comparisons":{}}
    for a in s["arms"]:
        num=Counter(recs[c,a]["status"] if (c,a) in recs else "no_record" for c in cs)
        out["flow"][a]={"planned":len(cs),"primary":dict(num),"fallback":tails[a,"fallback"],"retry":tails[a,"retry"]}
    # Reserve corrections across 32 comparisons, 5 metrics and 3 language slices even if only one is examined.
    k=P["max_pairs"]*len(P["metrics"])*len(P["scopes"])
    for a in s["arms"]:
        if a==arm0: continue
        result=out["comparisons"][a+" minus "+arm0]={}
        for scope in P["scopes"]:
            for m in P["metrics"]:
                grouped=defaultdict(list); missing=0
                for c,case in cs.items():
                    if m not in case["measures"] or (scope!="all" and case["language"]!=scope): continue
                    if (c,a,m) not in grades or (c,arm0,m) not in grades: missing+=1;continue
                    grouped[case["root"]].append(int(grades[c,a,m])-int(grades[c,arm0,m]))
                roots=len(grouped); comparable=sum(map(len,grouped.values()))
                entry=result[f"{scope}/{m}"]={"eligible":missing+comparable,"paired":comparable,"missing":missing,
                                              "observed_roots":roots,"decision":"no_data","mean":None,"interval":None}
                if missing or roots<P["min_independent_roots"]: continue
                avg=mean(mean(d) for d in grouped.values())
                half=math.sqrt(2*math.log(2*k/P["alpha_familywise"])/roots)
                lo=max(-1,avg-half); hi=min(1,avg+half)
                entry.update(mean=avg,interval=[lo,hi])
                if s["stage"]!="custodied":
                    entry["decision"]="fixture_only" if s["stage"]=="fixture" else "open_descriptive_only"
                elif lo>P["min_effect"]: entry["decision"]="above_margin"
                elif hi< -P["min_effect"]: entry["decision"]="below_margin"
                else: entry["decision"]="inconclusive"
    return out

def trusted(path, expected):
    b=Path(path).read_bytes()
    need(sha(expected) and digest(b)==expected,"independent evidence digest mismatch")
    x=parse(b);need(type(x) is list,"expected array");return x

def main(argv=None):
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="cmd", required=True)
    f=sub.add_parser("register"); f.add_argument("spec"); f.add_argument("destination")
    for op in ("wire","rules","score"):
        f=sub.add_parser(op); f.add_argument("registration"); f.add_argument("sha256")
        if op in ("wire","rules"): f.add_argument("case")
        if op=="wire": f.add_argument("arm")
        if op=="score":
            for name in ("attempts","attempts_sha256","evaluations","evaluations_sha256"): f.add_argument(name)
    sub.add_parser("rules-pin")
    ns=p.parse_args(argv)
    if ns.cmd=="rules-pin": return rules_spec()
    if ns.cmd=="register":
        b=registration_bytes(parse(Path(ns.spec).read_bytes()))
        with open(ns.destination,"xb") as f: f.write(b)
        return {"registration_sha256":digest(b),"registered":True,"remote_submissions":0}
    s=reopen(ns.registration,ns.sha256)
    if ns.cmd=="score":
        return report(s,trusted(ns.attempts,ns.attempts_sha256),trusted(ns.evaluations,ns.evaluations_sha256))
    c=next((c for c in s["cases"] if c["id"]==ns.case),None);need(c,"unknown case")
    if ns.cmd=="rules": return {"text":controls(raw(view(c))),"kind":"rules","visible_sha256":h(view(c)),
                               "registration_sha256":ns.sha256}
    need(ns.arm in s["arms"],"unknown arm")
    return dict(make_wire(s["arms"][ns.arm],c), registration_sha256=ns.sha256)

if __name__=="__main__":
    try: print(json.dumps(main(), ensure_ascii=False, sort_keys=True,allow_nan=False))
    except (ValueError, OSError, TypeError, KeyError, AttributeError, UnicodeError) as e:
        print(str(e), file=sys.stderr); sys.exit(2)
