"""Strictly separated observations, claims and atlas coverage. No inference called."""
import argparse, hashlib, json, re, tempfile
from collections import Counter
from pathlib import Path
from world import need,dump,rows
from controls import editorial,seats,concurrent_seat,three_editions
from annual import CHECKS
from native import PINS,BASE
HERE=Path(__file__).resolve().parent
def loadjson(p):
    def unique(pairs):
        d=dict(pairs);need(len(d)==len(pairs),"duplicate JSON key");return d
    def nonfinite(s):raise ValueError("nonfinite")
    return json.loads(p.read_bytes(),object_pairs_hook=unique,parse_constant=nonfinite)
def account(a):
    q=a["audience"]; edges=[(11,i) for i in (2,3,4)]+[(21,i) for i in (3,4,5,6)]
    need(q["links"]==len(set(edges)) and q["unique_known"]==len({r for _,r in edges}) and q["unique_total"] is None,"follower union/unknown total")
    after=a["after_revocation"]; ids=lambda page:[p["post_id"] for p in a[page]["posts"]]
    need(after["audience"]["links"]==6 and after["audience"]["unique_known"]==4 and after["link"] is None,"old protected link")
    need(ids("public")==[101] and ids("approved")==[102,101] and not ids("locked"),"profile rights")
    need([a[k]["account"]["account_id"] for k in ("public","locked")]==[11,21],"account identity")
    chain=a["chain"];need(len(chain)==4 and chain==sorted(set(chain)) and chain[-1]==after["receipt"]["event_ids"][0],"event chain")
    return {"edge_count":len(edges),"distinct_known":len({r for _,r in edges}),"external_unique":q["unique_total"],"delivered_views":None,
            "after_revoke":after["audience"],"public_ids":ids("public"),"approved_ids":ids("approved"),"journal_refs":chain}
def newspaper(t):
    c=t["public_chain"];need(len(c)>=4,"missing three reprints")
    need(c[0]["origin"]["relation"]=="primary","no observed origin")
    for old,new in zip(c,c[1:]):
        need(new["origin"]["relation"] in {"quote","retelling"} and new["origin"]["parent"]==old["target"] and old["root"]==new["root"] and new["target"]["world_id"]==old["target"]["world_id"] and new["attributed_seq"]>old["attributed_seq"],"invalid newspaper lineage")
    need(len({v["target"]["author"] for v in c[:4]})==4 and len({v["root"] for v in c[:4]})==1,"reprint/control count")
    need(t["before"]["for_count"]==1 and t["after"]["choice"]=="decline" and t["old_only_14"]["choice"]=="follow" and t["unread_16"]["choice"]=="unread" and t["unread_16"]["source_refs"]==[],"recipient knowledge")
    rec=t["receipt_15"];need(rec["accepted"] and rec["event_refs"] and rec["event_refs"]==t["after"]["source_refs"] and rec["revision"]>max(t["reads_15"]),"correction not delivered")
    d=t["decisions"];need([v["followed"] for v in d]==[20,None,None] and not d[-1]["accepted"] and t["without_delivery_15"]["followed"]==20 and t["independent_17"]["for_count"]==2,"counterfactual or independent witness")
    return {"prefix_reprints":3,"prefix_roots":len({v["root"] for v in c[:4]}),"public_refs":[v["attributed_seq"] for v in c[:4]],"full_chain_editions":len(c),
            "reader_14":t["old_only_14"]["choice"],"reader_15":t["after"]["choice"],"reader_16":t["unread_16"]["choice"],"receipt":rec["event_refs"],
            "without_delivery_15_followed":t["without_delivery_15"]["followed"],"independent_with_witness":t["independent_17"]["for_count"],"world":t["world_id"]}
