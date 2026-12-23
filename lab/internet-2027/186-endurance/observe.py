#!/usr/bin/env python3
"""Public aggregates for a synthetic study; never emit names, text or a save."""
from collections import Counter
from endurance import reader,require
import argparse,json
from pathlib import Path

def observe(path):
    with reader(path) as db:
        now=int(db.execute("select value from meta where key='now'").fetchone()[0])
        births={}; founders=set(); dead=set(); made_by=set(); closed_firms=set(); accounts=Counter()
        changes=[]; last=None; owned_death=0; posts=0; postings=[]; labels=[]
        at_start=None
        for seq,t,k,s,raw in db.execute('select seq,t,kind,subject,payload from events order by seq'):
            p=json.loads(raw); require(p['type']==k,'kind disagrees with payload')
            no_subject={'world_created','reseeded','god','business_monthly','business_closed','quotes','couple_month','estate','group_monthly'}
            expected=(None if k in no_subject else p['to'] if k=='bequest' else p['id'])
            require(s==expected,'subject disagrees with payload')
            if k=='world_created':
                require(at_start is None and seq==1,'world header'); at_start=p['start']
            if k=='born':
                require(p.get('real',False) is False and p['id'] not in births,'not an invented unique life')
                births[p['id']]=p['born']
                if t==at_start:founders.add(p['id'])
            if k=='died':
                dead.add(p['id']); owned_death+=int(p['id'] in made_by)
            if k=='business_closed': closed_firms.add(p['id'])
            if k=='effects': deltas=p['effects']
            elif k=='action_resolved':deltas=[pair for a in p['actions'] if a['ok'] for pair in a['effects']]
            else:deltas=[]
            for actor,delta in deltas:
                op=delta['type']
                if op=='found_business':made_by.add(actor)
                if op=='close_biz':closed_firms.add(delta['id'])
                if op!='post':continue
                posts+=1
                accounts[actor]+=1
                # A lead is unique at this row by cumulative public post count,
                # not a change in political leadership, likes or audience.
                leaders=[i for i,n in accounts.items() if n==max(accounts.values())]
                if len(leaders)==1 and last!=leaders[0]:
                    last=leaders[0];changes.append({'seq':seq,'t':t,'resident':last,'cumulative_posts':accounts[last]})
        require(at_start is not None and founders,'no initial population')
        age=lambda t,b:max(0,int((t-b)/(365.25*1440)))
        return {'minute':now,'initial_residents':len(founders),'surviving_founders_aged':sum(age(now,births[i])>age(at_start,births[i]) for i in founders-dead),
        'deaths':len(dead),'deaths_after_ever_founding_business':owned_death,'businesses_closed':len(closed_firms),
        'actual_posts':posts,'unique_leader_transitions_by_post_count':max(0,len(changes)-1),'first_lead_and_last_changes':changes[:1]+changes[1:][-4:],
        'website_closures':None,'current_ownership_at_death':None}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('world',type=Path);print(json.dumps(observe(p.parse_args().world),indent=2))
