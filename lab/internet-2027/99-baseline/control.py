"""Independent acceptance oracles for a known host scenario and a synthetic contract."""
import json
from copy import deepcopy

from desktop import require


def integer(x):
    # JSON true compares equal to 1 in Python; floats must not pass as amounts/IDs.
    require(type(x) is int, 'integer')
    return x


def same(a, b, field):
    """Closed projection: denied payloads must omit secret keys, not just hide their text."""
    if isinstance(b, dict):
        require(type(a) is dict and a.keys() == b.keys(), field)
        for key, value in b.items():
            same(a[key], value, field)
    elif isinstance(b, list):
        require(type(a) is list and len(a) == len(b), field)
        for observed, value in zip(a, b):
            same(observed, value, field)
    else:
        require(type(a) is type(b) and a == b, field)


def history(trace):
    """Read only #93's documented eight-command legacy trace, not its verifier."""
    base = trace['first']
    links = trace['links']
    require(trace['age'] == 'old' and len(links) == 8, 'history')
    start = integer(links[0]['seq'])
    require(base['initial_seq'] < start and start + 7 <= base['seq'], 'revision')
    require(base['start'] == 10080 and base['now'] - base['start'] == 30 * 1440, 'time')
    require(base['minutes'] == 29 and base['denied'] >= 1, 'duration')
    for n, (kind, app, delay, minutes, refs) in enumerate([
            ('install', 1, 0, 0, []), ('permission', 1, 0, 0, [0]),
            ('action', 1, 0, 1, [0, 1]), ('install', 5, 0, 0, []),
            ('permission', 5, 0, 0, [3]), ('action', 5, 1, 1, [3, 4]),
            ('publish', 1, 2, 17, [0, 1]), ('action', 5, 19, 10, [3, 4])]):
        event = links[n]
        receipt = event['result']
        seq = start + n
        same(event['target']['world_id'], 'w93-control', 'world_id')
        same(event['target'], dict(id=app, world_id='w93-control', version=1, kind='app'), 'target')
        same(event['at_minute'], base['start'] + 19 * 60 + delay, 'time')
        same([event['seq'], event['actor'], event['kind'], event['payload_version']],
             [seq, 1, kind, 1], 'identity')
        same(event['source_refs'], [start + i for i in refs], 'references')
        same(receipt['amount_minor'], 12345 if n == 7 else 0, 'amount')
        same(receipt['cost_minutes'], minutes, 'duration')
        same([receipt['revision'], receipt['event_refs'], receipt['accepted'], receipt['reason']],
             [seq, [seq], True, 'committed'], 'confirmation')
        if kind == 'publish':
            require(integer(receipt['post_id']) > 0, 'post')
        else:
            same(receipt['post_id'], None, 'post')
    payer, recipient = map(integer, base['cash_before'])
    same(base['cash_after'], [payer - 12345, recipient + 12345], 'amount')
    for key, mode in [('first', 'A'), ('repeat', 'AA'), ('before', 'before'), ('after', 'after')]:
        candidate = trace[key]
        same(candidate['mode'], mode, 'mode')
        for prop in ('seed', 'digest', 'seq', 'initial_seq', 'journal_bytes', 'journal_fnv',
                     'cash_before', 'cash_after', 'cash_final', 'minutes', 'now', 'start'):
            same(candidate[prop], base[prop], 'replay')
    return dict(seed=base['seed'], source_seq=start, transfer_seq=start + 7, total_minutes=29)


# Test fixture, NOT simulated gameplay or a data source for the client.
def example():
    return dict(
        world_id='fixture99', app_ids=[1, 5], account_ids=[11, 21],
        followers=[[2, 3, 4], [3, 4, 5, 6]], known=5, connections=7,
        balances=[[20000, 500, 10], [7655, 12500, 355], [7655, 12500, 355], [20000, 500, 10]],
        payment_refs=[31, 31, 32], last_seat=[2], waitlist=[3, 4],
        opens=[[1, 420, 20], [5, 440, 20]], resumed_minutes=40,
        post=dict(id=102, visibility='followers', author=11, app_id=1),
        public=dict(id=101, visibility='public', author=11, app_id=1),
        readers={'owner': {'allowed': True, 'text': 'private-99'},
                 'approved': {'allowed': True, 'text': 'private-99'},
                 'forwarded': {'allowed': False}, 'revoked': {'allowed': False},
                 'notification': {'allowed': False}, 'search': {'allowed': False},
                 'quote': {'allowed': False}, 'namesake': {'allowed': False},
                 'other_world': {'allowed': False}},
        cancelled=dict(event_refs=[], cost_minutes=0, amount_minor=0))


