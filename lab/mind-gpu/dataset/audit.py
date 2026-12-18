#!/usr/bin/env python3
"""Offline corpus/custodian checks. The custodian must use an environment inaccessible to the trainer."""
import argparse, collections, hashlib, itertools, json, re, sys, unicodedata
from pathlib import Path
from make import LANGS, SCHEMA, HERE, build, dump, sha, states, stories
def norm(t):
    return ' '.join(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',t).casefold(),re.UNICODE))
def pairs(path):
    with path.open('r',encoding='utf-8') as f:
        for n,line in enumerate(f,1):
            try:yield json.loads(line)
            except (json.JSONDecodeError,UnicodeError):raise ValueError('invalid JSONL at row '+str(n)) from None
def require(u,msg):
    if not u:raise ValueError(msg)
def audit(directory, report=False):
    man=json.loads((directory/'manifest.json').read_text()); lib=stories()
    dimensions=['family','source','template','world','translation','text']
    seen={d:{} for d in dimensions}; ids=set(); fingerprints=set()
    counts=collections.Counter(); choices=collections.Counter(); actions=set()
    targets=set(); cases={}; samples={}; source_counts=collections.Counter(); unique_choice=collections.defaultdict(set)
    for split in ['train','validation']:
        file=directory/(split+'.jsonl'); h=hashlib.sha256()
        with file.open('rb') as f:
            for block in iter(lambda:f.read(1<<20),b''):h.update(block)
        check=man['files'][file.name]; require(h.hexdigest()==check['sha256'],'split digest')
        count=0
        for row in pairs(file):
            count+=1
            require(type(row)==dict and set(row)=={'schema_version','case_id','family_id','scene_or_world_id','language','split','observation','target','provenance'},'row schema')
            require(row['split']==split and row['schema_version']==SCHEMA,'wrong split/schema')
            obs=row['observation'];p=row['provenance'];cid=row['case_id']; fam=row['family_id']; lang=row['language'];tg=p['translation_group']; target=row['target']
            require(isinstance(obs,str) and lang in LANGS and fam in lib and cid not in ids,'language/id/family')
            require(isinstance(target,dict) and set(target)=={'intent','first_step','rationale','abstain'} and type(target['abstain'])==bool and
                all(type(target[k]) is str and target[k].strip() and len(target[k])<=2000 for k in ['intent','first_step','rationale']),'target schema')
            require(cid==tg+'-'+lang and tg.startswith(fam+'-'),'linkage')
            ids.add(cid)
            vals=[fam,p['source_id'],p['causal_template'],row['scene_or_world_id'],tg,norm(obs)]
            for key,val in zip(dimensions,vals):
                require(seen[key].setdefault(val,split)==split,'cross-split overlap in '+key)
            t=sha(norm(obs).encode());require(t not in fingerprints,'duplicate observation');fingerprints.add(t)
            code=tg.split('-')[-1];require(re.fullmatch('[0-9]{5}',code) is not None,'state identity')
            state=tuple(map(int,code)); expected,outcome,selected=build(fam,lib[fam],state,LANGS.index(lang))
            require(row==expected,'row inconsistent with source / target')
            cases.setdefault(tg,set()).add(lang)
            counts[(split,lang)]+=1;choices[(split,outcome)]+=1;source_counts[(split,p['kind'])]+=1
            actions.add(target['first_step']);targets.add(dump(target));unique_choice[fam].add((outcome,selected))
            # Stable plan for reviewers: per-family (two full language pairs), and two per outcome.
            for group in [('family',fam),('outcome',outcome)]:
                if lang=='ru':
                    sam=samples.setdefault(group,[])
                    sam.append((sha(('GPU-AUDIT-FREEZE-01|'+tg).encode()),tg))
                    if len(sam)>2:sam.sort();sam.pop()
        require(count==check['rows'],'split count')
        expected_ids={fam+'-'+''.join(map(str,state)) for fam,(m,_) in lib.items() if
            ('train' if m in __import__('rules').TRAIN else 'validation')==split for state in states(fam,m)}
        require({k for k,v in seen['translation'].items() if v==split}==expected_ids,'missing/extraneous situations')
    require(all(v==set(LANGS) for v in cases.values()),'missing translation')
    r={'rows':{f'{s}:{l}':n for (s,l),n in sorted(counts.items())},'states_excluding_translations':len(cases),
       'dimensions':{d:len(vals) for d,vals in seen.items()},'outcomes_including_both_languages':{f'{s}:{k}':v for (s,k),v in sorted(choices.items())},
       'distinct_target_texts_including_translation':len(targets),'distinct_first_step_texts_including_translation':len(actions),
       'distinct_outcome_and_selected_route_masks_per_family':{f:len(v) for f,v in sorted(unique_choice.items())},
       'source_share_by_split':{f'{s}:{k}':v for (s,k),v in sorted(source_counts.items())},
       'review_pairs':{f'{a}:{b}':[x[1] for x in sorted(vals)] for (a,b),vals in sorted(samples.items())},
       'custodian_receipt':None,'independent_review':None,'engine_replays':0}
    return r
def cov_tokens(x):
    t=norm(x).split()
    return {tuple(t[i:i+5]) for i in range(len(t)-4)}
def fingerprints(x):
    # Low-frequency shared substrings first; exact verification is applied to every selected candidate.
    return {hashlib.blake2s(' '.join(g).encode(),digest_size=8).digest() for g in cov_tokens(x)}
def custodian(train,holdout):
    # Only local filesystem; print aggregate counts. Never output examples, scores, paths, labels or fingerprints.
    texts={}; indexed=collections.defaultdict(list); groups=set(); total=0
    for row in pairs(train):
        require(row.get('split')=='train','custodian requires train-only export')
        t=norm(row['observation']);gs=fingerprints(t)
        require(gs,'short train observation')
        if t not in texts:
            idx=len(texts);texts[t]=(idx,gs)
            for gram in gs:indexed[gram].append(idx)
        g=row.get('provenance',{}).get('translation_group')
        if g:groups.add(g)
    sets={i:g for i,g in texts.values()}; hits=collections.Counter()
    for r in pairs(holdout):
        # Closed keys never needed even locally: supply observation-only export, optional trusted translation group.
        require(type(r)==dict and set(r)<=set(('observation','translation_group')) and type(r.get('observation'))==str and bool(norm(r['observation'])),'custodian input must be observation-only')
        total+=1;t=norm(r['observation']); gs=fingerprints(t); exact=t in texts
        if not gs:hits['too_short_for_near']+=1
        group=isinstance(r.get('translation_group'),str) and r['translation_group'] in groups
        counts=collections.Counter(i for g in gs for i in indexed.get(g,()))
        near=any(v/(len(gs)+len(sets[i])-v)>=0.82 for i,v in counts.items())
        hits.update({'exact':int(exact),'near_including_exact':int(near),'trusted_group':int(group),'flagged_rows':int(exact or near or group)})
    require(total and texts,'empty custodian input')
    return dict(holdout_observations=total,training_observations=len(texts),**hits)
if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('check').add_argument('directory',type=Path)
    c=sub.add_parser('custodian');c.add_argument('train',type=Path);c.add_argument('private_observations',type=Path)
    a=p.parse_args()
    try:r=audit(a.directory) if a.cmd=='check' else custodian(a.train,a.private_observations)
    except (ValueError,KeyError,IndexError,UnicodeError,TypeError,OSError) as e:
        print('INVALID LOCAL INPUT',file=sys.stderr);sys.exit(2)
    print(json.dumps(r,indent=2,sort_keys=True))
    sys.exit(2 if a.cmd=='custodian' and (r.get('flagged_rows') or r.get('too_short_for_near')) else 0)

