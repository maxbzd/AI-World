"""Audit the stored report offline. A replay is separate; do not confuse this with live tests."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

lab = Path(__file__).resolve().parent
data = lab/'results'


def require(x, description):
    if not x:
        raise AssertionError(description)


def audit():
    widths = [390, 768, 1366, 1440, 1920]
    modes = 'ABC'
    rows, runs, final = [], [], {}
    for seed in (182001, 182011, 182023):
        lines = (data/f'{seed}.matrix').read_text().splitlines()
        require(len(lines) == 21 and lines[-1] == 'PASS', seed)
        day, info, *log = map(json.loads, lines[:-1])
        require(day['seed'] == info['seed'] == seed, seed)
        require((day['effects'] == 0) == (seed == 182011), day)
        require(info['initial']['minute'] == (60 if not day['effects'] else 14)*1440, info)
        view = [x for x in log if 'w' in x]
        after = [x for x in log if 'after' in x]
        require([(r['mode'], r['w']) for r in view] == [(m,w) for m in modes for w in widths], seed)
        require([r['mode'] for r in after] == list(modes) and all(
            r['after'] == after[0]['after'] for r in after), after)
        for i, w in enumerate(widths):
            a,b,c = view[i::5]
            require(a['pair'] == b['pair'] == c['pair'] and
                    a['messages'] == b['messages'] == c['messages'] and c['messages'], seed)
            require(c['off_width'] == a['width'] and c['width'] >= 280, w)
            require(not any(c[k] for k in ('message','layout','spill','bar','dock','motion')), w)
            require(all(c[k] for k in ('contained','trip','restored')), w)
            require(c['labelled'] == len(c['messages']) and c['min_bubble_contrast'] >= 4.5, w)
            if w == 390:
                require(a['spill'] > 0 and not a['trip'] and not b['trip'], 'lost negative')
        rows.extend(view)
        runs.extend(after)
        edge = (data/f'{seed}.edges').read_text().splitlines()
        require(len(edge) == 5 and json.loads(edge[1]) == day and
                all(edge[i].startswith('PASS ') for i in (0,2,3)), seed)
        final[seed] = json.loads(edge[-1])
        require(final[seed]['minute'] == 90*1440, seed)
    walk = json.loads((data/'182001.walk').read_text())
    require(walk['tall'] and walk['snapshot'] == final[182001] and
            len(set(walk['keys'])) == len(walk['keys']) == 33, 'long thread')
    for seed, width in ((182101,390), (182102,1440)):
        r = json.loads((data/f'{seed}.joint').read_text())
        a,b = r['before'],r['after']
        require(r['seed'] == seed and r['width'] == width and r['cancel_focus'], seed)
        require(r['world_id'] == r['target']['world_id'] and r['target']['published_seq'] == a['head'], seed)
        require(r['submission'] == b['head'] == a['head']+1 and r['replay'] == 'replayed'
                and r['reopen'] == 'equal' and r['longest'] > 1, seed)
        require(all(a[k] == b[k] for k in ('minute', 'balance_minor')), seed)
        require(r['route'][0] == 'follow' and r['route'].index('card') < r['route'].index('page'), seed)
    images = (lab/'screens.sha256').read_text().splitlines()
    require(len({line.split()[1] for line in images}) == 24, 'screens')
    for line in images:
        digest,name = line.split()
        require(sha256((lab/name).read_bytes()).hexdigest() == digest, name)
    for m in modes:
        view = [r for r in rows if r['mode'] == m]
        days = [r for r in runs if r['mode'] == m]
        print(m, {k:sum(r[k] for r in view) for k in ('contained','restored','trip')},
              'medians (menu ms, day ms, Desktop KiB):',median(r['route_ms'] for r in view),
              median(r['ms'] for r in days), median(r['rss_KiB'] for r in days))
    print('PASS 45 layouts, 3 edge suites, bidirectional walk, 2 joint runs, 24 screenshots')


if __name__ == '__main__':
    audit()
