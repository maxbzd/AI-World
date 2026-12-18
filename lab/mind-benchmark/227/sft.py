"""A local tiny adaptation experiment. No target checkpoint or network path."""
import os
os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",CUDA_VISIBLE_DEVICES="",HF_HUB_DISABLE_TELEMETRY="1",DO_NOT_TRACK="1",TOKENIZERS_PARALLELISM="false")
import argparse, hashlib, json, math, time
from collections import Counter
from pathlib import Path
import torch
from torch import nn
from safetensors.torch import load_file,save_file
from inputs import FILES,sha,need,data
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def write(f,x):f.write_bytes(canon(x)+b"\n")
def signature(sd):
    h=hashlib.sha256()
    for n,t in sorted(sd.items()):
        h.update(canon([n,list(t.shape),str(t.dtype)]));h.update(t.detach().cpu().contiguous().numpy().tobytes())
    return h.hexdigest()
class TokenBridge:
    """Use verified #209 framing, #204 target-only masking/EOS. For tiny ONLY project IDs into fixture vocab."""
    def __init__(self,native):self.native=native;self.eos_token_id=1
    def reduced(self,ids):return [1 if i==self.native.end else 2 if i==self.native.start else 4+i%252 for i in ids]
    def apply_chat_template(self,msg,**kwargs):
        need(len(msg)==2 and msg[1]["role"]=="user" and kwargs==dict(tokenize=True,add_generation_prompt=True,enable_thinking=False),"framing")
        ids,_=self.native.render({"observation":msg[1]["content"],"allowed_tools":[]},"structured")
        return self.reduced(ids)
    def encode(self,s,add_special_tokens=False):
        need(not add_special_tokens,"extra specials")
        ids=self.native.t.encode(s,add_special_tokens=False).ids
        need(self.native.end not in ids and self.native.start not in ids,"target boundary")
        return self.reduced(ids)
def check_mask(x,y,full):
    n=len(x)-len(full)
    need(n>0 and len(full)>1 and len(x)==len(y) and y[:n]==[-100]*n and x[n:]==full and y[n:]==full and y[-1]==1,"mask/target")
def prep(pool,tokenizer,limit=1024):
    import train204
    by={}; kept=[]; stats=Counter()
    for src,lang,key,text,target in pool:
        outcome="ok"
        try:x,y=train204.encode(tokenizer,text,target,limit)
        except ValueError as e:
            if str(e) not in ("answer/context exceeds sequence budget","context budget: no implicit truncation"):raise
            outcome="overlength"
        stats[(src,lang,target["intent"],outcome)]+=1
        if outcome=="ok":
            check_mask(x,y,tokenizer.encode(train204.canon(target).decode())+[1])
            kept.append((key,x,y))
            by.setdefault((src,lang),[]).append((key,x,y))
    return by,kept,[dict(source=s,language=l,intent=i,status=o,n=n) for (s,l,i,o),n in sorted(stats.items())]
def factory(p):
    import transformers as tr
    import profiles as pr
    cls,ver=pr.runtime(p)
    need(tr.__version__==ver and torch.__version__.split("+")[0]=="2.6.0","runtime")
    torch.manual_seed(227)
    tc=dict(vocab_size=256,hidden_size=32,intermediate_size=64,num_hidden_layers=1,num_attention_heads=2,num_key_value_heads=1,head_dim=16,max_position_embeddings=1024,eos_token_id=1,pad_token_id=0,attention_dropout=0.)
    if p["model_type"]=="qwen3": cfg=tr.Qwen3Config(**tc)
    else:
        tc.update(num_hidden_layers=2,linear_num_key_heads=1,linear_num_value_heads=2,linear_key_head_dim=16,linear_value_head_dim=16,linear_conv_kernel_dim=4,layer_types=["linear_attention","full_attention"],rope_parameters=dict(rope_type="default",rope_theta=10000.,mrope_section=[2,2,4],mrope_interleaved=True))
        cfg=tr.Qwen3_5Config(text_config=tc,vision_config=dict(depth=1,hidden_size=16,num_heads=2,intermediate_size=32,out_hidden_size=32,deepstack_visual_indexes=[]),image_token_id=260,video_token_id=261,vision_start_token_id=262,vision_end_token_id=263)
    m=getattr(tr,cls)(cfg).cpu().eval()
    for par in m.parameters():par.requires_grad_(False)
    return m
