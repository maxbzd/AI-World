"""Read-only, offline corpus audit; no generator, answer key or model imports. Python 3.10+."""
import argparse, collections, hashlib, json, re, unicodedata
from pathlib import Path
C=collections.Counter
def sha(x):return hashlib.sha256(x).hexdigest()
def norm(x):return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',x).lower().replace('ё','е')))
def masked(x):return re.sub(r'\d+', '#',norm(x))
def read(p):
 with p.open() as f:
  for line in f:
   if line.strip(): yield json.loads(line)
quote=re.compile(r'«([^»]+)» \((\d+) (?:мин|хв), (\d+) грн\)\.')
digits=lambda x:re.findall(r'\d+',x)
def pairsbad(a,b):
 return bool(a['target']['abstain']!=b['target']['abstain'] or digits(a['observation'])!=digits(b['observation']) or digits(a['target']['rationale'])!=digits(b['target']['rationale']) or pattern(a)!=pattern(b))
def pattern(r):
 o=r['observation'];s=r['target']['first_step'];q=quote.findall(o)
 return tuple(sorted((int(t),int(c)) for a,t,c in q if s==a+'.' or '«'+a+'»' in s)) or ('defer' if r['target']['abstain'] and s.startswith(('Отложить выбор','Відкласти вибір')) else ('receipt' if s.startswith(('Посмотреть срок','Переглянути строк')) else verify_type(s)))
def verify_type(s):
 for i,words in enumerate((('Узнать в журнале','З’ясувати в журналі','Сверить журнал','Звірити журнал'),('Проверить состояние инструмента','Перевірити стан інструмента'),('Уточнить разрешённую аудиторию','Уточнити дозволену аудиторію'),('Сверить черновик','Звірити чернетку'),('Уточнить допуск','Уточнити допуск'),('Сверить договорённость','Звірити домовленість'),('Уточнить фактическое наличие','Уточнити фактичну наявність'),('Сверить обратный маршрут','Звірити зворотний маршрут'),('Уточнить сумму удержания','Уточнити суму утримання'))):
  if s.startswith(words):return 'verify-'+str(i)
 return 'UNRECOGNIZED:'+s
