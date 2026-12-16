"""Reproducible R6 payroll study. All database paths are fresh and private."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile

from checks import regressions
from control import FEB, controls, prior_world
from engine import (BASE, ENV, LAB, ROOT, build, core_tests, execute, fingerprint, require)
from ledger import DAY, validate

PAIRS = [(first+i, n) for first,n in [(71001,24),(71101,120)] for i in range(6)]
OWNER = [(71201,24),(71202,120)]
END = 180*DAY


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))


def sha(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()


def save(path, data):
    with path.open('x', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        f.write('\n')


def reopen(db, reference, multiple, *exes):
    before = fingerprint(db)
    for exe in exes:
        for _ in range(multiple):
            require(execute(exe,'read',db) == reference['state'], 'reopen mismatch')
    require(before == fingerprint(db), 'history changed on read')
    return before


def continuation(exe, db, seed, n, mode, stop, trace, stamp):
    start = execute(exe,'new',db,seed,n,mode,stop)
    require(0 < start['events'] < trace['events'], 'checkpoint')
    second = execute(exe,'resume',db,END)
    require(second == trace and fingerprint(db)==stamp, f'resume mismatch {seed}/{mode}')
    return stop


def interrupted(exe, db, seed, n, trace, stamp):
    # Abort the first external payroll in February. Only a fixture may be instrumented.
    first = execute(exe,'new',db,seed,n,'B',FEB)
    old = fingerprint(db)
    with closing(sqlite3.connect(db)) as c:
        c.execute("CREATE TRIGGER cut BEFORE INSERT ON events WHEN NEW.kind='payday' "
                  "BEGIN SELECT RAISE(ABORT,'pay71-cut'); END")
    p = subprocess.run([str(exe),'resume',str(db),str(END)], cwd=ROOT, env=ENV, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    require(p.returncode != 0 and 'pay71-cut' in p.stderr, 'missing injected interruption')
    require(fingerprint(db)==old and execute(exe,'read',db)==first['state'], 'rollback')
    with closing(sqlite3.connect(db)) as c:
        c.execute('DROP TRIGGER cut')
    require(execute(exe,'resume',db,END)==trace and fingerprint(db)==stamp, 'retry')
    return first['state']


def switch_off(exe, base, db, seed, n):
    at = 95*DAY  # after both April closes
    earlier = execute(exe,'new',db,seed,n,'B',at)
    old = fingerprint(db)
    other = execute(exe,'stop',db,END)
    require(fingerprint(db,earlier['events']) == old, 'lost marked history')
    book = validate(other, at)
    require(any(p['parts'] for p in book['payments']) and
            any(p['parts'] is None for p in book['payments']), 'mixed history')
    return reopen(db, other, 1, exe,base)


def world(tmp,base,lab,seed,n,split=False,output=None):
    print(f'pair {seed} × {n}',flush=True)
    folder = Path(tmp)
    a, off, b = (folder / (key+'.db') for key in ('a','off','b'))
    before = execute(base,'new',a,seed,n,'A',END)
    guard = execute(lab,'new',off,seed,n,'A',END)
    same = reopen(a,before,1,lab)
    require(before==guard and same==fingerprint(off), f'changed when disabled: {seed}')
    after = execute(lab,'new',b,seed,n,'B',END)
    # A date-of-payment rule must not be credited with a different founding cast.
    require(fingerprint(a,1+2*n)==fingerprint(b,1+2*n), 'different cast')
    stamp = reopen(b,after,1,lab,base)
    result = dict(seed=seed, size=n, off_identical=True)
    for mode, trace, h in [('A',before,same),('B',after,stamp)]:
        book = validate(trace,mode)
        result[mode] = dict(state=trace['state'],sha256=h,ledger=sha(book),totals=book['totals'])
        if output:
            save(output/f'{seed}-{mode}.json',dict(trace=trace,book=book))
        if mode == 'B':
            # First reproducible example, not selected by transfer size.
            if book['lost']:
                result['first_exclusion'] = book['lost'][0]
            if book['unresolved']:
                result['unresolved'] = book['unresolved']
        elif book['denied']:
            result['first_suppressed'] = book['denied'][0]
    if split:
        result['split_A'] = continuation(lab, folder/'resume-a.db',seed,n,'A',90*DAY,before,same)
        result['split_B'] = continuation(lab, folder/'resume-b.db',seed,n,'B',FEB+3*DAY,after,stamp)
        result['mode_off'] = switch_off(lab,base,folder/'stop.db',seed,n)
        result['aborted'] = interrupted(lab,folder/'cut.db',seed,n,after,stamp)
    return result


def series(tmp,base,lab,owner,output):
    worlds = OWNER if owner else PAIRS
    rows = []
    for i,(seed,n) in enumerate(worlds):
        with tempfile.TemporaryDirectory(dir=tmp) as folder:
            rows.append(world(folder,base,lab,seed,n,owner or i in (0,6),output))
    require(len({r['seed'] for r in rows})==len(worlds),'incomplete series')
    totals = {}
    for mode in ('A','B'):
        columns = set().union(*(r[mode]['totals'] for r in rows))
        totals[mode] = {k:sum(r[mode]['totals'].get(k,0) for r in rows) for k in columns}
    return dict(rows=rows,totals=totals)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    for key in ('quick','check','owner','measure','tests'):
        group.add_argument('--'+key, action='store_true')
    parser.add_argument('--output', type=Path, help='new results directory')
    parser.add_argument('--export', action='store_true', help='include full synthetic exports')
    parser.add_argument('--legacy', type=Path, help='clean #52 checkout at 007c5ebb')
    args = parser.parse_args()
    require(args.output or not (args.measure or args.export), 'provide a new output directory')
    require(not subprocess.check_output(['git','diff','--name-only',BASE,'--', 'Cargo.toml',
                 'Cargo.lock','core','app','server','data'],cwd=ROOT), 'use a clean #71 checkout')
    if args.output:
        args.output.mkdir()
    with tempfile.TemporaryDirectory(prefix='pay71-') as folder:
        tmp = Path(folder)
        if args.tests:
            core_tests(tmp)
            return
        base = build(tmp,'base')
        lab = build(tmp,'lab')
        cases, traces = controls(tmp,base,lab)
        data = dict(controls=cases,regressions=regressions(traces))
        if args.legacy:
            legacy = prior_world(args.legacy,tmp,lab)
            print('Legacy',encode(legacy))
            if args.output:
                save(args.output/'legacy.json',legacy)
        if args.export:
            save(args.output/'fixtures.json',traces)
        print('controls:',len(cases['date_cases']),'people,',
              sum(len(cases[m]['corrupt']) for m in ('A','B')),'damaged files,',
              len(data['regressions']),'negative ledger checks')
        if not args.quick:
            data.update(series(tmp,base,lab,args.owner,args.output if args.export else None))
            print(encode(data['totals']))
        name = 'owner.json' if args.owner else 'quick.json' if args.quick else 'results.json'
        if args.output:
            save(args.output/name,data)
        print(name,sha(data))
        if args.check or args.owner:
            saved = json.loads((LAB/name).read_text(encoding='utf-8'))
            require(encode(saved)==encode(data),f'differs from {sha(saved)}')
            print('Matches reference.')


if __name__ == '__main__':
    main()
