"""Offline real LoRA exercise, tiny random Qwen3. No pretrained weights/quality claim."""
import argparse
import json
import pathlib
from train204 import Config, canon, dataset_from, digest, run

TARGET = dict(intent="отдых",first_step="сделать паузу",rationale="есть свободное время",abstain=False)
def fixture_files(folder):
    folder.mkdir(parents=True,exist_ok=True)
    rows=[]
    for n,text in enumerate(["Лена хочет передохнуть.","Олег устал после смены.","У Кати свободен вечер.","Марко завершив зміну."]):
        rows.append(dict(case_id=str(n),family_id=str(n),language="uk" if n==3 else "ru",
                         split="train" if n<2 else "validation",input=text,
                         constraints=["SCORER_ONLY_123"],rubric={"first_step":"пауза"}))
    files=dict(zip(("train.jsonl","validation.jsonl","train_targets.jsonl"),
                   (rows[:2],rows[2:],[dict(case_id=r["case_id"],output=TARGET) for r in rows[:2]])))
    hashes={}
    for name,items in files.items():
        b=b"".join(canon(x)+b"\n" for x in items)
        (folder/name).write_bytes(b); hashes[name]=digest(b)
    return hashes


class ByteTokenizer:
    eos_token_id=1
    def apply_chat_template(self,msg,**kwargs):
        assert len(msg)==2 and msg[0]["role"]=="system" and msg[1]["role"]=="user"
        assert kwargs==dict(tokenize=True,add_generation_prompt=True,enable_thinking=False)
        return [2]+self.encode(msg[0]["content"]+"\n"+msg[1]["content"],False)+[3]
    def encode(self,text,add_special_tokens=False):
        return [4+b for b in text.encode()]
    def decode(self,ids,skip_special_tokens=True):
        return bytes(int(x)-4 for x in ids if int(x)>=4).decode(errors="replace")


def factory():
    import torch
    from transformers import Qwen3Config,Qwen3ForCausalLM
    torch.manual_seed(204)
    model=Qwen3ForCausalLM(Qwen3Config(vocab_size=260,hidden_size=32,intermediate_size=64,
                           num_hidden_layers=1,num_attention_heads=4,num_key_value_heads=2,
                           head_dim=8,eos_token_id=1,pad_token_id=1,attention_dropout=0.))
    return model.eval(), ByteTokenizer()


def rule_fn(text):
    return dict(TARGET)


def score_fn(row, answer):
    return float(answer==TARGET)


def main():
    import torch
    torch.set_num_threads(1)
    p=argparse.ArgumentParser()
    p.add_argument("out",type=pathlib.Path); p.add_argument("--resume",action="store_true")
    p.add_argument("--pause-after",type=int)
    a=p.parse_args()
    root=a.out/"data"
    ds=dataset_from(root,"0"*40,fixture_files(root))
    report=run(factory,ds,a.out/"run",Config(fixture=True,steps=4,accum=2,max_new=8),
               rule_fn,score_fn,resume=a.resume,pause_after=a.pause_after)
    print(json.dumps({k:v for k,v in report.items() if k!="rows"},indent=2))
if __name__=="__main__": main()