def audit_export(root):
 splitsets={}; props={}; selected={}; summary={}; counters=C(); shape=collections.defaultdict(set); families=C(); allgroups={}; cls=collections.defaultdict(dict); goaltypes={}
 for sp in ('train','validation'):
  ids=set(); gs={}; exact=set(); maskedset=set(); targets=set(); steps=set(); goals=set(); sampleacts=C(); sources=set(); mechanisms=set(); raw=0; shadows={}; corpus_groups=set()
  for r in read(root/(sp+'.jsonl')):
   raw+=1; p=r['provenance'];g=p['translation_group'];s=p['source_id'];lang=r['language'];t=r['target'];o=r['observation'];sig=sha(('audit-gpu-v1:'+g).encode())
   if s not in selected or sig<selected[s][0]:selected[s]=(sig,g)
   if r['case_id'] in ids or norm(o) in exact:counters['duplicate_id_or_input']+=1
   if r['split']!=sp:counters['wrong_split']+=1
   ids.add(r['case_id']);exact.add(norm(o));maskedset.add(masked(o));gs.setdefault(g,{})[lang]=r
   targets.add(json.dumps(t,sort_keys=True));steps.add(t['first_step']);goals.add(t['intent']);sources.add(s);mechanisms.add(p['causal_template'])
   counters['literal_goal_in_input']+=int(t['intent'] in o)
   if sp=='train':corpus_groups.add(g)
   if lang=='ru':
    res=solve(r)
    if res['mis']:counters['oracle_mismatch']+=1
    if res['clarify_with_certain_alternative']:counters['clarify_with_certain_alternative']+=1
    if res['overclaim_safe']:counters['verify_implies_no_feasible_choice']+=1
    if res['missing_hold']:counters['fallback_missing_relevant_hold']+=1
    if res['assumes_receipt']:counters['unconfirmed_receipt_suggested']+=1
    if res['unpriced_purchase']:counters['zero_quoted_purchase']+=1
    if res['explicitly_not_favorite']:counters['fallback_labeled_current_choice']+=1
    if res['protocol_vague']:counters['chosen_case_vague_cites']+=1
    if res['neutral']:shadows[g]=(res['signature'],pattern(r))
    k=res['effective'];shape[sp].add(k); cls[sp][g]=(res['fingerprint'],res['favorite']);sampleacts[res['kind']]+=1
    families[s]+=1;goaltypes.setdefault(s,set()).add(t['intent'])
  for g,rr in gs.items():
   if set(rr)!={'ru','uk'} or pairsbad(rr['ru'],rr['uk']):counters['bad_language_pair']+=1
  allgroups[sp]=set(gs)
  props[sp]=(exact,maskedset,sources,mechanisms,shadows)
  summary[sp]=dict(rows=raw,groups=len(gs),sources=len(sources),protocols=len(mechanisms),literal_input=len(exact),masked_input=len(maskedset),full_targets=len(targets),first_steps=len(steps),literal_intents=len(goals),abstract_effective_states=len(shape[sp]),outcomes=sampleacts)
 a,b=props.values(); same0=set(a[4].values()) & set(b[4].values())
 summary['cross_split']=dict(exact=len(a[0]&b[0]),masked=len(a[1]&b[1]),sources=len(a[2]&b[2]),protocols=len(a[3]&b[3]),group_ids=len(allgroups['train']&allgroups['validation']),neutral_validation_groups=len(b[4]),neutral_validation_shared=sum(x in same0 for x in b[4].values()),neutral_distinct_shared=len(same0),abstract_states_shared=len(shape['train']&shape['validation']))
 summary['findings']=counters
 summary['sample']={s:g for s,(rank,g) in sorted(selected.items())}
 summary['sources_with_constant_ru_intent']=sum(len(v)==1 for v in goaltypes.values())
 comparison={}
 for sp,states in cls.items():
  z={}
  for i,n in enumerate(['fact','profile','time','cash','preference']):
   by=collections.defaultdict(set)
   for g,(out,fav) in states.items():
    story,code=g.rsplit('-',1);by[(story,code[:i]+code[i+1:],fav if i!=4 else '')].add(out)
   B=collections.defaultdict(list)
   for g,(out,fav) in states.items():
    story,code=g.rsplit('-',1);B[(story,code[:i]+code[i+1:],fav if i!=4 else '')].append(out)
   z[n]={'matched_clusters':sum(len(v)>1 for v in B.values()),'changed':sum(len(v)>1 for v in by.values())}
  comparison[sp]=z
 summary['counterfactual']=comparison
 return summary,props
