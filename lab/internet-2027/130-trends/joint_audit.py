"""Read both temporary runs. Verify #112 costs and references against #130 effects."""
import json
from pathlib import Path
import sqlite3
import sys

from audit import require, scan


def source_target(ref):
    return {k: v for k, v in ref.items() if k not in ('post_id', 'channel')} | {
        'id': ref['post_id'], 'kind': 'post'
    }


def verify(path, evidence):
    posts, digest, _ = scan(path)
    confirmed = evidence['reloaded']
    require(confirmed and confirmed['path'] == posts and len(posts) == 2, "missing joint path")
    root, end = [w['target'] for w in posts]
    require(confirmed['phase'] == 'Quiet' and confirmed['distinct_72h'] == 1, "one remix is not a wave")
    require(root['channel']['app_id'] != end['channel']['app_id'] and
            posts[1]['origin'] == {'kind': 'remix', 'parent': root}, "wrong attribution")
    require(root['world_id'] == end['world_id'] and root['author'] != end['author'], "sphere")
    receipts = {}
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        rows = db.execute("""SELECT seq,t,subject,payload FROM events
                             WHERE json_extract(payload,'$.effects[0][1].type')='source_receipt'""")
        for seq, time, actor, payload in rows:
            record = json.loads(payload)['effects'][0][1]['record']
            c, e = record['command'], record['effect']
            require(c['actor'] == actor and c['expected_minute'] == time and
                    c['expected_revision'] + 1 == seq and c['world_id'] == root['world_id'], seq)
            receipts[seq] = c, e
        action, = db.execute('SELECT payload FROM events WHERE seq=?', (end['source_seq'],)).fetchone()
    trend = json.loads(action)['actions'][0]['trend']
    read = trend['request']['read_event']
    require(read == evidence['source_read'] and trend['read_minutes'] == 0, "double charge")
    c, e = receipts[read]
    require(c['actor'] == end['author'] and c['target'] == source_target(root) and
            c['expected_minute'] + 2 == end['at_minute'] and c['payload']['kind'] == 'read', "reader")
    reads = [r for r in receipts.values() if r[0]['payload']['kind'] == 'read']
    require(len(reads) == evidence['reads'] and all(
        r['cost_minutes'] == 2 and q['target'] == source_target(root) for q, r in reads), "read price")
    first, = e['source_refs']
    last = evidence['attestation']
    require(root['source_seq'] < first < read < end['source_seq'] < last, "wrong order")
    require(len(receipts) == len(reads) + 2, "unexpected extra receipt")
    for seq, relation, ref in [(first, 'primary', root), (last, 'retelling', end)]:
        claim, result = receipts[seq]
        link = result['link']
        require(claim['target'] == link['target'] == source_target(ref) and
                result['cost_minutes'] == 0 and link['root'] == root['post_id'] and
                link['origin']['relation'] == relation and link['attributed_seq'] == seq, seq)
    require(link['origin']['parent'] == source_target(root), "retelling ancestry")
    return dict(seed=evidence['seed'], sha256=digest, world=root['world_id'],
                seq=[root['source_seq'], first, read, end['source_seq'], last],
                posts_minutes=sum(w['cost_minutes'] for w in posts), reads_minutes=2 * len(reads))


if __name__ == '__main__':
    _, rows, first, second = sys.argv
    scopes = set()
    for line in Path(rows).read_text().splitlines():
        proof = json.loads(line)
        results = [verify(Path(folder, f"{proof['seed']}.db"), proof) for folder in [first, second]]
        require(results[0] == results[1], "A/A mismatch")
        require(results[0]['world'] not in scopes, "world ID reused")
        scopes.add(results[0]['world'])
        print(json.dumps(results[0]))
    require(scopes, "no cases")
