"""Real Desktop HTTP/WS and native scale_bench. Run on Linux, outside the player's data."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import os
import resource
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from websockets.sync.client import connect

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[2]
sys.path.insert(0, str(ROOT / 'lab/world-v5/53-scale'))
from desktop import check, session, elapsed, create_world, limits
from measure import audit, db_size
from stream import run

VARIANTS = ('A', 'B', 'W', 'BW')
SIZES = (150, 500, 1000)
SEEDS = (72011, 72012, 72013)


def encoded(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':')).encode() + b'\n'


def journal(db):
    proof = audit(db)
    return dict(raw_sha=proof['events'], decision_sha=proof['decisions'],
                rows=sum(proof['counts'].values()), actions=sum(proof['actions'].values()))


def example(db):
    """Short cause trace; leave complete private payloads in the disposable world."""
    last = {}
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as c:
        rows = c.execute("SELECT seq,t,kind,subject,payload FROM events "
                         "WHERE kind IN ('reflected','action_resolved') ORDER BY seq")
        for seq, minute, kind, who, raw in rows:
            payload = json.loads(raw)
            if kind == 'reflected':
                last[who] = seq, payload['intents']
                continue
            if who not in last or payload['intent'] not in last[who][1]:
                continue
            for action in payload['actions']:
                if action['ok'] and action['effects']:
                    return dict(reflected=last[who][0], resolved=seq, t=minute, subject=who,
                                intent=payload['intent'][:160], action=action['primitive']['kind'],
                                minutes=action['minutes'],
                                effects=[[target, delta['type']] for target, delta in action['effects']])
    raise ValueError('no fulfilled intent with effects')


def desktop(folder, variant, size, seed, data, cross):
    with session(folder / variant, data) as (call, base):
        wid, create = create_world(call, size, seed)
        ws_url = base.replace('http:', 'ws:') + '/ws'
        with connect(ws_url, proxy=None, compression=None, max_size=64 << 20) as ws, ThreadPoolExecutor(1) as pool:
            def read():
                return json.loads(ws.recv(timeout=120))
            msg = read()
            check(msg['type'] == 'hello' and msg['last_seq'] > 0, 'no WS cursor')
            start = cursor = msg['last_seq']
            stream = sha256()
            timings, pages, snapshots = [], [], []
            for day, steps in [(1, 1), (31, 30)]:
                future = pool.submit(run, call, steps)
                check(read()['type'] == 'run_started', 'no start')
                count = 0
                msg = read()
                while msg['type'] == 'events':
                    check(0 < len(msg['events']) <= 500, 'bad page')
                    for event in msg['events']:
                        cursor += 1
                        check(event['seq'] == cursor, 'missing, repeated or reordered event')
                        stream.update(encoded(event))
                    check(msg['last_seq'] == cursor, 'wrong cursor')
                    count += 1
                    msg = read()
                check(count and msg['type'] == 'state', 'missing events or state')
                done = read()
                response, latency = future.result()
                check(done['type'] == 'run_finished' and done['stats'] == response['stats'], 'bad end')
                world = call('/api/world')
                check(world == msg['world'] and world['now_minutes'] == day * 1440, 'wrong snapshot')
                snapshots.append(sha256(encoded({k: v for k, v in world.items() if k != 'world_id'})).hexdigest())
                head = call(f'/api/events?after={cursor}&limit=1')
                check(head['head_seq'] == cursor and not head['events'], 'missing tail')
                timings.append(latency)
                pages.append(count)
                check(sum(p.stat().st_size for p in data.rglob('*') if p.is_file()) <= 512 << 20, 'disk budget')
            rss = call.peak_rss()
    db, = data.rglob('world.db')
    before = journal(db)
    check(cursor == before['rows'], 'WS/raw length mismatch')
    proof = dict(**before, ws_sha=stream.hexdigest(), start=start, snapshots=snapshots,
                 digest=world['digest'], example=example(db))
    opener = {'A': 'BW', 'BW': 'A'}[variant] if cross else variant
    with session(folder / opener, data) as (call, base):
        t = time.perf_counter_ns()
        call(f'/app/api/worlds/{wid}/open', {})
        replay = call('/api/world')
        opened = elapsed(t)
        check(world == replay, 'restart changed state')
        opened_rss = call.peak_rss()
        if cross:
            run(call, 1)
            resumed = call('/api/world')
            check(resumed['now_minutes'] == 32 * 1440, 'failed to resume')
            proof['resumed_digest'] = resumed['digest']
        check(call('/app/api/world/close', {})['ok'], 'cannot close idle world')
    after = journal(db)
    if cross:
        proof['resumed_journal'] = after
    else:
        check(before == after, 'replay changed log')
    return dict(create_us=create, first_us=timings[0], month_us=sum(timings), pages=pages,
                open_us=opened, rss_kib=rss, open_kib=opened_rss, proof=proof)


def engine(folder, variant, size, seed, data):
    db = data / 'world.db'
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('AIWORLD_')}

    def invoke(*flags):
        raw = subprocess.check_output([folder / ('core-' + variant), '--db', db, *flags],
                                      cwd=ROOT, timeout=180, env=env, preexec_fn=limits)
        check(db_size(db) <= 512 << 20, 'disk budget')
        return [json.loads(line) for line in raw.splitlines()]

    start, first, end = invoke('--seed', str(seed), '--people', str(size), '--days', '31')
    check(first['day'] == 1 and end['day'] == 31 and end['state']['now'] == 31 * 1440, 'wrong clock')
    before = journal(db)
    replay, = invoke('--reopen', '--days', '0')
    check(end['state'] == replay['state'] and before == journal(db), 'replay divergence')
    check(end['state']['events'] == before['rows'], 'engine/raw length mismatch')
    proof = dict(**before, state=end['state'], first=first['state']['world'])
    return dict(create_us=start['us'], first_us=first['us'], month_us=end['us'],
                open_us=replay['us'], rss_kib=end['peak_kib'], open_kib=replay['peak_kib'], proof=proof)


def cpu():
    # Wall time, machine busy time excluding idle/iowait, this job (including waited-for children).
    ticks = list(map(int, Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
    hz = os.sysconf('SC_CLK_TCK')
    busy = (sum(ticks[:3]) + ticks[5] + ticks[6]) / hz
    own = [resource.getrusage(x) for x in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    return time.monotonic(), busy, sum(r.ru_utime + r.ru_stime for r in own), ticks[7]/hz


def matrix(folder, sizes, seeds, variants, modes, cross=False):
    for i, seed in enumerate(seeds):
        for j, n in enumerate(sizes):
            offset = (i + j) % len(variants)
            order = variants[offset:] + variants[:offset]
            for mode in modes:
                reference = None
                for v in order:
                    with TemporaryDirectory(prefix='aw72-') as tmp:
                        data = Path(tmp).resolve()
                        check(shutil.disk_usage(data).free > 640 << 20, 'low disk reserve')
                        a = cpu()
                        row = (desktop(folder, v, n, seed, data, cross) if mode == 'desktop'
                               else engine(folder, v, n, seed, data))
                        wall, busy, own, stolen = [x - y for x, y in zip(cpu(), a)]
                    if reference is None:
                        reference = row['proof']
                    check(reference == row['proof'], (mode, seed, n, v, 'divergence', reference, row['proof']))
                    print(json.dumps(dict(mode=mode, seed=seed, n=n, variant=v, cross=cross,
                                          other_cores=round((busy-own)/wall, 2),
                                          stolen_cores=round(stolen/wall, 2), **row),
                                     separators=(',', ':')), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--sizes', type=int, nargs='+', choices=SIZES, default=SIZES)
    parser.add_argument('--seeds', type=int, nargs='+', default=SEEDS)
    parser.add_argument('--variants', nargs='+', choices=VARIANTS, default=VARIANTS)
    parser.add_argument('--modes', nargs='+', choices=['engine', 'desktop'], default=['engine', 'desktop'])
    parser.add_argument('--cross', action='store_true', help='A and BW open and continue each other’s saves')
    a = parser.parse_args()
    if a.cross:
        a.modes, a.variants = ['desktop'], ['A', 'BW']
    matrix(a.folder.resolve(), a.sizes, a.seeds, a.variants, a.modes, a.cross)