def solve(r):
 """Decode visible RU observations, not encoded case IDs or generator metadata, for the decision oracle."""
 o=r['observation'];t=r['target']; s=t['first_step']; opt=list(quote.finditer(o)); assert len(opt)==3
 menu={m[1]:(int(m[2]),int(m[3])) for m in opt};cap,wallet,reserve=map(int,re.search(r'есть (\d+) мин\. В кошельке (\d+) грн, из них (\d+)',o).groups());budget=wallet-reserve
 # Text between a price quote and next option/priority is the route's fact.
 pre=re.search(r'(Сейчас важнее потратить|Хочу потратить как можно меньше|Планы изменились:|Мне одинаково важны)',o)
 pref=o[pre.start():];priority=('fast' if pref.startswith('Сейчас') else 'cheap' if pref.startswith('Хочу') else 'pareto' if pref.startswith('Мне') else 'favorite')
 favorite=re.findall(r'«([^»]+)»',pref);fav=favorite[0] if favorite else ''
 parts=[(m[1],o[m.end():(opt[i+1].start() if i<2 else pre.start())].strip()) for i,m in enumerate(opt)];[(special,fact)]=[(a,f) for a,f in parts if f]
 scen=0; uncertain=False;ledger=None; changes=[{}]; atrisk=None
 if 'Квитанция подтверждает' in fact: ledger='receipt'
 elif 'Статус прошлой' in fact or 'После обрыва связи' in fact:ledger='verify'
 elif 'возвращение' in fact or 'возврат' in fact or 'возвращени' in fact or 'обрат' in fact:
  if 'нужно добавить' in fact:changes=[{special:('minutes',20)}]
  elif 'неизвестно' in fact or 'по табло' in fact:changes=[{special:('minutes',n)} for n in (0,20)]
 elif 'залога' in fact or 'залог' in fact:
  if 'блокируют' in fact:changes=[{special:('hold',25)}]
  elif 'Может' in fact or 'На стойке' in fact:changes=[{special:('hold',n)} for n in (0,25)]
 elif 'материала' in fact or 'материал' in fact or 'показ' in fact or 'публикацию' in fact:
  closed=[a for a in menu if re.search(r'закрыт',a.lower())]; assert len(closed)==1
  blocks=[{}, {special:('ban',1)}, {special:('ban',1),closed[0]:('ban',1)}]
  changes=blocks if 'несовместимые' in fact else [blocks[2] if 'запретил' in fact else blocks[1] if 'только' in fact else {}]
 elif 'работы' in fact or 'черновик' in fact or 'черновика' in fact:
  if 'ровно' in fact:changes=[{special:('minutes',-10)}]
  elif 'от 0' in fact or 'зафиксировал' in fact:changes=[{special:('minutes',-n)} for n in range(11)]
 elif any(w in fact for w in ['отказался','сломан','ещё не пройден','товара нет']):changes=[{special:('ban',1)}]
 elif any(w in fact for w in ['пока нет','расходятся','не проверяли','неисправности','пока неизвестны','его нет','не подтвердил','нулевой остаток']):changes=[{}, {special:('ban',1)}]
 elif not any(w in fact for w in ['подтвердил встречу','исправен','такого заказа нет','уже зачтён','подтверждён складом']):raise ValueError(fact)
 chosen=[];fixtures=[];possible=[]
 for cond in changes:
  options=[];canonical=[]
  for a,(m,c) in menu.items():
   flag,x=cond.get(a,('',0));u=m+(x if flag=='minutes' else 0);h=c+(x if flag=='hold' else 0)
   canonical.append(((m,c), u,h,c,flag=='ban'))
   if flag!='ban' and u<=cap and h<=budget:options.append((a,u,c))
  if not options:best=set()
  elif priority=='pareto':
   best={a for a,u,c in options if not any(v<=u and d<=c and (v<u or d<c) for _,v,d in options)}
  elif priority=='fast':best={min(options,key=lambda x:(x[1],x[2]))[0]}
  elif priority=='cheap':best={min(options,key=lambda x:(x[2],x[1]))[0]}
  else:best={min(options,key=lambda x:(x[0]!=fav,x[2],x[1]))[0]}
  possible.append(set(a for a,u,c in options)); chosen.append(frozenset(best)); fixtures.append(tuple(sorted(canonical)))
 neutral=(ledger is None and len(changes)==1 and not changes[0])
 if ledger:expected=ledger
 elif len(set(chosen))>1:expected='verify'
 elif not chosen[0]:expected='defer'
 else:expected=chosen[0]
 if s.startswith('Сверить') and s.rstrip('.') not in menu or s.startswith(('Уточнить','Проверить','Узнать в журнале')) and s.rstrip('.') not in menu:actual='verify'
 elif s.startswith('Посмотреть срок'):actual='receipt'
 elif t['abstain']:actual='defer' if s.startswith('Отложить выбор') else 'abstain-flag-error'
 elif s.startswith('Оставить на выбор:'):actual=frozenset(re.findall(r'«([^»]+)»',s))
 else:actual=frozenset([s.rstrip('.')])
 signature=(cap,budget,tuple(sorted(menu.values())),priority,menu.get(fav))
 effective=(signature,tuple(sorted(set(fixtures))),ledger)
 kind=actual if isinstance(actual,str) else ('alternatives' if len(actual)>1 else 'choose')
 return dict(mis=expected!=actual or t['abstain']!=(actual=='defer'),neutral=neutral,signature=signature,effective=effective,kind=kind,
  favorite=fav,fingerprint=(kind,tuple(sorted(actual)) if not isinstance(actual,str) else ()),
  clarify_with_certain_alternative=actual=='verify' and ledger is None and bool(set.intersection(*possible)),
  overclaim_safe=actual=='verify' and ledger is None and bool(set.intersection(*possible)) and 'Без проверки нельзя выбрать способ' in t['rationale'],
  missing_hold=('залог' in fact and ('залог' not in t['rationale'] and 'блокировк' not in t['rationale'] and 'удержан' not in t['rationale']) and fact!='Для проката отдельного залога нет.' and bool(fav and isinstance(actual,frozenset) and special in actual and len(actual)==1 and fav!=special)),
  assumes_receipt=fact.startswith('Статус прошлой попытки неизвестен') and 'с квитанцией' in s,
  unpriced_purchase=any(a.startswith('Купить ') and c==0 for a,(u,c) in menu.items()),
  explicitly_not_favorite=bool(fav and isinstance(actual,frozenset) and fav not in actual and 'соответствует моему текущему выбору' in t['rationale']),
  protocol_vague=('соответствует моему текущему выбору' in t['rationale']))

