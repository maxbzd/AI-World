"""Check paired coverage and recompute the table from counts. Does not rerun ASR."""
import argparse
import csv
import itertools
import math
from pathlib import Path
import re
import statistics

LAB = Path(__file__).resolve().parents[1] / 'lab/world-v5/51-voice'


def require(test, message):
    if not test:
        raise ValueError(message)


def verify(path):
    texts = (LAB / 'voice-local-lines.tsv').read_text(encoding='utf8').splitlines()
    require(len(texts) == 42, 'wrong size of corpus')
    expected = set(itertools.product(('piper', 'espeak'), ('tiny', 'base'), range(1, 43)))
    sources, groups = {}, {}
    with path.open(encoding='utf8', newline='') as f:
        for pos, row in enumerate(csv.DictReader(f, delimiter='\t'), 2):
            problem = f'inconsistent trial at line {pos}'
            source, model, i = row['source'], row['model'], int(row['line'])
            require((source, model, i) in expected, problem)
            expected.remove((source, model, i))
            lang, text, facts = texts[i - 1].split('\t')
            split = 'dev' if (i - 1) % 14 < 10 else 'control'
            require((lang, split) == (row['lang'], row['split']), problem)
            for k in ('words', 'errors', 'facts', 'missed', 'blocked'):
                row[k] = int(row[k])
            for k in ('audio_ms', 'total_ms', 'asr_ms', 'rss_mib'):
                row[k] = float(row[k])
                require(math.isfinite(row[k]) and row[k] > 0, problem)
            require(row['asr_ms'] < row['total_ms'], problem)
            require(row['words'] == len(re.findall(r'[^\W_]+', text)), problem)
            require(row['facts'] == len(facts.split(';')), problem)
            require(row['errors'] >= 0 and 0 <= row['missed'] <= row['facts'], problem)
            require(row['blocked'] in (0, 1), problem)
            sample = row['pcm_sha256'], row['audio_ms']
            require(re.fullmatch('[0-9a-f]{64}', sample[0]), problem)
            require(sources.setdefault((source, i), sample) == sample, problem)
            groups.setdefault((source, split, model), []).append(row)
    require(not expected, 'incomplete model comparison')
    return groups


def latency(values):
    return f'{statistics.median(values)/1000:.2f}/{sorted(values)[math.ceil(.95*len(values))-1]/1000:.2f}'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('table', nargs='?', type=Path, default=LAB / 'voice-local-trials.tsv')
    for key, rows in verify(parser.parse_args().table).items():
        def total(name, blank=None):
            return sum(r[blank] if blank and r['blocked'] else r[name] for r in rows)

        print(*key, f"WER {total('errors')}/{total('words')}, missed {total('missed')}/{total('facts')},",
              f"all facts {sum(r['missed'] == 0 for r in rows)}/{len(rows)}, blocked {total('blocked')},",
              f"after guard {total('errors','words')} word errors, {total('missed','facts')} missed,",
              f"cold/ASR p50+p95: {latency([r['total_ms'] for r in rows])}s",
              f"{latency([r['asr_ms'] for r in rows])}s, peak RSS {max(r['rss_mib'] for r in rows)} MiB")
