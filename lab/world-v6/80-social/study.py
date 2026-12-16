"""Paired worlds and provenance checks. Run with Python 3 from the repository root.
Nothing here creates scripted authors or uses player saves; observers die with each run.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import sqlite3
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

DAY = 1440
END = 90 * DAY
SAMPLE = 60
TARGET = Path(os.environ.get('CARGO_TARGET_DIR', 'target')) / 'release'
EXAMPLE = TARGET / 'examples' / 'social80'
CLI = TARGET / 'aiworld'
HERE = Path(__file__).resolve().parent


def journal(db):
    with sqlite3.connect(f'file:{db}?immutable=1', uri=True) as c:
        return c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()


def digest(items):
    return hashlib.sha256(json.dumps(items, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def launch(seed, mode, *extra):
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / 'test.db'
        out = subprocess.check_output([EXAMPLE, db, str(seed), str(SAMPLE), '90', *map(str, extra)],
                                      env=dict(os.environ, AIWORLD_SOCIAL=mode))
        obs = [json.loads(line) for line in out.splitlines()]
        rows = journal(db)
        assert rows and rows[0][2] == 'world_created'
        return rows, obs


def stock_routes(db, reader, author):
    out = subprocess.check_output([EXAMPLE, db, 'trace', str(reader), str(author)])
    return [json.loads(line) for line in out.splitlines()]


def collect(seed, mode, rows, obs):
    stats = Counter()
    posts, follows, counts = {}, {}, Counter()
    regular = []
    for seq, at, _, _, payload in rows:
        ev = json.loads(payload)
        effects = list(ev.get('effects', []))
        if ev['type'] == 'payday':
            stats['wages_minor'] += ev['amount_minor']
        for a in ev.get('actions', []):
            if not a['ok']:
                continue
            effects.extend(a['effects'])
            p = a['primitive']
            if p['kind'] == 'meet' and any(i == p['who'] for i, _ in a['effects']):
                stats['meetings'] += 1
            if p['kind'] == 'spend_time' and p['activity'] == 'sleep':
                stats['rest_min'] += a['minutes']
            if src := a.get('follow_origin'):
                pid, reader, author = src['post'], ev['id'], src['author']
                post = posts[pid]
                assert src['reader'] == reader != author == post['author']
                assert [reader, {'type': 'follow', 'target': author}] in a['effects']
                assert p == {'kind': 'follow', 'who': author} and post['at'] == src['published']
                assert post['seq'] < seq and post['at'] <= src['week'] < at and at <= END
                key = (reader, author)
                assert key not in follows
                follows[key] = dict(src, at=at, seq=seq, return7=None, return30=None)
            elif p['kind'] == 'follow':
                regular.append(dict(reader=ev['id'], author=p['who'], seq=seq, at=at))
        for who, effect in effects:
            kind = effect['type']
            if kind == 'post':
                pid = effect['id']
                assert pid not in posts
                posts[pid] = dict(id=pid, seq=seq, at=at, author=who, likes=effect['likes'],
                                  topic=effect['topic'], audience_before=counts[who])
                counts[who] += effect['new_followers']
            elif kind == 'follow':
                counts[effect['target']] += 1
            elif kind == 'life':
                rec = effect['record']
                if rec['change'] == 'week':
                    stats['work_days'] += sum(label.startswith('Работа') for _, label in rec['days'])
                if rec['change'] == 'session':
                    entry = rec['entry']
                    activity = entry['activity']
                    if activity == 'work':
                        stats['work_practice_min'] += entry['minutes']
                    elif activity == 'sleep':
                        stats['rest_min'] += entry['minutes']
                    elif activity in {'games', 'walk', 'sport', 'series', 'party', 'book'}:
                        stats['hobby_min'] += entry['minutes']
                if rec['change'] == 'calendar' and rec.get('attended') and who < rec['other']:
                    stats['meetings'] += 1
    reads = Counter()
    exposed = set()
    opened = set()
    read = set()
    topics = Counter()
    by_decision = {}
    paired = []
    seen = set()
    for o in obs:
        key = (o['reader'], o['week'])
        assert key not in by_decision
        by_decision[key] = o
        slot = o['recommendation']
        feed = o['following'] + ([slot] if slot else [])
        assert len(feed) <= 5 and len(feed) == len({posts[x]['author'] for x in feed})
        assert all(posts[x]['at'] <= o['week'] and posts[x]['author'] != o['reader'] for x in feed)
        stats['available'] += len(feed)
        stats['rec'] += int(bool(slot))
        exposed.update(feed)
        if o['opened']:
            opened.update(feed)
            stats['opened'] += len(feed)
            stats['rec_opened'] += int(bool(slot))
        if not o['read']:
            assert not o['requested'] and not o['minutes']
            continue
        pid = o['read']
        assert pid in feed and o['opened'] and (o['reader'], pid) not in seen
        seen.add((o['reader'], pid))
        stats['minutes'] += o['minutes']
        assert 2 <= o['minutes'] <= 6
        stats['rec_read'] += int(slot == pid)
        read.add(pid)
        post = posts[pid]
        reads[post['author']] += 1
        topics[post['topic']] += 1
        src = follows.get((o['reader'], post['author']))
        if o['requested']:
            assert src and src['post'] == slot == pid and o['week'] == src['week']
            assert o['start'] + o['minutes'] == src['at']
        if src and pid != src['post'] and post['at'] > src['at'] and pid in o['following']:
            for n in [7, 30]:
                field = 'return' + str(n)
                if src[field] is None and src['at'] + n * DAY <= o['start'] <= END:
                    src[field] = dict(post=pid, seq=post['seq'], start=o['start'])
    assert len(follows) == sum(o['requested'] for o in obs)
    for src in follows.values():
        o = by_decision[src['reader'], src['week']]
        if src['return7'] and o['alternatives'] > 0:
            paired.append(src)
    authors = {p['author'] for p in posts.values()}
    new = {pid for pid, p in posts.items() if p['audience_before'] == 0}
    cold = lambda group: len({posts[x]['author'] for x in group & new})
    top = sum(v for _, v in reads.most_common(math.ceil(len(authors) / 10)))
    metric = dict(seed=seed, mode=mode, authors=len(authors), posts=len(posts),
                  available_posts=len(exposed), opened_posts=len(opened), read_posts=len(read),
                  converting_posts=len({s['post'] for s in follows.values()}),
                  slots=len(obs), available=stats['available'], opened=stats['opened'],
                  reads=reads.total(), minutes=stats['minutes'], rec=stats['rec'],
                  rec_opened=stats['rec_opened'], rec_read=stats['rec_read'], follows=len(follows),
                  ordinary=len(regular), cold=cold(new), cold_exposed=cold(exposed),
                  cold_read=cold(read), cold_followed=cold({s['post'] for s in follows.values()}),
                  top_reads=top, topics=len(topics),
                  entropy=round(-sum(v / reads.total() * math.log2(v / reads.total()) for v in topics.values()), 4))
    for n in [7, 30]:
        metric[f'eligible{n}'] = sum(s['at'] <= END - n * DAY for s in follows.values())
        metric[f'return{n}'] = sum(bool(s[f'return{n}']) for s in follows.values())
    for k in ['work_days', 'work_practice_min', 'wages_minor', 'rest_min', 'meetings', 'hobby_min']:
        metric[k] = stats[k]
    metric.update(initial=digest(rows[:SAMPLE + 1]), journal=digest(rows), observations=digest(obs))
    return metric, dict(follows=follows, paired=paired, posts=posts, decisions=by_decision,
                        read=read, regular=regular)


def table(path, entries):
    with path.open('w', encoding='utf8', newline='') as f:
        out = csv.DictWriter(f, fieldnames=list(entries[0]), lineterminator='\n')
        out.writeheader()
        out.writerows(entries)


def selection(results):
    def rank(m):
        rows = [r for r in results if r['mode'] == m]
        return sum(r['return7'] for r in rows), -sum(r['top_reads'] for r in rows) / sum(r['reads'] for r in rows)
    return max('ABC', key=rank)


def report(entries):
    for mode in ['OFF', 'A', 'B', 'C']:
        group = [r for r in entries if r['mode'] == mode]
        print(mode, {k: sum(r[k] for r in group) for k in group[0]
                     if k not in ['seed', 'mode', 'initial', 'journal', 'observations']}, flush=True)
        print('return7', [r['return7'] for r in group], flush=True)


def series(first):
    seeds = range(first, first + 12)
    entries = []
    primary = {}
    for mode in ['OFF', 'A', 'A2', 'B', 'C']:
        print(first, mode, flush=True)
        for seed in seeds:
            key = mode[0] if mode == 'A2' else mode
            row, _ = collect(seed, key, *launch(seed, key))
            if mode == 'A2':
                assert row == primary[seed], seed
                continue
            if mode == 'A':
                primary[seed] = row
            entries.append(row)
    for seed in seeds:
        assert len({r['initial'] for r in entries if r['seed'] == seed}) == 1
    report(entries)
    return entries


def pair(winner):
    for seed in range(80101, 80113):
        main, facts = collect(seed, winner, *launch(seed, winner))
        if not facts['paired']:
            continue
        src = facts['paired'][0]
        key = (src['reader'], src['week'])
        alt, others = collect(seed, winner, *launch(seed, winner, *key, src['post']))
        before = facts['decisions'][key]
        after = others['decisions'][key]
        assert after['recommendation'] and after['recommendation'] != src['post']
        assert before['following'] == after['following'] and before['start'] == after['start']
        assert facts['posts'][src['post']] == others['posts'][src['post']]
        def routes(run):
            reader, author = src['reader'], src['author']
            return dict(normal=[f for f in run['regular'] if (f['reader'], f['author']) == (reader, author)],
                        via_post=run['follows'].get((reader, author)),
                        later_recommendations=[dict(week=w, post=o['recommendation'], opened=o['opened'],
                                                    read=o['read'] == o['recommendation'])
                            for (r, w), o in run['decisions'].items() if w > key[1] and r == reader
                            and o['recommendation'] and run['posts'][o['recommendation']]['author'] == author])
        ignored = next(o for o in facts['decisions'].values()
                       if o['opened'] and o['recommendation'] and not o['read'])
        unfollowed = {p for p in facts['posts'] if not any(s['post'] == p for s in facts['follows'].values())}
        popular = max((facts['posts'][p] for p in unfollowed), key=lambda p: (p['likes'], p['id']))
        shown = [o for o in facts['decisions'].values() if o['recommendation'] == popular['id']]
        reach = dict(recommended=len(shown), feed_opened=sum(o['opened'] for o in shown),
                     read_as_recommendation=sum(o['read'] == popular['id'] for o in shown))
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / 'counter.db'
            subprocess.check_call([EXAMPLE, db, str(seed), str(SAMPLE), '90', *map(str, key), str(src['post'])],
                                  stdout=subprocess.DEVNULL, env=dict(os.environ, AIWORLD_SOCIAL=winner))
            assert digest(journal(db)) == alt['journal']
            other_views = [v for v in stock_routes(db, src['reader'], src['author']) if v['t'] >= src['week']]
        possibilities = dict(reflections=len(other_views),
                             ordinary_neighbor=[v['seq'] for v in other_views if v['nearby'] and v['room']],
                             stock_popular=[v['seq'] for v in other_views if v['stock_trending']])
        return dict(seed=seed, mode=winner, before=before, after=after, other_views=possibilities,
                    source=facts['posts'][src['post']], alternative=others['posts'][after['recommendation']],
                    main=routes(facts), removed=routes(others), ignored=ignored,
                    ignored_post=facts['posts'][ignored['recommendation']], popular_without_follow=popular,
                    popular_slots=reach, journal=main['journal'], counterfactual=alt['journal'])
    return None


def checks(base):
    with tempfile.TemporaryDirectory() as folder:
        if base:
            hashes = []
            for i, cli in enumerate([base, CLI]):
                db = Path(folder) / f'{i}.db'
                env = dict(os.environ, AIWORLD_SOCIAL='OFF')
                for arg in [['new', '--seed', '80000', '--residents', '60'],
                            ['run', '--days', '90', '--parallel', '0']]:
                    subprocess.check_call([cli, *arg, '--db', db], env=env, stdout=subprocess.DEVNULL)
                rows = journal(db)
                hashes.append(digest(rows))
                if i == 0:
                    subprocess.check_call([EXAMPLE, db, 'validate'])
                    early = next(v for v in stock_routes(db, 53, 34) if v['seq'] == 131)
                    assert early['stock_trending'] and early['t'] < 1489
                    print('Base: legacy future feed at #131', early)
                    view = next(v for v in stock_routes(db, 3, 34) if v['seq'] == 142)
                    assert view['stock_trending'] and not view['nearby']
                    print('Base: post #1 from #34 available to #3', view)
            assert hashes[0] == hashes[1]
            print('OFF/base 80000', len(rows), hashes[0], flush=True)
        for mode in ['OFF', 'A', 'B', 'C']:
            rows, obs = launch(80003, mode)
            resumed = launch(80003, mode, 'split')
            assert (rows, obs) == resumed, mode
            print('resume', mode, len(rows), digest(rows), flush=True)
        db = Path(folder) / 'tamper.db'
        subprocess.check_call([EXAMPLE, db, '80003', '60', '90'], env=dict(os.environ, AIWORLD_SOCIAL='C'),
                              stdout=subprocess.DEVNULL)
        subprocess.check_call([EXAMPLE, db, 'validate'])
        seq, raw = next((seq, payload) for seq, _, _, _, payload in journal(db) if '"follow_origin"' in payload)
        damaged = json.loads(raw)
        damaged['actions'][0]['follow_origin']['post'] += 1
        with sqlite3.connect(db) as c:
            c.execute('update events set payload=? where seq=?', (json.dumps(damaged), seq))
        bad = subprocess.run([EXAMPLE, db, 'validate'], capture_output=True)
        assert bad.returncode and 'источник подписки' in bad.stderr.decode()
        print('Rejected post ID substitution at', seq)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('step', choices=['main', 'holdout', 'prospective', 'checks', 'pair'])
    ap.add_argument('--base')
    ap.add_argument('--output', type=Path, default=HERE)
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.step == 'checks':
        checks(args.base)
    elif args.step == 'pair':
        proof = pair('C')  # locked in SELECTION.md, not chosen anew from replications
        (args.output / 'pair.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2) + '\n')
    else:
        rows = series({'main':80101, 'holdout':80201, 'prospective':80501}[args.step])
        table(args.output / (args.step + '.csv'), rows)
        if args.step == 'main':
            print('Main-series ranking only; see SELECTION.md for frozen choice:', selection(rows))