def contract(d):
    same(d['world_id'], 'fixture99', 'world_id')
    same([d['app_ids'], d['account_ids']], [[1, 5], [11, 21]], 'accounts')
    people = d['followers']
    same(people, [[2, 3, 4], [3, 4, 5, 6]], 'followers')
    same(d['known'], len(set().union(*people)), 'dedup')
    same(d['connections'], sum(map(len, people)), 'connections')
    same([d['last_seat'], d['waitlist']], [[2], [3, 4]], 'capacity')
    same(d['opens'], [[1, 420, 20], [5, 440, 20]], 'time')
    same(d['resumed_minutes'], sum(row[2] for row in d['opens']), 'duration')
    same(d['payment_refs'], [31, 31, 32], 'retry')
    before, sale, retry, refund = d['balances']
    same(before, [20000, 500, 10], 'amount')
    same(sale, [before[0] - 12345, before[1] + 12000, before[2] + 345], 'amount')
    same(retry, sale, 'retry')
    same(refund, before, 'refund')
    same(d['post'], dict(id=102, visibility='followers', author=11, app_id=1), 'visibility')
    same(d['public'], dict(id=101, visibility='public', author=11, app_id=1), 'visibility')
    allowed = {'owner', 'approved'}
    denied = {'revoked', 'notification', 'search', 'namesake', 'other_world', 'forwarded', 'quote'}
    same(d['readers'], {k: (dict(allowed=True, text='private-99') if k in allowed
                           else dict(allowed=False)) for k in allowed | denied}, 'access')
    same(d['cancelled'], dict(event_refs=[], cost_minutes=0, amount_minor=0), 'cancel')


def audience(report):
    """The two projections at #81 revision 32 and recorded revocation at 33."""
    same([report['seed'], report['world_id'], report['reopened_revision']],
         [81001, 'synthetic-81', 32], 'identity')
    same(report['audience'], dict(links=7, organization_links=0, unique_known=5,
                                  unique_total=None), 'audience')
    approved, public, locked = (report[k] for k in ['approved', 'public', 'locked'])
    same([x['revision'] for x in (approved, public, locked)], [32, 32, 32], 'revision')
    limited, visible = approved['posts']
    same([limited['app_id'], limited['account_id'], limited['post_id'], limited['visibility']],
         [1, 11, 102, 'followers'], 'visibility')
    same([visible['app_id'], visible['account_id'], visible['post_id'], visible['visibility']],
         [1, 11, 101, 'public'], 'visibility')
    same(public['posts'], [visible], 'access')
    same(public['counters']['followers_known'], 3, 'audience')
    same(locked['posts'], [], 'access')
    require(set(locked) == {'account', 'accounts', 'next_cursor', 'posts', 'revision', 'tab'}
            and set(locked['account']) == {'account_id', 'app_id', 'created_minute',
                                            'display_name', 'handle', 'status', 'visibility'},
            'access')
    same([locked['accounts'], locked['next_cursor'], locked['account']['account_id'],
          locked['account']['visibility']], [[], None, 21, 'followers'], 'access')
    require(bool(limited['text']) and limited['text'] not in
            json.dumps([public, locked, report['after_revocation']], ensure_ascii=False), 'access')
    revoked = report['after_revocation']
    require(set(revoked) == {'audience', 'link', 'receipt'}, 'access')
    same([revoked['receipt']['event_ids'], revoked['receipt']['accepted'], revoked['link'],
          revoked['audience']['links'], revoked['audience']['unique_known']],
         [[33], True, None, 6, 4], 'revoke')


def mutations(trace, report):
    history(trace)
    audience(report)
    contract(example())
    result = {}
    for key, value, path in [
            ('world_id', 'w93-other', ['links', 5, 'target', 'world_id']),
            ('time', trace['links'][5]['at_minute'] - 1, ['links', 5, 'at_minute']),
            ('amount', 12344, ['links', 7, 'result', 'amount_minor']),
            ('visibility', 'public', ['approved', 'posts', 0, 'visibility'])]:
        social = key == 'visibility'
        case = deepcopy(report if social else trace)
        obj = case
        for field in path[:-1]:
            obj = obj[field]
        old = obj[path[-1]]
        require(old != value, 'no mutation')
        obj[path[-1]] = value
        try:
            (audience if social else history)(case)
        except ValueError as exc:
            require(str(exc) == key, f'wrong diagnostic: {key}')
            result[key] = dict(source='projection81' if social else 'trace93', path=path,
                               original=old, altered=value, rejected_as=str(exc))
        else:
            raise ValueError(f'undetected: {key}')
    return result