def links(doc):
    atlas={}
    for line in doc.splitlines():
        m=re.match(r"^\| ((?:1[6-9]|20)\.[1-4]) \| (.+?) \| (.+?) \| (.+?) \|$",line)
        if m: atlas[m[1]]=list(m.groups()[1:])
    annual=[(int(i),task,group) for i,task,group in re.findall(r"^\| \[№(\d+) · ([^\]]+)\]\([^)]+\) \| (1[6-9]|20) .+\|$",doc,re.M)]
    need(len(atlas)==20 and len(annual)==36 and {i for i,_,_ in annual}==set(CHECKS),"atlas drift")
    return atlas,annual
LIMITS={
"16.1":"No joined site/address/owner transfer.", "16.2":"No discovery timeline without privileged address knowledge.",
"16.3":"No dated archive tested against a live closed-form submission.","16.4":"One-seat/retry and restore probes are not a host saturation / recovery-time experiment.",
"17.1":"Known subscriptions only, not measured reading. External intersection unknown.","17.2":"No joined action/undo/time journal; subscription is not an impression.",
"17.3":"No cross-format consumption replay.","17.4":"No counterfactual campaign, trust or purchase ledger.",
"18.1":"Native role module and isolated memory/forward ledger are not a single game; no claim about all UI surfaces.",
"18.2":"No independently executed alias-disclosure comparison.","18.3":"Quiet hours tested; email versioning / double booking not joined.",
"18.4":"Historical view and later access separated; no time-bound asset licence implementation joined.",
"19.1":"Publisher-declared relationships; not independent adjudication of external truth.","19.2":"Scripted decisions, one thread of events; not a model quality estimate.",
"19.3":"Synthetic transit proxy (affected residents), not real editorial or audience importance.",
"19.4":"Known future and private evidence filtered in rule control; no blind human ratings.",
"20.1":"No novel app with a verified independent first user.","20.2":"Synthetic allow-list; not a run of product #153.",
"20.3":"No 30-day organic cohort observed.","20.4":"Synthetic old obligation survives migration; no complete closure, obligation settlement or community recovery."}
def generate(e,doc,root):
    atlas,annual=links(doc)
    obs=[]
    def add(label,k,provenance,ref,value,viewer):
        obs.append(dict(claim_id=label,source=k,input_sha=PINS.get(k,BASE),provenance=provenance,journal_ref=ref,observation=value,observer=viewer))
    for k in ("recorded_account","fresh_account"):
        if k in e:add(k,"81","replay" if k.startswith("recorded") else "core_run","inputs.json#/"+k,account(e[k]),"11 owner; public and approved views kept separate")
    for k in ("recorded_news","fresh_news"):
        if k in e:add(k,"112","replay" if k.startswith("recorded") else "core_run","inputs.json#/"+k,newspaper(e[k]),"separate authorized records for readers 14,15,16; 17 independent witness")
    rec=e["recorded_forms"];need(rec and all(v["seq"]>0 and v["copy_rows"]==0 and v["confirmed_after_kill"]>0 for v in rec),"recovery journal")
    add("recorded_forms","104","replay","inputs.json#/recorded_forms",[{"seed":v["seed"],"seq":v["seq"],"confirmed_after_kill":v["confirmed_after_kill"],"copy_rows":v["copy_rows"]} for v in rec],"synthetic workshop operator; published recovery recordings only")
    need("tests::revoke_prevents_search_notification_and_old_link_without_mutation" in e["boundaries"] and "tests::thousand_redelivery_and_quiet_hours" in e["boundaries"] and "tests::reject_foreign_scopes_even_with_matching_numeric_ids" in e["boundaries"],"missing boundary observations")
    add("boundaries","89","component_run","inputs.json#/boundaries",e["boundaries"],"native test harness; fixed local actors")
    if "forms" in e:
        need("two_sqlite_connections_one_seat_even_after_changed_terms" in e["forms"],"no concurrent seat test")
        add("forms","104","core_run","inputs.json#/forms",e["forms"],"pinned two-connection native test; named assertions, not raw receipts")
    f=rows(root); seat=seats(root); seat['concurrent']=concurrent_seat(root); news=editorial(); rumor=three_editions()
    for label,v,role in [("rights",f,"B after revocation; G offline; separate world-B observer"),("last_seat",seat,"site V,B and offline G at desk; deterministic ordering"),("three_reprints",rumor,"readers 14/15/16, no privileged future"),("selection",news,"editor receives only public observations through cutoff")]:
        add(label,"219","fixture","fixture.json#/"+label,v,role)
    # Every measured reference resolves to a journal or an executed assertion. Null = not tested.
    which={"16.4":["last_seat","recorded_forms"]+(["forms"] if "forms" in e else []),"17.1":[k for k in ("recorded_account","fresh_account") if k in e],
           "18.1":["rights","boundaries"],"18.3":["boundaries"],"18.4":["rights"],"19.1":["three_reprints"]+[k for k in ("recorded_news","fresh_news") if k in e],
           "19.2":["three_reprints"]+[k for k in ("recorded_news","fresh_news") if k in e],"19.3":["selection"],"19.4":["selection"],"20.2":["rights"],"20.4":["rights"]}
    by={v["claim_id"]:v for v in obs}
    digital=[];coverage=[]
    for cid,(name,condition,expected) in atlas.items():
        keys=which.get(cid,[]); e_rows=[by[x] for x in keys]
        state="pass" if cid in {"17.1","19.1","19.2"} else "inconclusive" if keys else "unrun"
        # Report bounded replay without suggesting the full game/build passes.
        subject=keys[-1] if keys else None
        digital.append(dict(check_id=cid,name=name,condition=condition,expected=expected,claims=keys,
                            observations=[dict(claim_id=r["claim_id"],provenance=r["provenance"],observer=r["observer"],journal_ref=r["journal_ref"]) for r in e_rows],state=state,limitation=LIMITS[cid]))
        coverage.append(dict(check_id=cid,scope=name+" · "+condition,build_sha=by[subject]["input_sha"] if subject else BASE,
                             state=state,command="python3 -B report.py verify" if keys else None,
                             evidence_ref="digital.jsonl#"+cid if keys else None,owner="219 (open lab)",limitation=LIMITS[cid]))
    annual_out=[dict(task=n,title=task,section=sec,acceptance=CHECKS[n],atlas_rows=[x for x in atlas if x.startswith(sec+".")],status="plan_reference_not_an_individual_task_pass") for n,task,sec in annual]
    return {"fixture.json":dump(dict(rights=f,last_seat=seat,selection=news,three_reprints=rumor))+"\n","claims.jsonl":"".join(dump(v)+"\n" for v in obs),"digital.jsonl":"".join(dump(v)+"\n" for v in digital),"coverage.jsonl":"".join(dump(v)+"\n" for v in coverage),"annual.jsonl":"".join(dump(v)+"\n" for v in annual_out)}
