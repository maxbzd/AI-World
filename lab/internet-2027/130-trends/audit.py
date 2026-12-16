"""Independent SQLite reader for the nominated #130 experiment only."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3
import sys


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def scan(path):
    h = hashlib.sha256()
    posts = []
    durations = Counter()
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        rows = db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")
        for row in rows:
            seq, t, kind, subject, payload = row
            h.update(json.dumps(row, ensure_ascii=False).encode() + b'\n')
            if kind != 'action_resolved':
                continue
            event = json.loads(payload)
            for a in event['actions']:
                if a['ok']:
                    durations[a['primitive']['kind']] += a['minutes']
                if 'trend' not in a:
                    continue
                require(len(event['actions']) == 1 and a['ok'] and a['price'] is None,
                        "invalid action envelope")
                stamp = a['trend']
                req = stamp['request']
                require(req['actor'] == subject == event['id'] and req['expected_minute'] == t
                        and req['expected_revision'] + 1 == seq, "actor/sequence/clock")
                require(all(owner == subject for owner, _ in a['effects']), "foreign effect")
                post, mood, skill = [d for _, d in a['effects']]
                require([post['type'], mood['type'], skill['type']] == ['post', 'stat', 'life'],
                        "payment or unexpected effect")
                require(post['text'] == a['primitive']['text'] and post['topic'] == a['primitive']['topic'],
                        "content mismatch")
                cost = 15 + len(post['text']) // 12 + stamp['read_minutes']
                require(cost == a['minutes'], "duration")
                ref = dict(post_id=post['id'], source_seq=seq, at_minute=t, author=subject,
                           version=1, world_id=req['world_id'], channel=req['channel'])
                posts.append(dict(target=ref, title=post['topic'], cost_minutes=cost,
                                  origin=req['origin'], read_minutes=stamp['read_minutes']))
    return posts, h.hexdigest(), durations


def evaluate(directory):
    proofs = json.loads((directory / 'trace.json').read_text())
    works, digest, active = scan(directory / 'world.db')
    controls, control_digest, control = scan(directory / 'without-link.db')
    require(len(works) == 6 and controls == works[:2], "wrong number or control differs")
    require(works[0]['title'] == works[1]['title'] and works[0]['target']['author'] != works[1]['target']['author'],
            "same-title control missing")
    require(len({w['title'] for w in works[2:]}) == 4, "renames missing")
    require([w['origin']['kind'] for w in works] ==
            ['independent', 'independent', 'link', 'remix', 'remix', 'link'], "roles")
    require([w['read_minutes'] for w in works] == [0, 0, 2, 2, 2, 2], "attention")
    require([w['origin']['parent'] for w in works[2:]] ==
            [works[k]['target'] for k in (0, 2, 3, 4)], "broken route")
    refs = [w['target'] for w in works]
    require(len({r['author'] for r in refs[2:]}) == 3 and refs[2]['author'] == refs[5]['author']
            and refs[2]['channel']['app_id'] != refs[5]['channel']['app_id'], "cross-app return")
    require(proofs['minutes'] == sum(w['cost_minutes'] for w in works), "minutes")
    require(proofs['separate']['path'] == [works[1]] and proofs['separate']['phase'] == 'Quiet',
            "merged independent hobby")
    for stage, count, phase, fresh in [('wave', 4, 'Wave', 3), ('saturated', 5, 'Saturated', 0),
                                       ('faded', 5, 'Faded', 0)]:
        row = proofs[stage]
        route = ([works[0]] + works[2:])[:count]
        require(row['path'] == route and row['phase'] == phase, stage)
        now = row['as_of_minute']
        contributors = [x['target'] for x in route[1:]]
        distinct = {c['author'] for c in contributors if now - c['at_minute'] < 3 * 1440}
        crossings = sum(x['target']['channel']['app_id'] != x['origin']['parent']['channel']['app_id']
                        for x in route[1:])
        require(len(distinct) == row['distinct_72h'] and row['new_24h'] == fresh
                and row['crossings'] == crossings and row['remixes'] == 2
                and row['links'] == count - 3, "wrong participation")
    require(proofs['time'] - refs[-1]['at_minute'] == 7 * 1440, "not a full quiet week")
    require(not proofs['rejected']['accepted'] and proofs['without_link']['phase'] == 'Quiet', "negative")
    truth = [0, 1, 0, 0, 0, 0]
    names, direct, full = [], [], []
    titles = [w['title'] for w in works]
    for i, w in enumerate(works):
        names.append(titles.index(titles[i]))
        direct.append(refs.index(w['origin'].get('parent', refs[i])))
        full.append(i if direct[i] == i else full[direct[i]])
    correct = [sum(x == y for x, y in zip(method, truth)) for method in (names, direct, full)]
    require(correct[2] == 6, 'attribution')
    return dict(seed=proofs['seed'], sha256=digest, control_sha256=control_digest,
                title_direct_full=correct, minutes=proofs['minutes'],
                cash_diff=proofs['cash_end'] - proofs['cash_control_end'],
                action_minutes_diff=sum(active.values()) - sum(control.values()),
                leisure_diff=active['leisure'] - control['leisure'])


def main():
    require(len(sys.argv) > 1, 'audit.py RESULTS [RESULTS...]')
    for folder in map(Path, sys.argv[1:]):
        runs = sorted(folder.glob('*-a'))
        require(runs, "no trials")
        for a in runs:
            first = evaluate(a)
            repeat = evaluate(a.with_name(a.name + 'a'))
            require(first == repeat, "A/A mismatch")
            print(json.dumps(first))


if __name__ == '__main__':
    main()
