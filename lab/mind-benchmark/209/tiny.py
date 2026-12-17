"""No remote calls, no pre-trained bytes: test native text-only generation and reload."""
import argparse,json,os,tempfile,time
from pathlib import Path
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',TOKENIZERS_PARALLELISM='false')
def probe(arch,override=None):
    import torch,transformers as tr
    from profiles import CLASS
    cls,version=CLASS[arch]
    if override and (arch,override)!=('qwen3','5.8.1'):raise ValueError('unsupported fixture environment')
    version=override or version
    if tr.__version__!=version:raise ValueError('wrong transformers version')
    torch.set_num_threads(1);torch.manual_seed(209)
    tc=dict(vocab_size=128,hidden_size=32,intermediate_size=64,num_hidden_layers=1,num_attention_heads=2,num_key_value_heads=1,head_dim=16,max_position_embeddings=128,eos_token_id=2,pad_token_id=0)
    if arch=='qwen3':cfg=tr.Qwen3Config(**tc)
    else:
        tc.update(num_hidden_layers=2,linear_num_key_heads=1,linear_num_value_heads=2,linear_key_head_dim=16,linear_value_head_dim=16,linear_conv_kernel_dim=4,layer_types=['linear_attention','full_attention'],rope_parameters=dict(rope_type='default',rope_theta=10000.,mrope_section=[2,2,4],mrope_interleaved=True))
        cfg=tr.Qwen3_5Config(text_config=tc,vision_config=dict(depth=1,hidden_size=16,num_heads=2,intermediate_size=32,out_hidden_size=32,deepstack_visual_indexes=[]),image_token_id=124,video_token_id=125,vision_start_token_id=126,vision_end_token_id=127)
    model=getattr(tr,cls)(cfg).eval();ids=torch.tensor([[8,11,12,14]])
    def forward(m):
        with torch.inference_mode():return m.generate(input_ids=ids,attention_mask=torch.ones_like(ids),max_new_tokens=3,do_sample=False,eos_token_id=2,pad_token_id=0).tolist()[0]
    out=forward(model)
    class End(tr.LogitsProcessor):
        def __call__(self,ids,scores):
            scores.fill_(-float('inf'));scores[:,2]=0;return scores
    with torch.inference_mode():
        boundary=model.generate(input_ids=ids,attention_mask=torch.ones_like(ids),max_new_tokens=3,eos_token_id=2,pad_token_id=0,do_sample=False,logits_processor=[End()])[0,len(ids[0]):].tolist()
    if boundary!=[2]:raise ValueError('forced stop ignored')
    with tempfile.TemporaryDirectory() as d:
        model.save_pretrained(d,safe_serialization=True)
        start=time.perf_counter();fresh=getattr(tr,cls).from_pretrained(d,local_files_only=True,trust_remote_code=False,use_safetensors=True).eval();load=(time.perf_counter()-start)*1000
        start=time.perf_counter();new=forward(fresh);cold=(time.perf_counter()-start)*1000
        start=time.perf_counter();warm=forward(fresh);repeat=(time.perf_counter()-start)*1000
    if not out==new==warm or out[:4]!=ids[0].tolist() or len(out)<=4:raise ValueError('prefix or clean reload mismatch')
    return dict(actor='fixture',architecture=arch,model_class=cls,model='random_tiny_not_candidate',torch=torch.__version__,transformers=tr.__version__,dtype=str(next(model.parameters()).dtype),parameters=sum(p.numel() for p in model.parameters()),generated_ids=out[4:],load_ms=load,cold_ms=cold,warm_ms=repeat,clean_reload_equal=True,controlled_eos_tokens=boundary)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('arch',choices=('qwen3','qwen3_5'));ap.add_argument('--version');a=ap.parse_args();print(json.dumps(probe(a.arch,a.version)))