class LowRank(nn.Module):
    def __init__(self,linear):
        super().__init__();self.base=linear
        self.a=nn.Parameter(torch.randn(8,linear.in_features)*.02)
        self.b=nn.Parameter(torch.zeros(linear.out_features,8));self.drop=nn.Dropout(.05)
    def forward(self,x):
        return self.base(x)+2*torch.nn.functional.linear(torch.nn.functional.linear(self.drop(x),self.a),self.b)
def install(m,p):
    prefix="model.layers.0" if p["model_type"]=="qwen3" else "model.language_model.layers.1"
    names=[prefix+".self_attn."+s for s in ("q_proj","v_proj")]
    for name in names:
        base=m.get_submodule(name);need(isinstance(base,nn.Linear),"adapter target")
        parent,child=name.rsplit(".",1);setattr(m.get_submodule(parent),child,LowRank(base))
    ps=dict((k,v) for k,v in m.named_parameters() if v.requires_grad)
    need(set(ps)=={k+"."+s for k in names for s in ("a","b")},"trainable scope")
    return ps,names
def frozen(m):return signature({k.replace(".base.weight",".weight").replace(".base.bias",".bias"):p for k,p in m.named_parameters() if not p.requires_grad})
def logits(m,seq):
    m.eval()
    with torch.no_grad():return m(input_ids=torch.tensor([seq]),use_cache=False).logits.detach()
def read_weights(params,sd):
    need(set(params)==set(sd),"parameter keys")
    with torch.no_grad():
        for k,p in params.items():
            t=sd[k];need(t.dtype==p.dtype and t.shape==p.shape and torch.isfinite(t).all(),"invalid tensor")
            p.copy_(t)
def packet(profile,rows):
    return {"schema":"227.cpu.v1","architecture":profile["model_type"],"profile":profile["revision"],"seed":227,"random_base":True,"recipe":"r8-a16-d05-lr1e-4-ac8-steps4","data_sha256":sha(canon(rows))}
def finite(value,reason):
    if not torch.isfinite(value).all(): raise ValueError(reason)
