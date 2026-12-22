"""Independent, read-only audit of a witnessed sequence of native R6 licensing operations.

The journal is never modified. Only for synthetic owner-controlled stopped/checkpointed saves.
A witness from the controller discloses no resident names, creative works, or message contents.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys


class Failure(Exception):
    def __init__(self, code, seq=None, source=None):
        self.code, self.seq, self.source = code, seq, source
        super().__init__(code)


def need(v, code, seq=None, source=None):
    if not v:
        raise Failure(code, seq, source)


def json_in(s):
    def pairs(p):
        d = {}
        for k, v in p:
            need(k not in d, 'duplicate_json_field')
            d[k] = v
        return d

    def invalid(_):
        raise Failure('nonfinite_json')

    return json.loads(s, object_pairs_hook=pairs, parse_constant=invalid)


def canonical(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'), sort_keys=True, allow_nan=False)


def integer(v, low=0, high=2**63-1):
    return type(v) is int and low <= v <= high


def account(x):
    if isinstance(x, dict) and len(x) == 1:
        role, n = next(iter(x.items()))
        if role in ('resident', 'company') and integer(n, 1, 2**32-1):
            return f'{role}:{n}'
    raise Failure('invalid_account')


def wallet_map(obj):
    need(isinstance(obj, dict) and obj, 'missing_balance_observations')
    for k, v in obj.items():
        need(re.fullmatch(r'(resident|company):[1-9][0-9]*', k) and integer(v, -(2**63)), 'invalid_balance')
    return obj.copy()


def read_copy(file):
    p = Path(file).resolve(strict=True)
    need(p.is_file(), 'not_regular_file')
    # immutable would otherwise silently ignore a hot journal or a non-empty WAL.
    for suffix in ('-wal', '-journal'):
        side = Path(str(p) + suffix)
        need(not side.exists() or side.stat().st_size == 0, 'unsealed_sqlite_copy')
    c = sqlite3.connect(p.as_uri() + '?mode=ro&immutable=1', uri=True)
    c.execute('PRAGMA query_only=ON')
    c.execute('PRAGMA trusted_schema=OFF')
    return c


def prefix_update(h, row):
    h.update((canonical(list(row))+'\n').encode())


def scoped_grant(t, who, now, residents, works, available, seq):
    need(isinstance(t,dict) and set(t) <= {'work','service','source','rights','start','end','price_minor','author_bp','team','publisher'}, 'terms_schema', seq)
    # External editions require a joined consent-aware reader, not this local scope.
    need(t.get('source') is None, 'unsupported_edition', seq)
    svc=t['service']
    need(isinstance(svc,dict) and set(svc)=={'operator','key'} and integer(svc['operator'],1)
         and svc['operator'] in residents and isinstance(svc['key'],str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}',svc['key']), 'invalid_service',seq)
    need(integer(t['work'],1) and (who,t['work']) in works, 'unpublished_or_wrong_owner',seq)
    need(integer(t['start'],-(2**63)) and integer(t['end'],-(2**63)) and now<=t['start']<t['end'], 'invalid_term',seq)
    rights=t['rights']; need(isinstance(rights,list) and 1<=len(rights)<=4 and len(set(rights))==len(rights) and set(rights)<={'show','adapt','translate','distribute'},'invalid_rights',seq)
    price=t['price_minor'];need(integer(price,0,10**12), 'invalid_price',seq)
    team=t['team'];need(isinstance(team,list) and len(team)<=16, 'invalid_team',seq)
    shares=[(account({'resident':who}),t['author_bp'])]
    prior=0
    for m in team:
        need(set(m)=={'resident','bp'} and integer(m['resident'],prior+1) and m['resident'] in residents,'invalid_team',seq)
        prior=m['resident']; shares.append((account({'resident':prior}),m['bp']))
    if t['publisher'] is not None:
        p=t['publisher'];need(set(p)=={'account','bp'},'invalid_publisher',seq)
        shares.append((account(p['account']),p['bp']))
    acct=[x for x,_ in shares]
    need(all(x in available for x in acct) and len(set(acct))==len(acct) and f"resident:{svc['operator']}" not in acct,'account_ownership',seq)
    need(all(integer(bp,1,10000) for _,bp in shares) and sum(bp for _,bp in shares)==10000,'ownership_shares',seq)
    # Exact fractions with a stable tie-break by author/team/publisher position.
    parts=[divmod(price*bp,10000) for _,bp in shares]; short=price-sum(f for f,_ in parts)
    awarded=set(sorted(range(len(parts)),key=lambda i:(-parts[i][1],i))[:short])
    return [(f"resident:{svc['operator']}",-price)]+[(a,parts[i][0]+(i in awarded)) for i,a in enumerate(acct)],short


def audit(db, witness=None):
    with closing(read_copy(db)) as c:
        need(c.execute("select type from sqlite_schema where name='events'").fetchone()==('table',),'missing_real_events_table')
        rows=c.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq')
        if witness is None:
            counts=Counter(k for _,_,k,_,_ in rows)
            return {'status':'unverified','reason':'independent_witness_required','rows':sum(counts.values()),'licensing_rows':counts['licensing170']}
        w=witness
        need(isinstance(w,dict) and w.get('schema')=='integrity185.witness/1','witness_schema')
        begin=w['start_seq'];end=w['end_seq'];need(integer(begin,1) and integer(end,begin+1),'empty_or_invalid_window')
        need(isinstance(w['steps'],list) and len(w['steps'])==end-begin,'incomplete_witness')
        balances=wallet_map(w['opening']);initial=balances.copy()
        need(isinstance(w['world'],str) and re.fullmatch(r'[0-9a-f]{32}-[0-9a-f]{16}',w['world']),'invalid_world_scope')
        nonce=c.execute("select value from meta where key='licensing170-instance'").fetchone()
        need(nonce==(w['world'].split('-')[0],),'wrong_world')
        checkpoints=iter(w['steps']);h=hashlib.sha256();n=0;genesis=False
        residents=set();works=set();created={};grants={};sales={};paid=set();revoked=set();refunded=set();keys=set();ops=Counter()
        open_minor=0
        for row in rows:
            seq,t,k,subject,raw=row
            need(integer(seq,1) and seq==n+1 and integer(t,-(2**63)),'sequence_or_time',seq); n=seq
            if seq<=begin:
                prefix_update(h,row)
                # Publication facts are read from the journal, never the UI. Only the
                # closed prefix is trusted; do not claim to replay its wider economy.
                if k in ('world_created','born','died','action_resolved','work_monthly','licensing170'):
                    e=json_in(raw);need(isinstance(e,dict) and e.get('type')==k,'prefix_header',seq)
                    if k=='world_created':
                        need(seq==1 and integer(w['seed'],0,2**64-1) and e['seed']==w['seed'],'wrong_genesis',seq);genesis=True
                    if k=='born':
                        need(e['id']==subject and e.get('real',False) is False,'non_synthetic_or_bad_birth',seq)
                        residents.add(subject)
                    if k=='died':residents.discard(subject)
                    if k=='action_resolved':
                        for activity in e['actions']:
                            if activity.get('ok') is not True or activity['primitive'].get('kind')!='create_work':continue
                            for target,delta in activity['effects']:
                                if delta.get('type')!='start_work':continue
                                obj=delta['work'];owner=e['id'];key=(owner,obj['id'])
                                need(target==subject==owner and owner in residents and integer(obj['id'],1)
                                     and integer(obj['months_left'],1) and obj['published'] is None and key not in created,'bad_work_creation',seq)
                                created[key]=obj['months_left']
                    if k=='work_monthly':
                        key=(e['id'],e['work'])
                        if key in created and key not in works:
                            need(subject==e['id'] and created[key]>0,'bad_work_progress',seq)
                            created[key]-=1
                            if e['finished_quality'] is not None:
                                need(created[key]==0,'premature_publication',seq)
                                works.add(key)
                    need(k!='licensing170','unsupported_existing_book',seq)
                if seq==begin:need(genesis and h.hexdigest()==w['prefix_sha256'],'prefix_mismatch',seq)
                continue
            need(seq<=end,'unwitnessed_tail',seq)
            need(k=='licensing170' and subject is None,'unsupported_or_wrong_event_header',seq)
            obj=json_in(raw)
            need(isinstance(obj,dict) and set(obj)=={'type','record'} and obj.get('type')==k,'event_type',seq)
            r=obj['record'];need(isinstance(r,dict) and set(r)=={'schema','seq','actor','input','transfers','rounding','checksum'},'invalid_record_shape',seq)
            inp=r['input'];need(isinstance(inp,dict) and isinstance(inp.get('op'),dict),'invalid_request_shape',seq);op=inp['op'];tag=op['op']
            s=next(checkpoints);need(isinstance(s,dict) and isinstance(s.get('request'),dict),'invalid_observation_shape',seq);request=s['request'];actor=r['actor']
            need(type(r['schema']) is int and r['schema']==2 and integer(r['seq']) and r['seq']==seq and integer(inp['expected']) and inp['expected']==seq-1,'record_id_or_revision',seq)
            need(integer(inp['minute'],-(2**63)) and inp['minute']==t and request['minute']==t,'unexpected_time',seq)
            need(inp['world']==w['world']==request['world'],'wrong_world',seq)
            need(integer(actor,1) and actor in residents and integer(s['actor'],1) and actor==s['actor'],'wrong_actor',seq)
            key=inp['key'];need(isinstance(key,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}',key) and (actor,key) not in keys,'duplicate_or_invalid_request',seq)
            keys.add((actor,key))
            legs=[];rounding=0;basis=None
            if tag=='grant':
                tms=op['terms']; l,rr=scoped_grant(tms,actor,t,residents,works,balances,seq)
                for prev,(other,gg,_,_) in grants.items():
                    overlap=(gg['start']<tms['end'] and tms['start']<gg['end'] and set(gg['rights']) & set(tms['rights']))
                    need(not (prev not in revoked and other==actor and gg['work']==tms['work'] and gg['service']==tms['service'] and overlap),'overlapping_grant',seq,prev)
                grants[seq]=(actor,tms,l,rr)
            elif tag in ('use','revoke'):
                basis=op['grant'];need(integer(basis,1) and basis in grants,'unknown_grant_id',seq)
                owner,terms,l,rr=grants[basis];need(basis not in revoked,'revoked_grant',seq,basis)
                if tag=='revoke':
                    need(actor==owner,'wrong_revoke_owner',seq,basis);revoked.add(basis)
                else:
                    need(terms['start']<=t<terms['end'],'expired_or_early',seq,basis)
                    need(op['service']==terms['service'] and op['service']['operator']==actor and op['right'] in terms['rights'],'access_context',seq,basis)
                    use=op['usage'];need(isinstance(use,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}',use),'invalid_usage',seq,basis)
                    uid=(actor,op['service']['key'],use);need(uid not in paid,'duplicate_payment',seq,basis)
                    paid.add(uid);legs,rounding=l,rr;sales[seq]=(actor,l,rr);open_minor-=l[0][1]
            elif tag=='refund':
                basis=op['sale'];need(integer(basis,1) and basis in sales,'unknown_sale_id',seq)
                a,l,rounding=sales[basis];need(actor==a and basis not in refunded,'duplicate_or_foreign_refund',seq,basis)
                refunded.add(basis);legs=[(a,-v) for a,v in l];open_minor+=l[0][1]
            else:raise Failure('unsupported_operation',seq)
            # Witness comes from the submitted action, not a rereading of the receipt.
            normalized=request
            # Native Grant::source is Option with skip_serializing_if(None). Do not
            # quietly discard null or absent values for any other operation/field.
            if tag=='grant' and isinstance(request.get('op'),dict) and request['op'].get('op')=='grant':
                terms_in=request['op'].get('terms')
                if isinstance(terms_in,dict):
                    norm=terms_in.copy()
                    if norm.get('source') is None:norm.pop('source',None)
                    # Unlike source, Grant::publisher serializes None as explicit null.
                    # A named publisher is retained verbatim and its split must match.
                    if 'publisher' not in norm:norm['publisher']=None
                    normalized=request|{'op':request['op']|{'terms':norm}}
            need(canonical(inp)==canonical(normalized),'intent_changed',seq,basis)
            transfers=r['transfers'];need(isinstance(transfers,list),'invalid_transfers',seq,basis)
            actual=[]
            for leg in transfers:
                need(set(leg)=={'account','minor'} and integer(leg['minor'],-(2**63)),'transfer_type',seq,basis)
                actual.append((account(leg['account']),leg['minor']))
            need(actual==legs and integer(r['rounding']) and r['rounding']==rounding,'wrong_allocation',seq,basis)
            for a,v in legs:
                need(a in balances,'unknown_wallet',seq,basis);balances[a]+=v
                need(integer(balances[a],-(2**63)) and (v>=0 or balances[a]>=0),'insufficient_funds_or_overflow',seq,basis)
            need(balances==wallet_map(s['observed']),'wallet_disagreement',seq,basis)
            need(hashlib.sha256(raw.encode()).hexdigest()==s['record_sha256'],'record_image_changed',seq,basis)
            ops[tag]+=1
        need(n==end,'truncated_window',n)
        seal=c.execute("select value from meta where key='licensing170-seal'").fetchone()
        minute=c.execute("select value from meta where key='now'").fetchone()
        need(integer(w['now'],-(2**63)) and minute==(str(w['now']),),'world_clock_disagreement',n)
        need(isinstance(w['seal'],str) and seal==(w['seal'],),'unsealed_end',n)
        need(ops['grant']>0 and ops['use']>0,'no_verified_payout',n)
        paid_sales={sale for sale,(_,legs,_) in sales.items() if legs[0][1]<0}
        if not paid_sales:
            return {'status':'unverified','reason':'no_positive_payout','valid_access_ops':ops['use'],'rows':n}
        return {'status':'verified_window','seed':w['seed'],'start_seq':begin,'end_seq':end,'rows':n,'checked_ops':dict(ops),
                'refundable_sales':len(paid_sales-refunded),'refundable_minor':open_minor,'wallets_checked':len(balances),
                'net_minor':{k:v-initial[k] for k,v in balances.items() if v!=initial[k]}}


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('db',type=Path);ap.add_argument('--witness',type=Path);a=ap.parse_args()
    try:
        report=audit(a.db,json_in(a.witness.read_text()) if a.witness else None)
        code=0 if report['status']=='verified_window' else 2
    except Failure as e:
        report={'status':'rejected','reason':e.code,'at_seq':e.seq,'basis_seq':e.source};code=1
    except (TypeError,ValueError,KeyError,IndexError,AttributeError,OverflowError,RecursionError,OSError,sqlite3.Error) as e:
        report={'status':'invalid_input','reason':type(e).__name__};code=1
    print(json.dumps(report,sort_keys=True));return code


if __name__=='__main__':sys.exit(main())