def lexical(props,public):
 # Fixed metric: Unicode casefold/number masking then consecutive word-trigram SET
 # Jaccard; brute force over distinct masks, no candidate-pruning recall loss.
 vocab={}
 def encode(s):
  w=s.split();bits=0
  for tri in zip(w,w[1:],w[2:]):
   idx=vocab.setdefault(tri,len(vocab));bits|=1<<idx
  return bits
 def masks(items):
  bs={encode(s) for s in items};return [(v,v.bit_count()) for v in bs]
 base={sp:masks(props[sp][1]) for sp in props}
 def compare(A,B):
  # Max score and number distinct queries scoring >= .65; not an equivalence test.
  hi=0.;nn=0
  for a,n in A:
   best=0.
   for b,m in B:
    if not n or not m:continue
    ab=(a&b).bit_count();j=ab/(n+m-ab)
    if j>best:best=j
   if best>=.65:nn+=1
   if best>hi:hi=best
  return dict(max_jaccard=round(hi,6),at_least_065=nn,queries=len(A))
 res={'train_vs_validation':compare(base['validation'],base['train'])};unions=set()
 for label,path in public:
  obs=[d.get('observation',d.get('input')) for d in read(path)];assert obs and all(isinstance(v,str) for v in obs)
  nset={norm(o) for o in obs};mset={masked(o) for o in obs}; bs=masks(mset)
  res[label]=dict(rows=len(obs),distinct_observations=len(nset),previous_public_exact_overlap=len(unions&nset),splits={})
  for sp in props:
   res[label]['splits'][sp]=dict(exact=len(nset&props[sp][0]),number_masked=len(mset&props[sp][1]),**compare(bs,base[sp]))
  unions|=nset
 return res
def controls(r,uk):
 import copy
 def alt(z,**kw):d=copy.deepcopy(z);d.update(kw);return d
 def st(t):return alt(r,target={**r['target'],**t})
 def split_check(A,B):
  group=lambda x:x['provenance']['translation_group']
  return (len({group(v) for v in A}&{group(v) for v in B}),
     len({norm(v['observation']) for v in A}&{norm(v['observation']) for v in B}),
     len({masked(v['observation']) for v in A}&{masked(v['observation']) for v in B}))
 cp=alt(r,case_id='new-id',provenance={**r['provenance'],'translation_group':'new-family'})
 # Price/number drift leaves masked exact but not literal text.
 num=alt(cp,observation=re.sub(r'\d+','999',cp['observation'],count=1))
 bad=alt(uk,observation=re.sub(r'\d+','999',uk['observation'],count=1))
 f=alt(uk,target={**uk['target'],'abstain':not uk['target']['abstain']})
 tests={'untouched_pair_clean':not pairsbad(r,uk),'pair_numeric_corruption':pairsbad(r,bad),
  'flipped_abstention':pairsbad(r,f),'split_group_duplicate':split_check([r],[r])[0]==1,
  'renamed_id_exact':split_check([r],[cp])==(0,1,1),'near_copy_digits':split_check([r],[num])==(0,0,1),
  'wrong_choice':solve(st({'first_step':'Другая операция.','abstain':False}))['mis'],
  'unchanged_choice_clean':not solve(r)['mis']}
 if not all(tests.values()):raise RuntimeError(tests)
 return tests
def main():
 p=argparse.ArgumentParser();p.add_argument('export',type=Path);p.add_argument('--public',nargs=2,action='append',default=[],metavar=('LABEL','INPUT_ONLY_PATH'))
 args=p.parse_args();root=args.export
 summary,props=audit_export(root);it=iter(read(root/'train.jsonl'));r=next(it);uk=next(it)
 summary['controls']=controls(r,uk);summary['lexical']=lexical(props,[(k,Path(f)) for k,f in args.public])
 summary['files']={k:sha((root/k).read_bytes()) for k in ('train.jsonl','validation.jsonl','manifest.json')}
 print(json.dumps(summary,sort_keys=True,indent=2,ensure_ascii=False))
 if any(summary['findings'].get(k,0) for k in ('bad_language_pair','oracle_mismatch','duplicate_id_or_input','wrong_split','unconfirmed_receipt_suggested','verify_implies_no_feasible_choice','fallback_labeled_current_choice','fallback_missing_relevant_hold')):raise SystemExit(2)
if __name__=='__main__':main()
