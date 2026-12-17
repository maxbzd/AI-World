"""Compare adapter's ids with pinned Transformers AutoTokenizer on same verified bytes."""
import argparse,json,time
from pathlib import Path
from profiles import profiles,runtime
from engine import Native,visible,FREE,STRUCT
from run import cases
def probe(inputs,root,arch):
    import transformers
    if transformers.__version__!=arch:raise ValueError('wrong environment')
    result=[]
    for p in profiles(inputs):
        if runtime(p)[1]!=arch:continue
        native=Native(p,root)
        from transformers import AutoTokenizer
        d=Path(root)/p['revision']
        hf=AutoTokenizer.from_pretrained(d,local_files_only=True,trust_remote_code=False)
        for r in cases():
            for mode in ('free','structured'):
                ids,_=native.render(r,mode)
                msgs=[{'role':'system','content':FREE if mode=='free' else STRUCT},{'role':'user','content':visible(r)}]
                ref=hf.apply_chat_template(msgs,tokenize=True,add_generation_prompt=True,enable_thinking=False,return_dict=False)
                if ref!=ids:raise ValueError('id mismatch '+p['repo']+' '+r['case_id']+' '+mode)
        result.append({'repo':p['repo'],'revision':p['revision'],'auto_tokenizer':hf.__class__.__name__,'transformers':transformers.__version__,'matches':24})
    return result
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('inputs');ap.add_argument('root');ap.add_argument('arch');q=ap.parse_args();print(json.dumps(probe(q.inputs,q.root,q.arch)))
