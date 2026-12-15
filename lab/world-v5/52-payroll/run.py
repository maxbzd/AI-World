"""End-to-end R6 comparison. All DBs, generated probes and patched sources are disposable."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from lab_engine import HERE, ENV, binaries, execute
from pairs import corruption, require, series
from periods import cash_gaps, check_book, projections, summary

RESULTS = HERE / 'results.json'


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def tables(trace, folder):
    projected = list(projections(trace).values())
    ledger = {**trace, 'alternatives': projected, 'cash_gaps': cash_gaps(trace)}
    if folder:
        (folder / f"{trace['seed']}.json").write_text(canonical(ledger) + '\n', encoding='utf-8')
    return digest(ledger)


def exercise(tmp, export, core_tests):
    original, guard = binaries(tmp)
    if core_tests:
        subprocess.run(['cargo', 'test', '--release', '--locked', '-p', 'aiworld-core',
                        '--lib', '--test', 'studio_next', '--test', 'scale_replay',
                        '--test', 'engine', '--', '--test-threads=1'], check=True,
                       env=ENV, cwd=tmp / 'engine')
    results = {'rejected': corruption(original, guard)}
    for mode in ('boundaries', 'contracts'):
        controls = []
        for exe in [original, guard]:
            with tempfile.TemporaryDirectory(prefix='pay52-terms-') as directory:
                controls.append(execute(exe, mode, directory))
        require(controls[0] == controls[1], mode)
        results[mode] = controls[0]
    prior = execute(original, 'new', tmp / 'prior.db', 43011, 24, 180)
    check_book(prior)
    results['prior'] = dict(
        ledger=tables(prior, export),
        payments=[w for w in prior['wages'] if w['person'] == 14 and w['at'][:7] == '2019-02'],
        shadow=[w for w in projections(prior).values()
                if w['person'] == 14 and w['period'] == '2019-01'])
    rows = []
    for trace in series(original, guard):
        row = summary(trace)
        row['ledger'] = tables(trace, export)
        rows.append(row)
    require(len(rows) == 12 and len({r['seed'] for r in rows}) == 12, 'pair count')
    results['pairs'] = rows
    results['totals'] = {k: sum(r[k] for r in rows) for k, v in rows[0].items()
                         if type(v) is int and k != 'seed' and all(k in r and r[k] is not None
                                                                  for r in rows)}
    return results


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true', help='compare, do not modify the reference')
    mode.add_argument('--write', action='store_true', help='replace the local reference')
    parser.add_argument('--ledger', type=Path, help='new directory for synthetic ledger exports')
    parser.add_argument('--core-tests', action='store_true', help='also test the patched core')
    args = parser.parse_args()
    if args.ledger:
        args.ledger.mkdir()
    subprocess.run([sys.executable, '-B', '-m', 'unittest', '-q', 'test_payroll'],
                   check=True, env=ENV, cwd=HERE)
    with tempfile.TemporaryDirectory(prefix='pay52-') as directory:
        result = exercise(Path(directory), args.ledger, args.core_tests)
    print(canonical(result['totals']))
    print('sha256', digest(result))
    if args.write:
        RESULTS.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2,
                                      allow_nan=False) + '\n', encoding='utf-8')
    else:
        expected = json.loads(RESULTS.read_text(encoding='utf-8'))
        if canonical(expected) != canonical(result):
            fields = [key for key in result.keys() | expected.keys()
                      if result.get(key) != expected.get(key)]
            raise SystemExit(f'Differs from {digest(expected)} in {fields}')
        print('Matches reference.')


if __name__ == '__main__':
    main()