def train(p,order,validation,dest,*,resume=False,pause=None,fault=None,seconds=150):
    torch.set_num_threads(1);torch.use_deterministic_algorithms(True)
    start=time.monotonic()
    def budget():
        if time.monotonic()-start>=seconds:raise TimeoutError("wall budget")
    def consume():
        budget()
        if fault=="oom":raise torch.OutOfMemoryError("injected allocation refusal")
    if not resume:dest.mkdir(exist_ok=False)
    need(not (dest/"release.json").exists(),"already complete")
    checkpoint=dest/"resume.json"
    need(checkpoint.exists()==resume,"resume mismatch")
    need(len(order)==32 and len({s[0] for s in order})==32,"32 different training rows required")
    bind=packet(p,order)
    budget();m=factory(p);base=frozen(m); probe=validation[0][1][:32]; before=logits(m,probe)
    ps,names=install(m,p);zero=logits(m,probe)
    need(torch.equal(before,zero) and frozen(m)==base,"zero control")
    opt=torch.optim.AdamW(ps.values(),lr=.0001,weight_decay=0.)
    sch=torch.optim.lr_scheduler.LambdaLR(opt,lambda step:1-.1*step)
    step=0;curve=[];spent=0
    if resume:
        pointer=json.loads(checkpoint.read_bytes())
        h=pointer["sha256"]
        need(isinstance(h,str) and len(h)==64 and all(c in "0123456789abcdef" for c in h),"checkpoint digest")
        blob=dest/(h+".pt")
        need(blob.is_file() and not blob.is_symlink() and blob.stat().st_size<4*1024**2 and sha(blob.read_bytes())==h,"checkpoint digest")
        state=torch.load(blob,map_location="cpu",weights_only=True)
        need(state["bind"]==bind and state["base"]==base,"checkpoint identity")
        step=state["step"];curve=state["curve"];spent=state["spent"]
        need(type(step)==int and 0<step<4 and len(curve)==step and state["next"]==step*8,"position")
        read_weights(ps,state["weights"]);opt.load_state_dict(state["opt"]);sch.load_state_dict(state["sch"]);torch.set_rng_state(state["rng"])
        need(sch.last_epoch==step and all(int(opt.state[v]["step"])==step for v in ps.values()),"optimizer/scheduler")
        start-=spent
    m.train()
    while step<4:
        consume(); opt.zero_grad(set_to_none=True);ls=[]
        for _,x,y in order[step*8:step*8+8]:
            budget();out=m(input_ids=torch.tensor([x]),labels=torch.tensor([y]),use_cache=False)
            loss=out.loss; finite(loss,"NaN loss");(loss/8).backward();ls.append(float(loss.detach()))
        if fault=="nan":next(iter(ps.values())).grad.fill_(float("nan"))
        need(all(v.grad is not None for v in ps.values()),"missing grad")
        for v in ps.values():finite(v.grad,"NaN gradient")
        norm=nn.utils.clip_grad_norm_(list(ps.values()),1.0,error_if_nonfinite=True)
        need(float(norm)>0 and all(v.grad is None for v in m.parameters() if not v.requires_grad),"gradient isolation")
        opt.step();sch.step();step+=1;curve.append({"step":step,"loss":sum(ls)/8,"gradient_preclip":float(norm),"lr_next":sch.get_last_lr()[0]})
        budget()
        if step<4:
            temp=dest/"state.tmp"
            torch.save(dict(bind=bind,base=base,step=step,next=8*step,weights={k:v.detach() for k,v in ps.items()},opt=opt.state_dict(),sch=sch.state_dict(),rng=torch.get_rng_state(),curve=curve,spent=time.monotonic()-start),temp)
            need(temp.stat().st_size<4*1024**2,"checkpoint size")
            h=sha(temp.read_bytes());temp.replace(dest/(h+".pt"))
            ptr=dest/"resume.tmp";write(ptr,{"sha256":h});ptr.replace(checkpoint)
        if step==pause:return {"paused":step}
    after=logits(m,probe);delta=float((after-before).abs().max())
    need(frozen(m)==base and math.isfinite(delta) and delta>0,"base/logit change")
    w={k:v.detach().contiguous() for k,v in ps.items()}
    dst=dest/"local-adapter.safetensors"
    save_file(w,str(dst))
    meta={"bind":bind,"base":base,"adapter_hash":sha(dst.read_bytes()),"step":step,"targets":names}
    fresh=factory(p);need(frozen(fresh)==base,"fresh base")
    fps,_=install(fresh,p)
    reload_adapter(dst,meta,bind,base,fps)
    diff=float((after-logits(fresh,probe)).abs().max());need(diff==0,"reload mismatch")
    # Validate on held-out families, compare same base using teacher-forced answer CE, not a game grade.
    def ce(net):
        net.eval()
        with torch.no_grad():return [float(net(input_ids=torch.tensor([x]),labels=torch.tensor([y]),use_cache=False).loss) for _,x,y in validation]
    base_val=ce(factory(p));adapter_val=ce(fresh)
    need(all(math.isfinite(f) for f in base_val+adapter_val),"validation")
    budget();write(dest/"release.json",meta)
    return dict(fixture=True,base_signature=base,adapter_signature=signature(w),targets=names,trainable=sum(v.numel() for v in ps.values()),curve=curve,step=step,seen_rows=step*8,zero_delta=0,logit_delta=delta,reload_delta=diff,validation_n=len(validation),validation_ce_base=sum(base_val)/len(base_val),validation_ce_adapter=sum(adapter_val)/len(adapter_val))
def reload_adapter(path,meta,bind,base,ps):
    need(meta["bind"]==bind and meta["base"]==base and meta["step"]==4,"adapter identity")
    need(not path.is_symlink() and sha(path.read_bytes())==meta["adapter_hash"],"adapter digest")
    read_weights(ps,load_file(str(path)))

