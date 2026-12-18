"""Offline compatibility probe: official tokenizer files only. No model weights or network."""
import argparse
import os
from pathlib import Path
from contract import HERE, canon, encode, filehash, loadjson, need, regular, strict

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tokenizers",required=True,type=Path,help="curated tokenizer-only roots named 0.5B, 1.5B, 4B")
    p.add_argument("--data",required=True,type=Path,help="verified exported train + development files")
    p.add_argument("--per-split",type=int,default=32)
    args=p.parse_args();need(1<=args.per_split<=10000,"row limit")
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",TOKENIZERS_PARALLELISM="false")
    from transformers import AutoTokenizer
    rows=[]
    for split in ("train", "validation"):
        with (args.data/(split+".jsonl")).open("rb") as fp:
            for i,line in enumerate(fp):
                if i==args.per_split:break
                r=strict(line);need(r["split"]==split,"split");rows.append(r)
    for name,profile in loadjson(HERE/"profiles.json").items():
        d=args.tokenizers/name;need(set(p.name for p in d.iterdir())=={"tokenizer.json","tokenizer_config.json"}, "tokenizer allowlist")
        for f in d.iterdir():
            meta=profile["files"][f.name];regular(f,meta["size"])
            need(f.stat().st_size==meta["size"] and filehash(f,meta["algorithm"])==meta["digest"],"tokenizer pin")
        tok=AutoTokenizer.from_pretrained(str(d),local_files_only=True,trust_remote_code=False)
        sizes=[];scored=[]
        for row in rows:
            x,y=encode(tok,row);n=next(i for i,v in enumerate(y) if v!=-100)
            need(all(v==-100 for v in y[:n]) and y[n:]==x[n:] and y[-1]==tok.eos_token_id,"mask")
            need(tok.decode(x[n:-1],skip_special_tokens=False,clean_up_tokenization_spaces=False)==canon(row["target"]),"answer roundtrip")
            sizes.append(len(x));scored.append(len(x)-n)
        print(canon({"size":name,"rows":len(rows),"sequence_min":min(sizes),"sequence_max":max(sizes),
                    "answer_min":min(scored),"answer_max":max(scored),"weights_loaded":False}))
if __name__=="__main__":main()
