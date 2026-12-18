"""Verify paired arithmetic controls + immutable evidence from the diagnostic-only contract, not a live market."""
import argparse, csv, hashlib, json, subprocess as sp
from pathlib import Path
def need(cond,msg):
    if not cond:raise ValueError(msg)
def neg(call,msg):
    try: call()
    except ValueError as e:
        need(str(e)==msg,'wrong rejection: '+str(e));return str(e)
    raise ValueError('negative control escaped')
def pool(r):
    need(sum(r[3:6])==r[2],'dividend sum differs')
    need(r[3:6]==r[6:9],'dividend owners differ')
def div(path):
    rows=list(csv.reader(path.read_text().splitlines())); need(rows[0]==['seed','profit','pool','id1','id2','owner3','exp1','exp2','exp3'],'headers')
    rr=[list(map(int,r)) for r in rows[1:]];need([r[0] for r in rr]==list(range(247000,247128)),'seed coverage')
    corrected=[[r[0],r[1],r[2],*r[6:9],*r[6:9]] for r in rr]
    for r in corrected:pool(r)
    fault=corrected[0][:];fault[3]+=1
    return {'pairs':len(rr),'paying':sum(r[2]>0 for r in rr),'sum_mismatches':sum(sum(r[3:6])!=r[2] for r in rr),'owner_mismatches':sum(r[3:6]!=r[6:9] for r in rr),'first_mismatch':next((r for r in rr if r[3:6]!=r[6:9]),None),'mutant':neg(lambda:pool(fault),'dividend sum differs'),'csv_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
def market(x):
    deltas=[q-p for p,q in zip(x['before'],x['paid'],strict=True)]
    need(len(deltas)==3 and sum(deltas)==0 and deltas[0]<0 and 0<deltas[2]<-deltas[0] and deltas[1]>0,'contract money conservation')
    need(x['after']==x['before'],'refund did not reverse all legs')
    need(x['order']<x['payment']<x['refund'] and x['payment_rows']==[x['payment'],x['refund']] and x['replayed_refund']==x['refund'],'receipt lineage')
    return deltas
def main():
    p=argparse.ArgumentParser();p.add_argument('gitroot',type=Path);p.add_argument('base_csv',type=Path);p.add_argument('candidate_csv',type=Path);a=p.parse_args()
    sha='b6d538e362786b87fa40cefd6401c86f43a8c30d'
    raw=sp.check_output(['git','-C',a.gitroot,'show',sha+':lab/mind-first-run/240/evidence.json']);market_rows=json.loads(raw)['market'];rr=[]
    for x in market_rows:
        deltas=market(x);bad={**x,'after':x['after'][:]};bad['after'][1]-=1
        rr.append({'seed':x['seed'],'three_legs':deltas,'recorded_payment':x['payment'],'recorded_refund':x['refund'],'mutant':neg(lambda:market(bad),'refund did not reverse all legs')})
    base=div(a.base_csv);fix=div(a.candidate_csv);need(base['sum_mismatches']>0 and fix['owner_mismatches']==0 and fix['sum_mismatches']==0,'differential dividend control')
    print(json.dumps({'dividends':{'base':base,'candidate':fix},'market':{'level':'recount of published author fixture only; not run/integrated in candidate','source':sha,'sha256':hashlib.sha256(raw).hexdigest(),'rows':rr}},indent=2,sort_keys=True))
if __name__=='__main__':main()
