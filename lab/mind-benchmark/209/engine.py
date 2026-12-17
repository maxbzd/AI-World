"""Offline, native templates + bounded CPU inference. Text is never executed."""
import hashlib,json,os,shutil,tempfile,time,traceback
from pathlib import Path
from profiles import CLASS,runtime,verify_dir,files,sha
FREE='Answer the resident in their language. Use any natural wording; do not claim an action has happened.'
STRUCT='Respond with exactly one JSON object: intent, first_step, rationale (three nonempty public strings), abstain (boolean). Describe a next step, not an executed action.'
def canonical(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False)
def visible(row):
    view={k:row[k] for k in ('observation','allowed_tools')}
    if not isinstance(view['observation'],str) or not view['observation'].strip() or type(view['allowed_tools'])!=list or not all(type(s)==str and s.strip() for s in view['allowed_tools']):raise ValueError('invalid visible input')
    return canonical(view)
class Native:
    def __init__(self,p,root):
        from tokenizers import Tokenizer
        from jinja2.sandbox import ImmutableSandboxedEnvironment
        from importlib.metadata import version
        if version('tokenizers')!='0.22.2' or version('jinja2')!='3.1.6':raise ValueError('tokenizer runtime pin')
        d=verify_dir(p,root);self.p=p
        tok=json.loads((d/'tokenizer_config.json').read_text())
        src=((d/'chat_template.jinja').read_text() if (d/'chat_template.jinja').is_file() and any(f['path']=='chat_template.jinja' for f in files(p)) else tok['chat_template'])
        self.t=Tokenizer.from_file(str(d/'tokenizer.json'))
        self.t.no_truncation();self.t.no_padding()
        env=ImmutableSandboxedEnvironment(trim_blocks=True,lstrip_blocks=True)
        def fail(s):raise ValueError(s)
        env.globals['raise_exception']=fail
        self.j=env.from_string(src);self.template_sha=sha(src.encode())
        self.special={x.content for x in self.t.get_added_tokens_decoder().values() if x.special}
        self.end=self.t.token_to_id('<|im_end|>');self.start=self.t.token_to_id('<|im_start|>')
        if self.start is None or self.end is None or self.end==self.start:raise ValueError('role tokens')
        cfg=json.loads((d/'config.json').read_text())
        gc=json.loads((d/'generation_config.json').read_text()) if any(f['path']=='generation_config.json' for f in files(p)) else {}
        eos=gc.get('eos_token_id',cfg.get('eos_token_id',cfg.get('text_config',{}).get('eos_token_id')))
        self.stops=[eos] if isinstance(eos,int) else eos
        if not self.stops or any(type(i)!=int or i<0 or self.t.id_to_token(i) is None for i in self.stops):raise ValueError('unknown model eos')
        if tok['eos_token']!='<|im_end|>':raise ValueError('tokenizer EOS not turn boundary')
        self.stops=list(dict.fromkeys([self.end,*self.stops]))
    def render(self,row,mode,context=2048):
        if mode not in ('free','structured'):raise ValueError('output mode')
        user=visible(row)
        if any(s in user for s in self.special) or '<think>' in user or '</think>' in user:raise ValueError('special token in public input')
        msgs=[{'role':'system','content':STRUCT if mode=='structured' else FREE},{'role':'user','content':user}]
        def fmt(**kw):return self.j.render(messages=msgs,tools=None,add_generation_prompt=True,**kw)
        prompt=fmt(enable_thinking=False); default=fmt()
        guard='<|im_start|>user\n'+user+'<|im_end|>'
        if prompt.count(guard)!=1 or prompt.count('<|im_start|>assistant\n')!=1 or prompt.count('<|im_start|>system\n')!=1:raise ValueError('role framing or payload changed')
        if prompt.endswith('<think>\n\n</think>\n\n') and default!=prompt:reason='disabled_by_template_switch'
        elif prompt.endswith('<|im_start|>assistant\n') and prompt==default:reason='no_template_switch_effect'
        else:raise ValueError('unknown reasoning prefix')
        ids=self.t.encode(prompt,add_special_tokens=False).ids
        if self.t.decode(ids,skip_special_tokens=False)!=prompt or ids.count(self.start)!=3 or ids.count(self.end)!=2:raise ValueError('token roundtrip or delimiters')
        if len(ids)+96>context:raise ValueError('context budget: no implicit truncation')
        return ids,{'input_sha256':sha(user.encode()),'prompt_sha256':sha(prompt.encode()),'token_ids_sha256':sha(canonical(ids).encode()),'template_sha256':self.template_sha,'tokens':len(ids),'role_open_id':self.start,'turn_stop_ids':self.stops,'reasoning_template':reason,'model_reasoning_behavior_verified':False}
