"""Compare an untouched #51 control run with its published synthetic data. No ASR."""
import argparse
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[2] / 'lab/world-v5/51-voice/voice-local-trials.tsv'


def compare(rows):
    with OLD.open(encoding='utf-8') as f:
        references = {int(r['line']): r for r in csv.DictReader(f, delimiter='\t')
                      if (r['source'], r['split'], r['model']) == ('piper', 'control', 'base')}
    seen, changed, diffs = set(), [], []
    for row in rows:
        n = row['n']
        if n in seen or n not in references or row['split'] != 'control' or row['model'] != 'base.awv':
            raise ValueError('unexpected or duplicate row')
        seen.add(n)
        old = references[n]
        if row['pcm'] != old['pcm_sha256']:
            changed.append(n)
        pairs = [('words','words'), ('errors','errors'), ('facts','facts'), ('misses','missed'),
                 ('rejected','blocked')]
        if row['lang'] != old['lang'] or any(row[a] != int(old[b]) for a,b in pairs):
            diffs.append(n)
    if not seen == set(references) or len(seen) != 12:
        raise ValueError('incomplete baseline')
    return dict(PCM_changed=changed, scores_changed=diffs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data', type=Path)
    records = [json.loads(r) for r in parser.parse_args().data.read_text().splitlines()]
    rows = [r for r in records if 'pcm' in r]
    combined, = [r for r in records if r['lang'] == 'all']
    expected = {key: sum(r[key] for r in rows) for key in ('facts','words','misses','errors','rejected')}
    expected.update(n=len(rows), requests=0, exact_facts=sum(r['misses']==0 for r in rows))
    if any(combined[k] != v for k,v in expected.items()):
        raise SystemExit('inconsistent control verdict or unexpected connection')
    print(compare(rows))
    print(combined)
