"""Independent, base-pinned replay receipt reader. Exit 2 on a broken measurement. A product failure is information, not a harness crash."""
import argparse,json,hashlib,sys
from pathlib import Path
from oracle import encode
BASE='ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3'
CONTRACT='213b0c311d43d9e4e118c4194d90b493cf4de68e'
def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError('duplicate property: '+k)
        d[k]=v
    return d
def load(s):
    def reject(v):raise ValueError(v)
    return json.loads(s,object_pairs_hook=unique,parse_constant=reject)
def check(v,why):
    if not v:raise ValueError(why)
def check_receipts(rows):
    check(len(rows)==2 and {r['language'] for r in rows}=={'ru','uk'},'bilingual receipts required')
    for r in rows:
        for k in ['original_save_unchanged','bystanders_unchanged_after_edit_and_restart','unchanged_until_preview_and_cancel','persisted','minor_age_15_incompatible_job_rejected','minor_no_job_preview_cancelled']:
            check(r[k] is True,k)
        ru=r['language']=='ru';name='Вера Липова' if ru else 'Віра Липова';job='Архивистка звуков' if ru else 'Архівістка звуків'
        check(r['bystander_count']==5 and r['target_id']==6,'scope')
        check(r['created']['name']==name and r['created']['age']==35 and r['created']['profession']==job,'incorrect saved fields')
        check(r['bad_transcript']['pipeline_ok'] is False and r['clean_slot_check']['pipeline_ok'] is True,'red/green transcript')
        check(set(r['protected_fields'])=={'age','body','id','name','portrait','traits'} and all(v is True for v in r['protected_fields'].values()),'protected drift')
        diff=r['field_diff'];check(set(diff)=={'work.profession','work.wage_uah','work.profession_title','work.occupation','diary','timeline','facts','life.god_touches'},'unexpected target data')
        check(diff['work.profession']=={'before':job,'after':'teacher'} and diff['work.wage_uah']=={'before':3400,'after':12000},'wrong target edit')
        check(r['money']['expected_kopeks']==1337 and (r['money']['actual_kopeks'],r['money']['events'],r['money']['pass'])==(2674,2,False),'base no longer reproduces repeat defect or measurement corrupted')
        check(len(r['voice_ingress'])==3 and all(v['real_asr'] is False and v['language']==r['language'] for v in r['voice_ingress']),'wrong input provenance')
        arms=r['clock'];check(set(arms)=={'job','control','cash_repeat'},'missing fork')
        for arm,b in arms.items():
            a,z=b['at_edit'],b['after_31_days']
            check(a['day']=='2019-01-01' and z['day']=='2019-02-01','wrong horizon')
            check(a['cash_minor']==12800000+(2674 if arm=='cash_repeat' else 0),'initial funds')
            check(a['profession']==('teacher' if arm=='job' else job),'wrong initial role')
        # Report earnings; do not gate final wages, stochastic job retention, or prose.
def manifest(root):
    m=load((root/'manifest.json').read_text());files=[f for f in root.iterdir() if f.is_file() and f.name!='manifest.json']
    real={f.name:(f.stat().st_size,hashlib.sha256(f.read_bytes()).hexdigest()) for f in files}
    indexed={r['path']:(r['bytes'],r['sha256']) for r in m['files']}
    check(len(m['files'])==len(indexed) and real==indexed,'manifest file/size/digest mismatch')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('receipt',type=Path);p.add_argument('--manifest',type=Path);p.add_argument('--corrupt',action='store_true');a=p.parse_args()
    try:
        rows=[load(l) for l in a.receipt.read_text().splitlines()]
        if a.corrupt:rows[1]['bystanders_unchanged_after_edit_and_restart']=False
        if a.manifest:manifest(a.manifest)
        check_receipts(rows)
    except (ValueError,KeyError,TypeError,OSError) as e:print(str(e),file=sys.stderr);sys.exit(2)
    print('PASS measurement: two language probes; product money retry FAIL 0/2; author and ASR synthetic')