def public_text(text):
    # No intermediate reasoning is persisted. On ambiguity withhold the whole output.
    if any(mark in text for mark in ('<think','</think','<|','</analysis','<analysis')):raise ValueError('reasoning or special marker: output withheld')
    return text
def parse(text):
    def pairs(kv):
        d=dict(kv)
        if len(d)!=len(kv):raise ValueError('duplicate key')
        return d
    x=json.loads(public_text(text),object_pairs_hook=pairs)
    if not isinstance(x,dict) or set(x)!={'intent','first_step','rationale','abstain'} or type(x['abstain'])!=bool or not all(type(x[k])==str and x[k].strip() and len(x[k])<=2000 for k in ('intent','first_step','rationale')):raise ValueError('resident contract')
    return x
def guarded_view(p,root,tmp):
    # Only manifest-bound bytes can reach from_pretrained; ignore ancillary adapters,
    # unrelated code and pickle. Copies into private stage are rehashed after copying.
    d=verify_dir(p,root,weights=True);target=Path(tmp)/p['revision'];target.mkdir()
    for f in files(p,True):
        src=d/f['path'];dst=target/f['path']
        try:os.link(src,dst)
        except OSError:shutil.copyfile(src,dst)
    verify_dir(p,tmp,weights=True)
    cfg=json.loads((target/'config.json').read_text())
    if cfg.get('model_type')!=p['model_type'] or cfg.get('architectures')!=[CLASS[p['model_type']][0]]:raise ValueError('architecture mismatch')
    return target
def worker(pipe,p,root):
    try:
        os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',TOKENIZERS_PARALLELISM='false')
        from importlib.metadata import version
        cls,v=runtime(p)
        if version('transformers')!=v or version('torch').split('+')[0]!='2.6.0':raise ValueError('runtime version mismatch')
        import torch,transformers
        torch.set_num_threads(1);torch.manual_seed(209)
        with tempfile.TemporaryDirectory(prefix='b209-') as tmp:
            d=guarded_view(p,root,tmp)
            model=getattr(transformers,cls).from_pretrained(d,local_files_only=True,trust_remote_code=False,use_safetensors=True,dtype=torch.bfloat16).eval()
            native=Native(p,root)
            pipe.send(('ready',None))
            while True:
                ids=pipe.recv()
                if ids is None:return
                source=torch.tensor([ids],dtype=torch.long)
                with torch.inference_mode():
                    out=model.generate(input_ids=source,attention_mask=torch.ones_like(source),max_new_tokens=96,do_sample=False,eos_token_id=native.stops,pad_token_id=native.end)
                new=out[0,len(ids):].tolist();eos=bool(new and new[-1] in native.stops)
                if eos:new.pop()
                s=native.t.decode(new,skip_special_tokens=False)
                try:s=public_text(s)
                except ValueError:pipe.send(('invalid',None));continue
                pipe.send(('stopped' if eos else 'length_limit',s))
    except (EOFError,BrokenPipeError):pass
    except Exception as ex:
        try:pipe.send(('error',type(ex).__name__))
        except (BrokenPipeError,OSError):pass
    finally:pipe.close()
class Session:
    def __init__(self,p,root,deadline=60,target=worker):
        import multiprocessing as mp
        ctx=mp.get_context('spawn');self.conn,child=ctx.Pipe()
        self.proc=ctx.Process(target=target,args=(child,p,root));self.proc.start();child.close()
        tag,msg=self.receive(deadline)
        if tag!='ready':self.close();raise RuntimeError('load: '+str(tag))
    def receive(self,sec):
        if self.conn.poll(sec):
            try:return self.conn.recv()
            except EOFError:return 'error','worker_exit'
        self.close();return 'timeout',None
    def generate(self,ids,timeout):
        if not self.proc.is_alive():return 'error','worker_exit'
        try:self.conn.send(ids)
        except (EOFError,BrokenPipeError):return 'error','worker_exit'
        return self.receive(timeout)
    def close(self):
        if self.proc.is_alive():self.proc.terminate();self.proc.join(1)
        if self.proc.is_alive():self.proc.kill();self.proc.join()
        self.conn.close()
