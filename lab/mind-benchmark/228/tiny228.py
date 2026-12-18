"""Instrumentation on tiny seeded CPU fixtures only. Never reinterpret invalid predictions."""
import hashlib,json,math,resource,sys,time
from pathlib import Path
def need(x,s):
    if not x:raise ValueError(s)
def h(x):return hashlib.sha256(x).hexdigest()
def load(d,snapshot,mode):
    sys.path.insert(0,str(d/'tiny'))
    import torch
    import cpu_fixture as f
    from transformers import AutoModelForCausalLM
    torch.set_num_threads(1)
    start=time.perf_counter()
    model=AutoModelForCausalLM.from_pretrained(snapshot,local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
    if mode=='qint8':
        model=torch.ao.quantization.quantize_dynamic(model,{torch.nn.Linear},dtype=torch.qint8)
        need(sum(isinstance(m,torch.ao.nn.quantized.dynamic.Linear) for m in model.modules())>=4,'quantization inactive')
    load_s=time.perf_counter()-start
    tok=f.ByteTokenizer()
    def infer(msg,limit):
        ids=tok.apply_chat_template(msg,tokenize=True,add_generation_prompt=True,enable_thinking=False)
        # Fixed, visible projection only for this random plumbing fixture (not a target tokenizer).
        original=len(ids);ids=ids[:64]+ids[-320:] if len(ids)>384 else ids
        x=torch.tensor([ids]);new=[];start=time.perf_counter()
        with torch.inference_mode():
            for _ in range(min(8,limit)):
                token=int(model(x,use_cache=False).logits[0,-1].argmax());new.append(token)
                if token==tok.eos_token_id:break
                x=torch.cat((x,torch.tensor([[token]])),dim=1)
        ms=(time.perf_counter()-start)*1000
        return dict(text=tok.decode(new),token_ids=new,source_tokens=original,used_tokens=len(ids),eos=new[-1]==tok.eos_token_id,ms=ms)
    return infer,load_s
def main(d,snap,mode,inputs,out):
    sys.path.insert(0,str(d/'host'))
    from local_weights import valid_reflection
    fn,t=load(d,snap,mode);msgs=json.loads(inputs.read_text());runs=[]
    for i in range(7):
        r=fn(msgs,8)
        try:valid_reflection(r['text']);ok=r['eos']
        except (ValueError,TypeError):ok=False
        runs.append(dict(r,game_valid=ok))
    ts=sorted(r['ms'] for r in runs[1:])
    j=dict(kind='random CPU miniature, repeated single observation',mode=mode,input_sha256=h(inputs.read_bytes()),loads=1,load_seconds=t,cold_ms=runs[0]['ms'],warm_n=6,p50_ms=ts[2],p95_ms=ts[5],throughput_tokens_s=sum(len(r['token_ids']) for r in runs[1:])/(sum(ts)/1000),max_process_rss_kib_linux=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,rejected_need_fallback=sum(not r['game_valid'] for r in runs)/7,runs=runs)
    out.write_text(json.dumps(j,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':
    if sys.argv[1]=='install':
        d,snap=map(Path,sys.argv[2:]);sys.path.insert(0,str(d/'tiny'));from cpu_fixture import factory
        model,_=factory();model.save_pretrained(snap,safe_serialization=True)
    elif sys.argv[1]=='one':
        d,snap,msg,out=map(Path,sys.argv[2:]);fn,t=load(d,snap,'fp32');r=fn(json.loads(msg.read_bytes()),8)
        out.write_text(json.dumps(dict(r,load_seconds=t)))
    else:main(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],Path(sys.argv[4]),Path(sys.argv[5]))
