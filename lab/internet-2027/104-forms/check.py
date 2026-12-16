"""Validate captured outputs. No green result on missing tests/rows or a partial replay."""
from hashlib import sha256
import json
from pathlib import Path
import statistics
import sys


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def extract(directory, first):
    lines=[]
    for seed in range(first, first+3):
        log=(directory/f'trace-{seed}.log').read_text().splitlines()
        assert any('test result: ok. 1 passed' in line for line in log)
        runs=[json.loads(line.split('TRACE ',1)[1]) for line in log if 'TRACE {' in line]
        assert len(runs)==4 and all(r['seed']==seed for r in runs)
        lines.extend(runs)
    return lines


def validate(lines, first):
    assert len(lines)==12
    for seed in range(first,first+3):
        a,b,c,d=[r for r in lines if r['seed']==seed]
        assert [r['mode'] for r in (a,b,c,d)]==['control','forms','forms','control']
        assert a['after']==d['after']!=b['after']==c['after']
        for key in ('before','ids','events','cash_before','cash_after','now'):
            assert a[key]==b[key]==c[key]==d[key]
        for r in (a,b,c,d):
            assert r['events']>0 and r['turn_us']>0 and r['now']==20160
            assert r['charged']==r['minutes_spent']==0
            if r['mode']=='forms':
                assert r['seqs']==[18,19,20] and r['minutes_reserved']==45 and r['payload_bytes']>0
            else:
                assert not r['seqs'] and r['minutes_reserved']==r['payload_bytes']==0
    for name in ('control','forms'):
        runs=[r for r in lines if r['mode']==name]
        print(first,name,{key:statistics.median(r[key] for r in runs)
            for key in ('turn_us','rss_kib_after_turn','payload_bytes')})


def suite(evidence):
    lab=evidence.parent
    legacy=rows(lab/'legacy.jsonl')
    assert legacy==rows(evidence/'off.jsonl')
    assert [t['seed'] for t in legacy]==[104001,104002,104003]
    assert all((t['head'],t['minute'],t['api'],t['links'],t['synthetic_A_seats'],
                t['synthetic_B_over'])==(17,0,404,0,2,1) for t in legacy)
    screens=dict(line.split('  ',1)[::-1] for line in (lab/'SCREENS.sha256').read_text().splitlines())
    assert set(screens)=={'screens/390-stale.jpg','screens/768-confirm.jpg','screens/1440-schedule.jpg'}
    for filename,digest in screens.items():
        assert sha256((lab/filename).read_bytes()).hexdigest()==digest
    joint_digests=set()
    for batch,first in [('pilot',104001),('clean',104501)]:
        data=rows(evidence/f'{batch}-trace.jsonl')
        validate(data,first)
        source={r['seed']:r['before'] for r in data}
        if batch=='pilot':
            assert source=={r['seed']:r['digest'] for r in legacy}
        broken=[dict(r) for r in data]
        broken[1]['charged']=1
        try:
            validate(broken,first)
        except AssertionError:
            pass
        else:
            raise AssertionError('Overpayment detector missed mutation')
        for kind in ('journey','components','recovery','joint'):
            tests=rows(evidence/f'{batch}-{kind}.jsonl')
            assert [t['seed'] for t in tests]==list(range(first,first+3))
            for t in tests:
                if kind in ('journey','components'):
                    assert t['width']==[390,768,1440][t['seed']-first] and not t['errors']
                if kind=='journey':
                    assert not t['external'] and t['charged']==0 and t['lost_response']==1
                    assert t['final']==t['initial']+5
                elif kind=='components':
                    assert t['components']==4 and t['final']==t['head']+8
                elif kind=='recovery':
                    assert t['old_digest']==source[t['seed']]!=t['new_digest']
                    assert t['off']==404 and t['copy_rows']==0 and t['confirmed_after_kill']==10
                elif kind=='joint':
                    assert t['history'][0]<t['builder']<t['application']<t['booking']<t['cancel']==t['revision']
                    joint_digests.add(t['digest'])
    assert len(joint_digests)==6
    print('OK: OFF baseline, screenshots, complete cohorts, overpayment mutation rejected')


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Python assertions required')
    if len(sys.argv)==3:
        for item in extract(Path(sys.argv[1]),int(sys.argv[2])):
            print(json.dumps(item,sort_keys=True))
    else:
        suite(Path(__file__).parent/'evidence')
