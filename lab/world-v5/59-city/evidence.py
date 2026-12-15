"""Compare sources against the same generated events. Do not persist a save or an event body."""
import json
from pathlib import Path
import subprocess
import sys

from desktop import desktop, ROOT


def measure(exe):
    with desktop(exe) as (_, call):
        w = call('/api/world')
        feed = call('/api/events?after=0&limit=5000')
        actors = [r['id'] for r in w['residents'] if r['city'] in ('kyiv', 'warsaw')]
        timeline = [row for i in actors for row in call('/api/resident/'+str(i))['timeline']]
        source = [e for e in feed['events'] if e['kind']=='action_resolved' and e['subject'] in actors]
        rows = json.loads(subprocess.run(['node','--input-type=module','-e',"""
          import fs from 'node:fs';
          import { anchor, project } from './viewer/kyiv/follow-events.js';
          const [w, feed, actors]=JSON.parse(fs.readFileSync(0, 'utf-8'));
          const j = project(w,feed,0,feed.head_seq);
          const packs = {kyiv:'kyiv2019',warsaw:'atlas/warsaw'};
          const indices = Object.fromEntries(Object.entries(packs).map(([city,folder])=>
            [city, JSON.parse(fs.readFileSync('viewer/data/'+folder+'/index.json'))]));
          console.log(JSON.stringify(actors.flatMap(i=>{
            const city=w.residents.find(r=>r.id===i).city;
            return [...j.days.get(i).values()].flat().map(r=>({
              ...r, linked:!!(r.place && anchor(indices[city],city,r.place))
            }));
          })));
        """], cwd=ROOT, input=json.dumps([w, feed, actors]),capture_output=True,
                                  check=True,text=True).stdout)
        by_seq = {r['seq']:r for r in rows}
        assert len(by_seq)==len(rows)==len(source)
        assert all(by_seq[e['seq']]['time']==e['date'][11:] for e in source)
        linked=sorted(r['seq'] for r in rows if r['linked'])
        city_only=sorted(r['seq'] for r in rows if r.get('place') and not r['place'].get('district'))
        # A trip from Warsaw to Kyiv contains a city but not a navigable district.
        assert linked==[501,1422] and city_only==[522], (linked,city_only)
        counts = {}
        for kind,title in [('meet','Встреча'),('apply','Приём на работу')]:
            candidates = [e for e in feed['events'] if e['kind']=='action_resolved'
                          and any(a['primitive']['kind']==kind and a['ok'] for a in e['payload']['actions'])]
            def verified(e):
                own=e['subject']
                for a in e['payload']['actions']:
                    p=a['primitive']
                    if p['kind']!=kind or not a['ok']:
                        continue
                    if kind=='meet' and any(i==p['who'] and d['type']=='relation'
                            and d['with']==own for i,d in a['effects']):
                        return True
                    if kind=='apply' and any(i==own and d['type']=='employ'
                            and d['business']==p['business'] for i,d in a['effects']):
                        return True
                return False
            counts[kind]=dict(ok=len(candidates),verified=sum(map(verified,candidates)))
            for e in candidates:
                if e['subject'] in actors:
                    assert (title in by_seq[e['seq']]['title'])==verified(e)
        return dict(digest=w['digest'], all_events=len(feed['events']), all_actors=counts,
                    kyiv_warsaw=dict(actors=len(actors), source=len(source), timeline=len(timeline),
                                    timeline_timed=sum('seq' in t and ':' in t['date'] for t in timeline),
                                    projected_timed=len(rows), linked_district=linked, city_only=city_only))


if __name__=='__main__':
    result = measure(sys.argv[1])
    print(result)
    Path(sys.argv[2]).write_text(json.dumps(result,indent=2)+'\n')
