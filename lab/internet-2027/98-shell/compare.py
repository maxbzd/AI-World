"""Check that two repeats and three fresh worlds really are comparable."""
import argparse
import json
from pathlib import Path
from statistics import median


def parse(path):
    lines = path.read_text().splitlines()
    rows = [json.loads(line) for line in lines if line.startswith('{')]
    assert [r['width'] for r in rows] == [390,768,1440],path
    for row in rows:
        assert 'resumed '+row['clone']+' '+row['after']['digest'] in lines
        assert row['world_id'] != row['clone']
        assert row['before']['minute'] == 0 and row['after']['minute'] == 1440
        assert row['after']['head'] > row['before']['head']
        assert abs(row['scroll_delta']) <= 1 and row['scroll'] > 0
    return rows


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('original',type=Path)
    ap.add_argument('repeat',type=Path)
    ap.add_argument('fresh',type=Path)
    ap.add_argument('--sha',required=True)
    args = ap.parse_args()
    runs = [parse(f) for f in (args.original,args.repeat,args.fresh)]
    for a,b,c in zip(*runs):
        assert a['seed'] == b['seed'] != c['seed']
        assert a['before'] == b['before']
        assert a['after'] == b['after']
        assert a['scroll'] == b['scroll']
    assert len({row['seed'] for run in runs for row in run}) == 6
    values = [row for run in runs for row in run]
    timings = {k:median(r[k] for r in values) for k in ['open_ms','day_on_ms','day_off_ms']}
    timings['heap_change_bytes'] = median(r['home_heap']-r['base_heap'] for r in values)
    print(json.dumps(dict(code=args.sha,medians=timings,control=runs[0],repeat=runs[1],fresh=runs[2]),indent=2))
