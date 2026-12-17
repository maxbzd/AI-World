"""214: exact synthetic outcomes. Unknown input is not evidence."""
import hashlib,json
def encode(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def delta(a,b,p=''):
    if isinstance(a,dict) and isinstance(b,dict):
        out={}
        for k in sorted(a.keys()|b.keys()):
            if not isinstance(k,str) or not k or '.' in k:raise ValueError('ambiguous dotted path')
            q=p+'.'+k if p else k
            if k not in a:out[q]={'added':b[k]}
            elif k not in b:out[q]={'removed':a[k]}
            else:out.update(delta(a[k],b[k],q))
        return out
    if encode(a)==encode(b):return {}
    return {p:{'before':a,'after':b}}
def roster(rows):
    out={}
    for x in rows:
        k=x['id']
        if type(k)!=int or k<=0 or k in out:raise ValueError('invalid/duplicate resident')
        out[k]=x
    return out
def verdict(before,after,target,expected,permitted=()):
    x,y=roster(before),roster(after)
    if target not in x or x.keys()!=y.keys():raise ValueError('roster changed')
    edits=delta(x[target],y[target])
    others=[k for k in sorted(x) if k!=target and delta(x[k],y[k])]
    ok=not others and all(k in edits and edits[k].get('after')==v and type(edits[k].get('after')) is type(v) for k,v in expected.items()) and not(set(edits)-set(expected)-set(permitted))
    return dict(pass_exact=ok,foreign_changed=others,actual_diff=edits)
def voice(expected,received,required,changes,want,unchanged):
    # ASR fixture transport and semantic interpretation are scored separately.
    result={'literal_transcript_match':received==expected,'missing_facts':[k for k in required if k.casefold() not in received.casefold()],'semantic_fields_ok':encode(changes)==encode(want),'foreign_unchanged':unchanged}
    result['pipeline_ok']=result['literal_transcript_match'] and not result['missing_facts'] and result['semantic_fields_ok'] and unchanged
    return result
