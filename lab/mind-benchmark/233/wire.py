"""Validate the plan/attempt subset of #211 v2.0.0 used by #209.

This offline join has no worlds, score keys or fallbacks. It accepts only the
selection lane (zero spending, no completed candidate generation), so a
schema-valid row alone is not sufficient. Candidate/replay bind public cases.
"""
import json
import math
import re

from assemble import need

STATUS={'ok','abstained','timeout','invalid','error','blocked'}
ACTOR={'fixture','rules','replay','real_model','human'}
ENVIRONMENT={'lab','core','desktop','remote'}
KEY=('run_id','case_id','method_id','repeat')
SHARED=set(KEY)|{'seed','actor','environment','adapter_sha256'}
PLAN=SHARED|{'world_id','budget_id','revision'}
OBSERVATION={'case_id','family_id','variant','language','split','world_ref','observation','allowed_tools'}
ATTEMPT=SHARED|{'attempt_id','model_revision','status','raw_output','output','latency_ms','fallback_for','event_refs','cost'}
ANSWER={'intent','first_step','rationale','abstain'}
PROPOSAL={'goals','resources','steps','prerequisites','permissions','success','stop'}

def object_fields(x, required, where, optional=()):
    need(type(x) is dict and required<=x.keys()<=required|set(optional),f'{where}: fields')

def string(x, limit, where):
    need(type(x) is str and 0<len(x)<=limit and not x.isspace()
        and not any(0xd800<=ord(c)<=0xdfff for c in x),f'{where}: text')

def nonnegative_int(x, where):
    need(type(x) is int and x>=0,f'{where}: nonnegative integer')

def enum(x, members, where):
    need(type(x) is str and x in members,f'{where}: enum')

def string_list(x, where, minimum=0):
    need(type(x) is list and minimum<=len(x)<=5000,f'{where}: list')
    for v in x:string(v,2000,where)

def shared(row):
    for f in KEY[:-1]:string(row[f],256,f)
    for f in ('repeat','seed'):nonnegative_int(row[f],f)
    enum(row['actor'],ACTOR,'actor')
    enum(row['environment'],ENVIRONMENT,'environment')
    h=row['adapter_sha256']
    need(h is None or (type(h) is str and re.fullmatch('[0-9a-f]{64}',h) is not None),'adapter_sha256: digest')

def plan(row):
    object_fields(row,PLAN,'plan')
    shared(row)
    for f in ('world_id','budget_id','revision'):string(row[f],256,f)

def observation(row):
    object_fields(row,OBSERVATION,'public observation')
    for f in ('case_id','family_id','variant','world_ref'):string(row[f],256,f)
    enum(row['language'],{'ru','uk'},'language')
    enum(row['split'],{'dev','smoke','open','legacy'},'split')
    string(row['observation'],16384,'observation')
    string_list(row['allowed_tools'],'allowed_tools')

def answer(out, where):
    object_fields(out,ANSWER,where,('proposal',))
    for f in ('intent','first_step','rationale'):string(out[f],2000,where+'.'+f)
    need(type(out['abstain']) is bool,where+'.abstain: boolean')
    if 'proposal' in out:
        p=out['proposal'];object_fields(p,PROPOSAL,where+'.proposal')
        for f,v in p.items():string_list(v,where+'.proposal.'+f,int(f in {'goals','steps','success','stop'}))

def decode(data):
    def unique(pairs):
        x=dict(pairs)
        need(len(x)==len(pairs),'duplicate JSON key')
        return x
    def finite(x):
        v=float(x)
        need(math.isfinite(v),'nonfinite JSON number')
        return v
    return json.loads(data,object_pairs_hook=unique,parse_float=finite,parse_constant=finite)

def attempt(row):
    object_fields(row,ATTEMPT,'attempt')
    shared(row)
    for f in ('attempt_id','model_revision'):string(row[f],256,f)
    enum(row['status'],STATUS,'status')
    value=row['latency_ms']
    need(type(value) in (int,float) and value>=0 and (type(value) is int or math.isfinite(value)),'latency_ms: nonnegative finite number')
    cost=row['cost'];object_fields(cost,{'minor','currency'},'cost')
    nonnegative_int(cost['minor'],'cost.minor')
    need(type(cost['currency']) is str and re.fullmatch('[A-Z]{3}',cost['currency']) is not None,'cost.currency: ISO code shape')
    if row['raw_output'] is not None:string(row['raw_output'],16384,'raw_output')
    if row['fallback_for'] is not None:string(row['fallback_for'],256,'fallback_for')
    string_list(row['event_refs'],'event_refs')
    st=row['status'];out=row['output'];raw=row['raw_output']
    if st in ('ok','abstained'):
        need(raw is not None and out is not None,'empty success')
        answer(out,'output')
        try:original=decode(raw)
        except (ValueError,RecursionError) as e:raise ValueError('raw_output: malformed JSON') from e
        answer(original,'raw_output')
        need(original==out,'raw_output/output mismatch')
        need(out['abstain']==(st=='abstained'),'abstention mismatch')
    else:
        need(out is None,'failed attempt with accepted output')
