"""Explain blocking evidence for this manifest. No summing isolated results into a pass."""
import itertools,json
from pathlib import Path
from register import TAGS,need,rows
HERE=Path(__file__).resolve().parent
def evaluate(world=None):
    spec=json.loads((HERE/'manifest.json').read_text());comp=json.loads((HERE/'composition.json').read_text())
    pins={str(d['n']):d['sha'] for d in spec['dependencies']}
    need(set(pins)==set(map(str,range(123,131))) and pins==comp['heads'] and spec['base']==comp['base'],'source manifest mismatch')
    pairs=comp['pairs'];need(len(pairs)==28 and [(x['a'],x['b']) for x in pairs]==list(itertools.combinations(range(123,131),2)),'incomplete pair matrix')
    conflicts=sum(bool(x['conflicts']) for x in pairs);need(conflicts==comp['conflicting_pairs'],'conflict summary mismatch')
    steps=comp['steps'];need([x['n'] for x in steps]==list(range(123,131)),'incomplete assembly')
    paths=sorted(set(q for x in steps for q in x['conflicts']));need(paths==comp['unresolved'],'unresolved paths mismatch')
    reasons=[]
    if paths:reasons.append(f'unresolved source conflicts: {len(paths)}')
    if pins['123']=='1b1f5433e184d7217d30803f45a68d637d475e17':reasons.append('pinned predecessor #123 did not accept April')
    else:reasons.append('predecessor pin changed; new predecessor verdict required')
    if world is None:reasons.append('no single shared May save provided')
    else:
        found={tag for _,_,tag,_,_ in rows(world) if tag in TAGS}
        if missing:=sorted(TAGS-found):reasons.append('single save missing '+', '.join(missing))
        # Never join by title, integer ID or wallet balance. #127 release is an
        # artists project seq; #124 requires a specific resident-owned song Work.
        reasons.append('no verified mapping of recorded studio take to R6 song, live performance and listener settlement')
    return dict(may_accepted=not reasons,predecessor=pins['123'],conflicting_pairs=conflicts,unresolved=paths,reasons=reasons)
