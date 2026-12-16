"""CPU experiment. No HTTP, no model download and no connection to R6."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import random
import resource
import subprocess
import tempfile
from time import perf_counter

import numpy as np

from corpus import DIGEST, load, validate, vote
from heads import SHA05, classify, fingerprint, fit_all
from score import choose, replay

UNRESOLVED = (
    'Врач мечтает о спокойной жизни.',  # no occupational choice
    'Не хочет открывать своё дело.',  # a negative is not a goal
    'Хочет одновременно работать в штате и владеть фирмой.',  # multiple
    'Хочет получать оклад и не хочет получать оклад.',  # contradiction
)
TIMEOUT = 600  # seconds per process


def digest(path):
    with path.open('rb') as src:
        return hashlib.file_digest(src, 'sha256').hexdigest()


def check_model(path):
    if digest(path) != SHA05:
        raise ValueError('wrong model: expected Qwen2.5 0.5B Instruct Q4_K_M from #45')


def prompts(pairs):
    return [line for p in pairs for line in p.prompts()]


def extract(cmd, texts):
    if not texts or any(not t.strip() or not t.isprintable() or '<|' in t
                        or len(t.encode('utf8')) > 1024 for t in texts):
        raise ValueError('expected short single-line examples without template markers')
    indices = list(range(len(texts)))
    random.Random(63).shuffle(indices)
    payload = ''.join(texts[i] + '\n' for i in indices).encode('utf8')
    proc = subprocess.run(cmd, input=payload, capture_output=True, timeout=TIMEOUT, check=True)
    if len(proc.stdout.splitlines()) != len(texts):
        raise ValueError('unexpected output line count')
    matrix = np.loadtxt(io.BytesIO(proc.stdout), ndmin=2, comments=None)
    if matrix.shape != (len(texts), 899) or not np.isfinite(matrix).all():
        raise ValueError('truncated or invalid output')
    return matrix[np.argsort(indices)]


def benchmark(cmd, extra=()):
    started = perf_counter()
    check_model(cmd[1])
    train = load('train')
    start = perf_counter()
    train_matrix = extract(cmd, prompts(train))
    training_start = perf_counter()
    heads = fit_all(train_matrix, train)
    trained = perf_counter()
    # No held-out labels, texts or features are inputs to the optimizer.
    held = load('holdout')
    validate(train + held)
    probes = [*UNRESOLVED, *extra]
    texts = prompts(held)
    test_start = perf_counter()
    matrix = extract(cmd, texts + probes)
    finish = perf_counter()
    scores = classify(matrix, heads)
    rows = []
    for i in range(len(texts)):
        p = held[i // 2]
        rows.append({'id': p.family + p.want, 'variant': i % 2,
                     **{name: logits[i].tolist() for name, logits in scores.items()}})
    diagnostic = []
    for i, text in enumerate(probes, start=len(texts)):
        diagnostic.append({'text': text, 'rules': vote(text),
                           **{name: choose(z[i]) for name, z in scores.items()}})
    check_model(cmd[1])
    data = {
        'sha256_model': SHA05,
        'sha256_extractor': digest(cmd[0]),
        'sha256_data': DIGEST,
        'sha256_parameters': {n: fingerprint(w) for n, w in heads.items()},
        'train_texts': len(train_matrix),
        'test_texts': len(texts),
        'unscored': diagnostic,
        'rows': rows,
    }
    data['result'] = replay(data)
    data['resources'] = {
        'platform': platform.system() + '-' + platform.machine(),
        'python': platform.python_version(), 'numpy': np.__version__,
        'parent_peak_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'extract_peak_kib': resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        'train_extraction_s': round(training_start - start, 3),
        'training_all_heads_s': round(trained - training_start, 3),
        'test_and_probes_extraction_s': round(finish - test_start, 3),
        'wall_s': round(perf_counter() - started, 3),
    }
    return data


def publish(out, data):
    # Same-filesystem link gives readers either a complete new report or nothing.
    with tempfile.TemporaryDirectory(prefix='.report-', dir=out.parent) as folder:
        path = Path(folder) / 'new.json'
        with path.open('x', encoding='utf8') as f:
            def dump(value, indent=None):
                return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=indent)

            f.write('{\n')
            for key, value in data.items():
                if key != 'rows':
                    f.write(f'{dump(key)}: {dump(value, 2)},\n')
            f.write('"rows":[\n')
            f.write(',\n'.join(dump(row) for row in data['rows']))
            f.write('\n]}\n')
        os.link(path, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('extractor', 'gguf', 'libs', 'report'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--probe', action='append', default=[],
                        help='extra made-up sentence; stored in the report, never scored')
    args = parser.parse_args()
    if platform.system() != 'Linux':
        parser.error('Linux required for peak RSS and report commit')
    if os.path.lexists(args.report):
        parser.error('report already exists')
    cmd = [p.resolve(strict=True) for p in (args.extractor, args.gguf, args.libs)]
    data = benchmark(cmd, args.probe)
    publish(args.report, data)
    for section in ('result', 'unscored', 'resources'):
        print(json.dumps(data[section], ensure_ascii=False))


if __name__ == '__main__':
    main()
