"""Original Qwen3, FP32 CPU. Offline only. No pickle from third parties."""
import gc, hashlib, json, math, os, resource, signal, time
from packet import HERE, REV, PINS, GIB, canon, hashed, need, sha, free_memory
SYSTEM = 'Return only a JSON object with intent, first_step, rationale (one short factual reason), and abstain (boolean). Use the language of the observation. Do not claim an action was performed.'
def encode(tok,row):
    obs=row['observation']; tgt=canon(row['target'])
    need(not any(t in obs+tgt for t in tok.all_special_tokens if t),'embedded role token')
    prompt=tok.apply_chat_template([{'role':'system','content':SYSTEM},{'role':'user','content':obs}],tokenize=True,add_generation_prompt=True)
    body=tok.encode(tgt,add_special_tokens=False)
    need(prompt and body and tok.eos_token_id not in body,'empty/injected answer')
    tail=body+[tok.eos_token_id];x=prompt+tail;y=[-100]*len(prompt)+tail
    need(len(x)<=1024,'overlength: '+row['case_id']+'/'+row['language']+'/'+row['target']['intent'])
    check_mask(x,y,prompt,tail)
    return (row['case_id'],x,y,len(prompt))
def check_mask(x,y,prompt,tail):
    need(bool(prompt) and len(tail)>1 and x==prompt+tail and y==[-100]*len(prompt)+tail,'response-only mask')
def unique_object(pairs):
    """Used by json.loads for every object, before duplicate keys can collapse."""
    obj={}
    for key,value in pairs:
        if key in obj:raise ValueError("duplicate JSON key")
        obj[key]=value
    return obj

def decode_shape(text):
    try:
        obj=json.loads(text,object_pairs_hook=unique_object);return type(obj) is dict and set(obj)=={'intent','first_step','rationale','abstain'} and type(obj['abstain']) is bool and all(isinstance(obj[k],str) and bool(obj[k].strip()) for k in ('intent','first_step','rationale'))
    except (ValueError,TypeError):return False
def write(path,obj):
    temp=path.with_suffix(path.suffix+'.tmp');temp.write_text(canon(obj)+'\n');temp.replace(path)
def bind_id(data,a):
    return sha(canon({'schema':'246/cpu-fp32/v1','revision':REV,'data':PINS,'rows':{s:[v['case_id'] for v in rows] for s,rows in data.items()},
                     'custodian':a.review_sha,'source':{f:hashed(HERE/f) for f in ['packet.py','train.py','snapshot.json']}}).encode())
