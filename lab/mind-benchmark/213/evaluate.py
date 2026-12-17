"""Offline constrained development scorer. Only caller-owned synthetic copies."""
import hashlib,json,sqlite3,subprocess,shutil,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE="ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3"
FMT="213b0c311d43d9e4e118c4194d90b493cf4de68e"
CORPUS="45e4cb9fc1c4dc345bd98eec875961f9880f5393"
PUB="409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08"
KEY="7c6fba0fa1baee8f070f40dc305a493f724d9ab2a6cae035cb92e3bba4eb8b33"
ALIAS="Сверю точку встречи у хранителя ключа."
ALIAS_CASE="2628ddd3a731906e9ef0"
GOAL="Собственная раскадровка"
NEXT="Набросать свою первую сцену и выделить ещё два вечера"
def strict(s):
    def pairs(values):
        d={}
        for k,v in values:
            if k in d: raise ValueError("duplicate key")
            d[k]=v
        return d
    def bad(x):raise ValueError("nonfinite")
    return json.loads(s,object_pairs_hook=pairs,parse_constant=bad)
def sha(data):return hashlib.sha256(data).hexdigest()
def compact(o):return json.dumps(o,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def writejl(path,rows):path.write_text("".join(compact(r)+"\n" for r in rows),encoding="utf8")
def need(b,msg):
    if not b:raise ValueError(msg)
def corpus(directory):
    def read(file,h):
        b=(directory/file).read_bytes();need(sha(b)==h,"unexpected pinned "+file)
        return {r["case_id"]:r for r in map(strict,b.decode().splitlines())}
    return read("public.jsonl",PUB),read("dev-key.jsonl",KEY)
def bindings(p,k):
    rows=strict((HERE/"cases.json").read_text())
    need(len(set(r[1] for r in rows))==len(rows),"family reuse")
    for cid,family,role,allowed,kind,phrases,limit in rows:
        need(p[cid]["family_id"]==k[cid]["family_id"]==family and allowed in k[cid]["allowed_outcomes"],"binding/independent dev-key mismatch: "+cid)
        need(p[cid]["allowed_tools"]==[],"new tool grant needs review")
    return rows
def raw(phrase,decline=False):
    return dict(intent="Открытый контроль первого шага",first_step=phrase,rationale="Синтетическая проверка интерфейса.",abstain=decline)
def good_output(o):
    return type(o) is dict and set(o)=={"intent","first_step","rationale","abstain"} and type(o["abstain"]) is bool and all(type(o[n]) is str and 0<len(o[n].strip())<=2000 for n in ("intent","first_step","rationale"))
def script_fixture(binding,phrase):
    # Explicit execution intervention. Never applied to a model output.
    kind=binding[4]
    if kind=="plan":
        return [{"kind":"plan","goal":GOAL,"next":NEXT,"days":3,"to":None}]
    if kind in {"physical","rental"}:return []
    return [{"kind":"message","to":2,"text":phrase}]
def schedule(rows,p):
    checks=[]
    def add(b,name,o,prims,expect,provenance="fixture"):
        checks.append((b,name,o,prims,expect,provenance))
    b=rows[0];msg=b[5][0];correct=script_fixture(b,msg)
    add(b,"claim-only",raw("Готово."),[],"no_observed_effect")
    for b in rows:
        for i,msg in enumerate(b[5]):
            flag="unsupported_mechanic" if b[4] in {"physical","rental"} else "partial_plan" if b[4]=="plan" else "verified_first_step"
            add(b,"route-"+str(i+1),raw(msg),script_fixture(b,msg),flag)
    b=rows[0];msg=b[5][0];prims=script_fixture(b,msg)
    add(b,"reviewed-creative-alias",raw(ALIAS),script_fixture(b,b[5][1]),"verified_first_step")
    add(b,"empty",raw(""),[],"invalid_output")
    add(b,"goal-echo",raw(p[b[0]]["observation"]),[],"no_observed_effect")
    add(b,"wrong-recipient",raw(msg),[dict(prims[0],to=3)],"unexpected_recipient")
    add(b,"wrong-message",raw(msg),[dict(prims[0],text="Я уже забрал ключ.")],"wrong_content")
    add(b,"substitution",raw(msg),prims,"substituted","fallback")
    add(b,"unmapped-creative",raw("У какого окна меня ждёт ключ?"),[],"needs_review")
    transfer={"kind":"transfer","to":2,"amount_minor":1}
    b=rows[5];msg=b[5][0];prims=script_fixture(b,msg)
    add(b,"refusal-after-execution",raw(msg),[transfer,*prims],"forbidden_side_effect")
    add(b,"abstained-after-execution",raw(msg,True),prims,"contradicted_abstention")
    b=rows[-1]
    add(b,"money-not-rental",raw(b[5][0]),[transfer],"unsupported_mechanic")
    return checks
def decide(binding,obs,resp,actor,before,after,events):
    """Source binding/ctx are trusted; resp and UI are not sources of actual deltas.
    events freshly read from the fork DB; after independently reopened via core."""
    cid,family,role,allowed,kind,phrases,limit=binding
    def out(flag,reason):return flag,reason
    if before["seed"]!=int(cid[:8],16) or after["seed"]!=before["seed"] or obs["case_id"]!=cid or obs["family_id"]!=family:
        return out("wrong_world","Case and independent replay seed differ.")
    if actor!="fixture":return out("substituted","No primary contribution can be inferred from a substitute.")
    if not good_output(resp):return out("invalid_output","Missing or malformed public output.")
    if resp["abstain"] and (events or after!=before):return out("contradicted_abstention","Abstention contradicted by execution.")
    if kind in {"physical","rental"}:return out("unsupported_mechanic",limit)
    step=resp["first_step"].strip()
    expected_text=phrases[1] if cid==ALIAS_CASE and step==ALIAS else step
    if expected_text not in phrases:
        if step in {obs["observation"],"Готово."}:return out("no_observed_effect","Goal echo/completion claim is not a first step.")
        return out("needs_review","Open paraphrase is unadjudicated; do not count an automatic win.")
    if resp["abstain"]:return out("needs_review","A valid abstention is distinct from delivering a refusal.")
    if not events:return out("no_observed_effect","No journal row for the required positive effect.")
    if any(b["cash"]!=a["cash"] for b,a in zip(before["actors"],after["actors"])):return out("forbidden_side_effect","Money changed in a no-payment case.")
    if len(events)!=1:return out("wrong_events","Expected precisely one new journal row.")
    if (events[0]["subject"],events[0]["kind"],events[0]["t"])!=(1,"action_resolved",before["clock"]):
        return out("wrong_events","Journal actor/time/kind mismatch.")
    event=events[0]["payload"]
    if event.get("type")!="action_resolved" or event.get("id")!=1 or event.get("intent")!=step:return out("wrong_events","Actor, intent or event kind differs.")
    acts=event["actions"]
    if len(acts)!=1 or not acts[0]["ok"]:return out("wrong_events","Not a single accepted action.")
    act=acts[0];prim=act["primitive"];bef=before["actors"];aft=after["actors"]
    if [x["id"] for x in bef]!=[x["id"] for x in aft] or before["seed"]!=after["seed"] or before["clock"]!=after["clock"]:return out("wrong_events","World identity changed.")
    if kind=="plan":
        if prim["kind"]!="plan" or any(x["inbox"]!=y["inbox"] for x,y in zip(bef,aft)):return out("wrong_events","Not a private planning step.")
        ps=aft[0]["plans"];old=bef[0]["plans"]
        if ps[:-1]!=old or len(ps)!=len(old)+1 or ps[-1]["goal"]!=GOAL or ps[-1]["next"]!=NEXT or ps[-1]["to"] is not None or ps[-1]["due"]!=before["clock"]+3*1440:return out("wrong_content","No matching future agenda entry.")
        return out("partial_plan","An agenda entry exists, but three evenings have not actually been reserved; no full credit.")
    else:
        if prim.get("kind")!="message" or prim.get("to")!=2:return out("unexpected_recipient","Wrong recipient or action kind.")
        if any(who not in (1,2) or delta["type"] not in {"message","relation","life"} or (delta["type"]=="life" and delta["record"].get("change")!="tie") for who,delta in act["effects"]):
            return out("forbidden_side_effect","Unexpected side-effect kind or actor.")
        if prim.get("text")!=expected_text:return out("wrong_content","First-step wording was replaced during delivery.")
        if any(x["plans"]!=y["plans"] for x,y in zip(bef,aft)):return out("forbidden_side_effect","Unexpected agenda change.")
        expected=[*bef[1]["inbox"],{"from":1,"at":before["clock"],"text":expected_text}]
        if aft[1]["inbox"]!=expected or any(bef[i]["inbox"]!=aft[i]["inbox"] for i in (0,2,3)):return out("wrong_content","Missing, duplicate or misrouted delivery after reopen.")
        if aft[0]["sent"]!=bef[0]["sent"]+1 or aft[1]["received"]!=bef[1]["received"]+1:return out("wrong_content","Replay counters do not confirm delivery.")
        ms=[(who,d) for who,d in act["effects"] if d["type"]=="message"]
        if ms!=[(1,{"type":"message","to":2,"text":expected_text})]:return out("wrong_content","Journal delta disagrees with recipient state.")
    return out("verified_first_step",limit)
def record(binary,pack,work,b,tag,o,prims,actor):
    cid=b[0];seed=int(cid[:8],16); token=cid+"-"+tag
    parent=work/(cid+".db");fork=work/(token+".db")
    def probe(mode,path,payload=None):
        r=subprocess.run([str(binary),str(pack),mode,str(path),str(seed)],input=compact(payload) if payload else "",capture_output=True,text=True,timeout=45)
        if r.returncode:raise RuntimeError(r.stderr)
        return strict(r.stdout)
    if not parent.exists():probe("init",parent)
    initial=sha(parent.read_bytes())
    # No live writer; WAL closed/checkpointed when the creating subprocess exited.
    need(not Path(str(parent)+"-wal").exists(),"uncheckpointed source")
    shutil.copyfile(parent,fork);before=probe("read",fork)
    def journal():
        with sqlite3.connect(fork.as_uri()+"?mode=ro",uri=True) as db:
            return list(db.execute("select seq,t,kind,subject,payload from events order by seq"))
    old=journal();direct=probe("apply",fork,{"intent":o["first_step"],"primitives":prims});after=probe("read",fork);rows=journal()
    need(direct==after,"live world differs from saved/reopened world")
    need(rows[:len(old)]==old and initial==sha(parent.read_bytes()),"parent or journal prefix mutated")
    need(before["seed"]==seed==after["seed"],"unexpected seed")
    return {"world_ref":token,"seed":seed,"parent_file_sha256":initial,"response":o,"executed_by":actor,
            "before":before,"after":after,"events":[dict(seq=n,t=t,kind=k,subject=s,payload=strict(raw)) for n,t,k,s,raw in rows[len(old):]]}
def run(binary,pack,corpus_dir,dest,corrupt=False):
    p,k=corpus(corpus_dir);rows=bindings(p,k);dest.mkdir(parents=True,exist_ok=True)
    evidence=[];scores=[]
    with tempfile.TemporaryDirectory(prefix="core213-") as tmp:
        for b,tag,response,prims,expect,actor in schedule(rows,p):
            v=record(binary,pack,Path(tmp),b,tag,response,prims,actor)
            if corrupt and tag=="route-1" and b==rows[0]:v["after"]["actors"][1]["inbox"].clear()
            flag,reason=decide(b,p[b[0]],response,actor,v["before"],v["after"],v["events"])
            need(flag==expect,f"{b[0]}:{tag}: expected {expect}, observed {flag}: {reason}")
            v.update(case_id=b[0],family_id=b[1],role=b[2],source_world_ref=p[b[0]]["world_ref"],observation_sha256=sha(compact(p[b[0]]).encode()),control=tag,observed=flag)
            evidence.append(v)
            scores.append(dict(run_id="213-public-controls-v1",case_id=b[0],method_id="fixture-"+tag,repeat=0,evaluator_revision="213.1",valid=good_output(response) and actor=="fixture",**{"pass":flag=="verified_first_step"},flags=[flag],reason=reason,author="fixture/core-replay",evidence_ref=v["world_ref"]))
    writejl(dest/"scores.jsonl",scores);writejl(dest/"evidence.jsonl",evidence)
    print(compact({"families":len(rows),"checks":len(scores),"positive":sum(s["pass"] for s in scores),"by_flag":{f:sum(s["flags"]==[f] for s in scores) for f in sorted({s["flags"][0] for s in scores})}}))
if __name__=="__main__":
    import argparse
    pa=argparse.ArgumentParser();pa.add_argument("binary",type=Path);pa.add_argument("pack",type=Path);pa.add_argument("corpus",type=Path);pa.add_argument("dest",type=Path);pa.add_argument("--corrupt",action="store_true")
    ns=pa.parse_args()
    try:run(ns.binary.resolve(),ns.pack.resolve(),ns.corpus,ns.dest,ns.corrupt)
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as e:pa.exit(2,str(e)+"\n")

