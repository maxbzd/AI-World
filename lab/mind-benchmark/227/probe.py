"""CLI/controls; input directory contains ONLY pinned allowlisted blobs."""
import argparse,json,sys,tempfile,copy,time,resource
from pathlib import Path
import torch
from sft import *
def reject(fn,exc,why):
    try:fn()
    except exc as e:
        need(why in str(e),"wrong refusal: "+str(e));return str(e)
    raise AssertionError("accepted negative control: "+why)
def baseline_red(): check_mask([2,5,1],[2,5,1],[5,1])
def run(index,inputs,snap,out):
    profiles,pool,valid=data(inputs)
    import engine, profiles as pr
    p=profiles[index]; nf=engine.Native(p,snap)
    need(all(row["training_approved"] is False for row in json.loads((inputs/"eligibility.json").read_text())["profiles"]),"new status; review")
    start=time.perf_counter()
    controls={}
    controls["visible_prompt_scored"]=reject(baseline_red,ValueError,"mask/target")
    tok=TokenBridge(nf)
    controls["truncated_answer"]=reject(lambda:check_mask([2,5],[-100,5],[5,1]),ValueError,"mask/target")
    by,allrows,counts=prep(pool,tok)
    _,val,vcounts=prep(valid,tok)
    def lengths(rows):
        ns=[sum(v!=-100 for v in y) for _,x,y in rows]
        return {"n":len(ns),"min":min(ns),"max":max(ns),"total":sum(ns)}
    label_lengths={"train":lengths(allrows),"validation":lengths(val)}
    need(len(val)==16 and len(by)==4,"training partitions")
    order=[by[k][i] for i in range(8) for k in sorted(by)]
    need(not set(a[0] for a in allrows)&set(a[0] for a in val),"validation overlap")
    out.mkdir(exist_ok=False,parents=True)
    controls["overlength_flagged"]=prep([("x","ru","id","x",{"intent":"a","first_step":"b","rationale":"c","abstain":False})],tok,limit=3)[2][0]["status"]
    need(controls["overlength_flagged"]=="overlength","overlength")
    # Tokenizers can retain native BPE caches. Drop them before constructing CPU models.
    del nf,tok
    import gc,ctypes
    gc.collect()
    if sys.platform.startswith("linux"):ctypes.CDLL(None).malloc_trim(0)
    controls["deadline"]=reject(lambda:train(p,order,val,out/"deadline",seconds=0),TimeoutError,"budget")
    controls["oom"]=reject(lambda:train(p,order,val,out/"oom",fault="oom"),torch.OutOfMemoryError,"injected")
    controls["nonfinite"]=reject(lambda:train(p,order,val,out/"nan",fault="nan"),ValueError,"NaN gradient")
    for tag in ("oom","nan","deadline"):need(not (out/tag/"release.json").exists(),"false release")
    full=train(p,order,val,out/"continuous")
    paused=train(p,order,val,out/"split",pause=2);need(paused=={"paused":2},"pause")
    # Mutate an Adam first moment without changing shape/step; the receipt must catch it.
    ck=out/"split"/(json.loads((out/"split"/"resume.json").read_text())["sha256"]+".pt")
    pristine=ck.read_bytes()
    state=torch.load(ck,weights_only=True,map_location="cpu")
    for moment in state["opt"]["state"].values():moment["exp_avg"].zero_()
    torch.save(state,ck)
    controls["changed_optimizer"]=reject(lambda:train(p,order,val,out/"split",resume=True),ValueError,"checkpoint digest")
    ck.write_bytes(pristine)
    controls["wrong_data_resume"]=reject(lambda:train(p,list(reversed(order)),val,out/"split",resume=True),ValueError,"checkpoint identity")
    resumed=train(p,order,val,out/"split",resume=True)
    need(full==resumed,"resume differs")
    controls["second_completion"]=reject(lambda:train(p,order,val,out/"split",resume=True),ValueError,"already complete")
    dst=out/"split"/"local-adapter.safetensors";meta=json.loads((out/"split"/"release.json").read_bytes()); bind=packet(p,order)
    m=factory(p);ps,_=install(m,p)
    controls["foreign_revision"]=reject(lambda:reload_adapter(dst,meta,dict(bind,profile="0"*40),meta["base"],ps),ValueError,"identity")
    controls["wrong_base"]=reject(lambda:reload_adapter(dst,meta,bind,"0"*64,ps),ValueError,"identity")
    controls["altered_bytes"]=reject(lambda:reload_adapter(dst,dict(meta,adapter_hash="0"*64),bind,meta["base"],ps),ValueError,"digest")
    # Label shuffle: retain each original prefix, rotate entire labeled answer segments.
    shuffled=[]
    for i,(key,x,y) in enumerate(order):
        _,_,yy=order[(i+1)%len(order)]
        target=[v for v in yy if v!=-100];cut=y.index(next(v for v in y if v!=-100))
        xx=x[:cut]+target
        need(len(xx)<=1024,"shuffled sequence budget")
        shuffled.append((key,xx,[-100]*cut+target))
    sham=train(p,shuffled,val,out/"shuffled")
    need(sham["adapter_signature"]!=full["adapter_signature"],"label permutation inert")
    # Hash-chain summary contains no optimizer or model bytes.
    report=dict(profile=p["repo"],revision=p["revision"],loader=pr.runtime(p),actor="fixture",environment="lab.cpu",approved_for_training=False,
       mode="local random tiny; projected real tokenizer IDs, not pretrained model",trial=full,resume_exact=full==resumed,
       checkpoint="trusted local only; optimizer, scheduler, RNG, cursor, elapsed; separate from adapter",
       counts={s:sum(row["n"] for row in counts if row["status"]==s) for s in ("ok","overlength")},
       dropped_by_language_and_intent=[r for r in counts+vcounts if r["status"]!="ok"],
       train_sources=dict(Counter(k.split(":")[0] for k,x,y in order)),train_languages={l:8*sum(1 for s,ll in by if ll==l) for l in ("ru","uk")},
       validation_used_for_updates=False,validation_source="226 only",fixture_hashed_vocab=256,answer_token_lengths_with_eos=label_lengths,
       shuffled_validation_ce=sham["validation_ce_adapter"],shuffled_signature=sham["adapter_signature"],controls=controls,
       gpu_peak=None,gpu_time=None,full_model_quality=None)
    write(out/"report.json",report)
    print(json.dumps({"profile":p["repo"],"step":4,"controls":len(controls),"max_delta":full["logit_delta"],"clean_reload":full["reload_delta"],"resume_exact":True,"elapsed_s":round(time.perf_counter()-start,3),"maxrss_kib_linux":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--device",choices=("cpu","gpu"),default="cpu")
    ap.add_argument("--mode",choices=("tiny","qlora","full"),default="tiny")
    ap.add_argument("--red",action="store_true");ap.add_argument("--inputs",type=Path);ap.add_argument("--snapshots",type=Path)
    ap.add_argument("--index",type=int,choices=range(4));ap.add_argument("--out",type=Path)
    args=ap.parse_args()
    if (args.mode,args.device)!=("tiny","cpu"):raise ValueError("hardware/real training disabled before load")
    if args.red:baseline_red()
    if any(x is None for x in (args.inputs,args.snapshots,args.index,args.out)):ap.error("missing offline inputs")
    run(args.index,args.inputs,args.snapshots,args.out)
if __name__=="__main__":
    try:main()
    except (ValueError,TimeoutError,MemoryError,torch.OutOfMemoryError) as e:
        print("blocked:",str(e),file=sys.stderr);sys.exit(2)

