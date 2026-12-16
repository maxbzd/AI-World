"""Independent reader of closed synthetic scenario saves, not game code."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys


def journal(path):
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        return list(db.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'))


def inspect(folder):
    trace = json.loads((folder / 'trace.json').read_text())
    seed = trace['seed']
    if trace['world_id'] != f'sim-{seed}':
        raise ValueError('wrong world')
    rows = journal(folder / 'world.db')
    other = journal(folder / 'not-delivered.db')
    absent = journal(folder / 'no-publication.db')
    assert len(absent) == 33 and absent == rows[:33]
    assert len(other) == 85 and other[:83] == rows[:83]

    def audit(series, with_delivery):
        facts, delivered, choices = {}, {}, {}
        publications, origins, free_after = {}, {}, {}
        requests = set()
        minutes = 0
        for seq, time, kind, actor, raw in series[33:]:
            item = json.loads(raw)
            assert item['type'] == kind and item['id'] == actor
            action = item.get('actions', [{}])[0]
            effects = action.get('effects', item.get('effects', []))
            assert effects and all(owner == actor for owner, _ in effects)
            assert time >= free_after.get(actor, 0)
            if action.get('primitive', {}).get('kind') == 'post':
                post = effects[0][1]
                assert post['type'] == 'post' and action['ok']
                assert post['text'] == action['primitive']['text']
                publications[seq] = (actor, time, post['id'])
                cost = action['minutes']
            else:
                receipt = effects[-1][1]
                assert receipt['type'] == 'source_receipt'
                r = receipt['record']
                c, e = r['command'], r['effect']
                assert r['payload_version'] == 1 and c['actor'] == actor
                assert seq == c['expected_revision'] + 1 and time == c['expected_minute']
                assert c['request_id'] not in requests
                requests.add(c['request_id'])
                target = c['target']
                assert c['world_id'] == trace['world_id'] == target['world_id']
                assert target['kind'] == 'post' and target['version'] == 1
                assert publications[target['source_seq']] == (
                    target['author'], target['at_minute'], target['id'])
                assert target['at_minute'] <= time and target['source_seq'] < seq
                cost = e['cost_minutes']
                refs = e['source_refs']
                operation = c['payload']['kind']
                if operation == 'attribute':
                    link = e['link']
                    assert actor == target['author'] and cost == 0
                    assert link['target'] == target and link['attributed_seq'] == seq
                    assert link['attributed_minute'] == time and target['id'] not in origins
                    origin = c['payload']['origin']
                    if origin['relation'] == 'primary':
                        root, edition, support = target['id'], seq, origin['supports']
                        assert refs == [target['source_seq']]
                    else:
                        parent = origin.get('parent', origin.get('claim'))
                        previous = origins[parent['id']]
                        assert previous['target'] == parent
                        assert refs == [target['source_seq'], previous['attributed_seq']]
                        base, revision, stance = facts[previous['attributed_seq']]
                        if origin['relation'] == 'witness':
                            root, edition, support = target['id'], seq, origin['supports']
                        elif origin['relation'] == 'correction':
                            assert actor == parent['author']
                            root, edition, support = base, seq, origin['supports']
                        else:
                            assert origin['relation'] in ('quote', 'retelling')
                            assert previous['attributed_seq'] in delivered[actor].values()
                            root, edition, support = base, revision, stance
                    assert link['root'] == root and link['supports'] is support
                    facts[seq] = root, edition, support
                    origins[target['id']] = link
                elif operation == 'read':
                    assert refs == [origins[target['id']]['attributed_seq']] and cost == 2
                    delivered.setdefault(actor, {})[seq] = refs[0]
                else:
                    assert operation == 'decide'
                    best = {}
                    for read, paper in delivered[actor].items():
                        root, edition, support = facts[paper]
                        if root not in best or edition > best[root][0]:
                            best[root] = edition, read, support
                    assert refs == [v[1] for v in best.values()]
                    score = (1 + sum(v[2] for v in best.values())) * 100 // (2 + len(best))
                    assert score == e['opinion']['index']
                    follows = [d['target'] for _, d in effects if d['type'] == 'follow']
                    assert follows == ([20] if score > 50 else [])
                    assert cost == (2 if follows else 1)
                    choices[actor] = score
            free_after[actor] = time + cost
            minutes += cost
        assert choices == {14: 66, 15: 33 if with_delivery else 66}
        assert 16 not in delivered
        return minutes

    return dict(seed=seed, minutes=audit(rows[:86], True), omit_minutes=audit(other, False),
                total=len(rows), sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest())


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without -O; assertions are required')
    count = 0
    for root in map(Path, sys.argv[1:]):
        for path in sorted(root.glob('*-a')):
            result = inspect(path)
            assert result == inspect(path.with_name(path.name + 'a'))
            print(json.dumps(result))
            count += 1
    if not count:
        raise RuntimeError('No experiment results found')
