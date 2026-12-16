"""Secondary audit of controlled A vs. Upgrade; don't conflate extra meter calls with residents."""
from pathlib import Path
import argparse
import json
import sqlite3

def rows(path):
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as c:
        return list(c.execute("select t,kind,subject,payload from events where kind <> 'hosting' order by seq"))

def metrics(events):
    return {
        'active_events': sum(480<t<1920 for t,_,_,_ in events),
        'resolved': sum(k=='action_resolved' for _,k,_,_ in events),
        'meet_attempts':sum(a['primitive']['kind']=='meet'
                             for _,k,_,payload in events if k=='action_resolved'
                             for a in json.loads(payload)['actions'])
    }
def main():
    p=argparse.ArgumentParser()
    p.add_argument('roots',type=Path,nargs='+')
    a=p.parse_args()
    seen=set()
    for parent in a.roots:
        for path in sorted((parent/'branches').glob('*-a.db')):
            seed=int(path.name.split('-')[0])
            if seed in seen:
                raise SystemExit('duplicate seed')
            seen.add(seed)
            primary=rows(path)
            plus=rows(path.with_name(f'{seed}-plus.db'))
            print(json.dumps(dict(seed=seed,other_events_identical=primary==plus,
                             a=metrics(primary),upgrade=metrics(plus))))
    if not seen:
        raise SystemExit('no trials found')
if __name__=='__main__':
    main()