def run(a,data):
    os.umask(0o077)
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',CUDA_VISIBLE_DEVICES='',TOKENIZERS_PARALLELISM='false')
    start=time.monotonic();out=a.out
    if not a.resume:out.mkdir(mode=0o700)
    need(not (out/'complete.json').exists(),'already completed')
    req=bind_id(data,a)
    if a.resume:
        meta=json.loads((out/'intent.json').read_bytes());need(meta['bind']==req,'resume input change')
    else:
        meta={'bind':req,'started_unix':time.time(),'deadline_unix':time.time()+1800};write(out/'intent.json',meta)
    def budget():
        need(time.time()<meta['deadline_unix'],'wall budget');need(free_memory()>=2*GIB,'RAM reserve')
    remaining=math.floor(meta['deadline_unix']-time.time());need(0<remaining<=1800,'expired run')
    def alarm(*unused):raise TimeoutError('wall budget')
    signal.signal(signal.SIGALRM,alarm);signal.alarm(remaining)
    import torch
    from torch import nn
    from safetensors.torch import load_file,save_file
    from transformers import AutoModelForCausalLM, AutoTokenizer
    torch.set_num_threads(1);torch.manual_seed(246);torch.use_deterministic_algorithms(True)
    tok=AutoTokenizer.from_pretrained(str(a.snapshot),local_files_only=True,trust_remote_code=False)
    batches={};rejected=[]
    for split,rows in data.items():
        batches[split]=[]
        for r in rows:
            try:batches[split].append(encode(tok,r))
            except ValueError as e:rejected.append([split,r['language'],r['target']['intent'],str(e)])
    write(out/'length-rejections.json',rejected);need(not rejected,'input rejected; stop, no silent exclusion')
    train=batches['train'];val=batches['validation']
    def source():
        budget()
        m=AutoModelForCausalLM.from_pretrained(str(a.snapshot),local_files_only=True,trust_remote_code=False,use_safetensors=True,
                    torch_dtype=torch.float32,attn_implementation='eager').cpu().eval()
        need(m.config.model_type=='qwen3' and len(m.model.layers)==36,'wrong architecture')
        for p in m.parameters():p.requires_grad_(False)
        return m
    m=source()
    def sig(named):
        h=hashlib.sha256()
        for k,v in sorted(named):
            t=v.detach().contiguous().numpy()
            h.update(canon([k,str(t.dtype),list(t.shape)]).encode());h.update(memoryview(t).cast('B'))
        return h.hexdigest()
    def freeze_sig():return sig((n.replace('.core.', '.'),p) for n,p in m.named_parameters() if not p.requires_grad)
    def eval_val(tag):
        m.eval();rows=[]
        with torch.inference_mode():
            for ident,x,y,n in val:
                budget();tick=time.monotonic();write(out/'last-case.json',{'phase':tag,'id':ident});xx=torch.tensor([x]);pr=xx[:,:n]
                r=m(input_ids=xx,labels=torch.tensor([y]),use_cache=False);loss=float(r.loss);del r
                need(math.isfinite(loss),'invalid validation CE')
                generated=m.generate(pr,attention_mask=torch.ones_like(pr),do_sample=False,num_beams=1,max_new_tokens=96,pad_token_id=tok.eos_token_id,eos_token_id=tok.eos_token_id,use_cache=True)[0,n:].tolist()
                text=tok.decode(generated,skip_special_tokens=True)
                need(generated and text.strip(),'missing comparable baseline/output: '+ident)
                rows.append({'id':ident,'loss':loss,'prompt_tokens':n,'answer_tokens':len(x)-n,'generated_ids':generated,'tokens':len(generated),
                             'output':text,'json_shape_ok':decode_shape(text),'stop':'eos' if generated[-1]==tok.eos_token_id else 'limit','seconds':time.monotonic()-tick})
                write(out/(tag+'-partial.json'),rows)
        write(out/(tag+'.json'),rows);return rows
    def stable(rows):return [{k:v for k,v in r.items() if k!='seconds'} for r in rows]
    # No optimizer is even created until genuine generations exist on ALL same-hash validation prompts.
    original=freeze_sig()
    if a.resume:old=json.loads((out/'baseline.json').read_bytes())
    baseline=eval_val('baseline-replay' if a.resume else 'baseline')
    if a.resume:need(stable(old)==stable(baseline),'baseline drift')
    class Layer(nn.Module):
        def __init__(self,core):
            super().__init__();self.core=core;self.enabled=True;self.drop=nn.Dropout(.05)
            self.A=nn.Parameter(torch.empty(8,core.in_features));nn.init.kaiming_uniform_(self.A,a=math.sqrt(5))
            self.B=nn.Parameter(torch.zeros(core.out_features,8))
        def forward(self,x):
            if not self.enabled:return self.core(x)
            return self.core(x)+2*nn.functional.linear(nn.functional.linear(self.drop(x),self.A),self.B)
    def install():
        layers=[]
        for layer in m.model.layers:
            for name in ('q_proj','v_proj'):
                core=getattr(layer.self_attn,name);need(isinstance(core,nn.Linear),'unsupported target');new=Layer(core)
                setattr(layer.self_attn,name,new);layers.append(new)
        params={k:v for k,v in m.named_parameters() if v.requires_grad}
        need(len(params)==144 and all(k.endswith(('.self_attn.q_proj.A','.self_attn.q_proj.B','.self_attn.v_proj.A','.self_attn.v_proj.B')) for k in params),'trainable scope')
        return layers,params
    def probe():
        m.eval()
        with torch.inference_mode():
            _,x,_,n=val[0];return m(input_ids=torch.tensor([x[:n]]),use_cache=False).logits[0,-1,:].detach().clone()
    base_logits=probe();layers,params=install();initial=sig(params.items())
    need(torch.equal(probe(),base_logits) and freeze_sig()==original,'zero adapter mismatch')
    total=math.ceil(len(train)/8)
    def optim():
        opt=torch.optim.AdamW(params.values(),lr=.0001,weight_decay=0)
        return opt,torch.optim.lr_scheduler.LambdaLR(opt,lambda i:max(0,1-i/total))
    opt,sch=optim();curve=[];step=0
    def restore():
        nonlocal step,opt,sch,curve
        ptr=json.loads((out/'resume.json').read_bytes());h=ptr['sha256'];need(len(h)==64 and all(c in '0123456789abcdef' for c in h),'invalid pointer')
        f=out/(h+'.pt');need(not f.is_symlink() and f.is_file() and f.stat().st_size<256*1024**2 and hashed(f)==h,'checkpoint hash')
        st=torch.load(f,map_location='cpu',weights_only=True)
        need(st['bind']==req and st['base']==original and set(st['adapter'])==set(params),'checkpoint identity')
        step=st['step'];need(type(step) is int and 1<=step<=total and st['next']==min(step*8,len(train)) and len(st['curve'])==step,'position')
        with torch.no_grad():
            for k,p in params.items():
                t=st['adapter'][k];need(t.shape==p.shape and t.dtype==p.dtype and torch.isfinite(t).all(),'checkpoint tensor');p.copy_(t)
        opt,sch=optim();opt.load_state_dict(st['optimizer']);sch.load_state_dict(st['scheduler'])
        need(sch.last_epoch==step and all(int(opt.state[v]['step'])==step for v in params.values()),'optimizer/scheduler position')
        torch.set_rng_state(st['rng']);curve=st['curve']
    if a.resume:restore()
    while step<total:
        budget();m.train();opt.zero_grad(set_to_none=True);rows=[];block=train[8*step:8*step+8]
        for ident,x,y,n in block:
            budget();tick=time.monotonic()
            loss=m(input_ids=torch.tensor([x]),labels=torch.tensor([y]),use_cache=False).loss
            need(torch.isfinite(loss),'nonfinite training loss');(loss/len(block)).backward()
            rows.append([ident,float(loss.detach()),n,len(x)-n,time.monotonic()-tick]);del loss
        need(all(v.grad is not None and torch.isfinite(v.grad).all() for v in params.values()) and all(p.grad is None for p in m.parameters() if not p.requires_grad),'gradient isolation')
        norm=float(nn.utils.clip_grad_norm_(list(params.values()),1.,error_if_nonfinite=True));need(norm>0,'zero gradient')
        opt.step();sch.step();step+=1;curve.append({'step':step,'gradient_preclip':norm,'lr_next':sch.get_last_lr()[0],'rows':rows})
        tmp=out/'pending.pt';torch.save(dict(bind=req,base=original,step=step,next=min(8*step,len(train)),curve=curve,
                                   adapter={k:v.detach() for k,v in params.items()},optimizer=opt.state_dict(),scheduler=sch.state_dict(),rng=torch.get_rng_state()),tmp)
        need(tmp.stat().st_size<256*1024**2,'checkpoint cap');h=hashed(tmp);tmp.replace(out/(h+'.pt'));write(out/'resume.json',{'sha256':h})
        if step==2:
            before=sig(params.items())
            with torch.no_grad():next(iter(params.values())).zero_()
            need(before!=sig(params.items()),'restore control failed to perturb');restore();need(before==sig(params.items()),'checkpoint round trip')
    changed=sig(params.items());need(changed!=initial and freeze_sig()==original,'adapter/base identity')
    adapted_logits=probe();delta=float((adapted_logits-base_logits).abs().max());need(math.isfinite(delta) and delta>0,'no logit change')
    adapted=eval_val('adapted')
    for layer in layers:layer.enabled=False
    need(torch.equal(probe(),base_logits),'disabled logits changed');off=eval_val('disabled')
    need(stable(off)==stable(baseline),'disabled outputs changed')
    dst=out/'adapter.safetensors';save_file({k:v.detach().contiguous() for k,v in params.items()},str(dst))
    # Drop old 4B parameters before creating a clean original network.
    del m,layers,params,opt,sch,layer;gc.collect()
    m=source();need(freeze_sig()==original,'fresh original differs');layers,params=install()
    sd=load_file(str(dst));need(set(sd)==set(params) and sig(sd.items())==changed,'export differs')
    with torch.no_grad():
        for k,p in params.items():p.copy_(sd[k])
    need(torch.equal(probe(),adapted_logits),'reload logits differ')
    fresh=eval_val('reloaded');need(stable(fresh)==stable(adapted),'reload validation differs')
    write(out/'complete.json',dict(bind=req,source=REV,profile='cpu-fp32',train_rows=len(train),validation_rows=len(val),steps=step,
        curve=curve,base=original,adapter_sha256=hashed(dst),logit_delta=delta,elapsed_this_invocation=time.monotonic()-start,
        elapsed_all=time.time()-meta['started_unix'],peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        receipts={p:hashed(out/(p+'.json')) for p in ['baseline','adapted','disabled','reloaded']},
        actor='pretrained-local-lab',game_actions=0,usd=0))