def main():
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["generate","verify","mutant"]);p.add_argument("--atlas",type=Path,default=HERE.parents[2]/"docs/mind-benchmark/ATLAS.md");a=p.parse_args()
    e=loadjson(HERE/"inputs.json")
    if a.mode=="mutant":e["recorded_account"]["audience"]["unique_known"]=7
    with tempfile.TemporaryDirectory() as d:
        x=generate(e,a.atlas.read_text(),d)
    for k,v in x.items():
        if a.mode=="generate":(HERE/k).write_text(v)
        else:need((HERE/k).read_bytes()==v.encode(),"changed output: "+k)
    if a.mode=="verify":
        m=loadjson(HERE/"manifest.json")
        expected={f.name for f in HERE.iterdir() if f.is_file() and f.name!="manifest.json"}
        need(len(m["files"])==len(expected) and {f["path"] for f in m["files"]}==expected,"manifest coverage")
        for item in m["files"]:
            b=(HERE/item["path"]).read_bytes();need(len(b)==item["bytes"] and hashlib.sha256(b).hexdigest()==item["sha256"],"changed file: "+item["path"])
    print("20 atlas rows; 36 annual conditions; verified open controls")
if __name__=="__main__":
    try: main()
    except (KeyError,ValueError,OSError) as err:raise SystemExit("FAIL: "+str(err))

