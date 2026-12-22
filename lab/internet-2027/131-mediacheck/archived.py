"""Recompute selected corroborating facts in *published* evidence, not new game runs."""
import argparse,json, subprocess
from pathlib import Path
from register import need,cinema
HERE=Path(__file__).resolve().parent
def run(repo):
    m=json.loads((HERE/'manifest.json').read_text());pins={d['n']:d['sha'] for d in m['dependencies']}
    def evidence(n,key,lines=False):
        b=subprocess.check_output(['git','-C',str(repo),'show',f'{pins[n]}:lab/internet-2027/{key}'],text=True)
        return [json.loads(s) for s in b.splitlines()] if lines else json.loads(b)
    ap=evidence(123,'123-communicationcheck/summary.json')
    need(ap['month_accepted'] is False and any(c['joint_calendar_exit'] for c in ap['per_case'].values()),'April block missing')
    films=[]
    for row in evidence(125,'125-cinema/routes.jsonl',True):
        ev=[]
        for r in row['trace']:
            q={'actor':r['actor'],'request_id':r['request_id'],'action':r['input']}
            ev.append((r['seq'],r['t'],q,r['actor'],r['input'],{'receipt':r}))
        v=cinema(ev)['views'];amount=sum(i['payment_minor'] for i in v)
        need(v and sum(i['completed'] for i in v)==1 and
             [b-a for a,b in zip(row['wallet_before'],row['wallet_after'])]==[-amount,amount,0],'pinned film cash')
        films.append(dict(seed=row['seed'],amount=amount,minutes=sum(i['minutes'] for i in v)))
    live=evidence(126,'126-live/trace.json');index={r['seq']:r for r in live['trace']}
    clips=[r for r in index.values() if r['kind']=='clip']
    need(clips and [r['seq'] for r in clips]==live['clips'] and all(index[r['scene']]['show']==r['show'] and
             index[r['scene']]['t']<=r['t'] for r in clips),'clip detached from scene')
    game=evidence(128,'128-games/owner.json');ga=evidence(128,'128-games/audit.json')
    receipts={r['seq']:r for r in game['records']};sales=[]
    for s in ga['sales']:
        r=receipts[s['seq']];amount=r['result']['amount_minor'];d=[a-b for a,b in zip(s['after'],s['before'])]
        need(s['seq'] not in sales and r['request']['actor']==s['buyer'] and d==[amount,-amount,amount] and amount>0,
             'game sale wallet/royalty mismatch')
        sales.append(s['seq'])
    need(game['replay']['amount_minor']==0 and ga['bought_before_play']['active_7d']==0,'purchase counted as play or retry charged')
    subs=[]
    for s in evidence(129,'129-support/holdout.jsonl',True):
        actions={a['seq']:a for a in s['actions']};seen=set();net=0;author=s['actors'][0]
        for p in s['postings']:
            seq=p['transaction_id'];a=actions[seq]
            need(seq not in seen and p['basis_ref'] in actions and a['quote']==p['amount_minor']>0 and
                 p['currency']=='UAH' and p['fee_minor']==0 and a['actor']==p['payer'],'subscription settlement')
            need((a['kind']=='refund')==(p['payer']==author) and
                 (author==p['payer'] or author==p['recipient']),'support direction')
            seen.add(seq);net+=p['amount_minor']*(1 if p['recipient']==author else -1)
        need(bool(seen),'no subscriptions');subs.append(dict(seed=s['seed'],net_minor=net,count=len(seen)))
    tx=evidence(130,'130-trends/measured/trace.json')
    chain=tx['wave']['path']
    need(len(chain)>=2 and chain[0]['origin']['kind']=='independent','no root')
    for before,after in zip(chain,chain[1:]):
        need(after['origin']['parent']==before['target'] and after['target']['world_id']==before['target']['world_id']
             and after['target']['source_seq']>before['target']['source_seq'],'unrelated remix lineage')
    return dict(scope='secondary recomputation on SHA-pinned published traces; NOT direct execution',
        april=False,cinema=films,live_clip_refs=[r['seq'] for r in clips],games_sales=sales,
        support=subs,trend_source_seqs=[i['target']['source_seq'] for i in chain])
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('repo',type=Path);print(json.dumps(run(ap.parse_args().repo),indent=2))
