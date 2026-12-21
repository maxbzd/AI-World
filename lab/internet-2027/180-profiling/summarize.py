"""Read raw campaign files; intentionally reject incomplete or duplicate paired evidence."""
import argparse,json,pathlib
from campaign import DAYS,quant,require_equal
MINUTES = 1440

def expect(ok, message):
    if not ok:
        raise ValueError(message)

def integer(value):
    return type(value) is int  # bool and fractional JSON numbers are not clock ticks

def validate(mode, runs):
    """Validate every arm, including repeated arms not shown in the compact table."""
    usual = {'off', 'on'}
    expected = {'month': usual | {'stock'}, 'daily': usual, 'old': usual,
                'constrained': usual, 'restart': usual,
                'repeat': usual | {'off_repeat', 'on_repeat'}}
    expect(mode in expected and set(runs) == expected[mode], 'incomplete or unexpected arms: ' + mode)
    require_equal([r['state'] for r in runs.values()])
    end_digests = set()
    for label, r in runs.items():
        now = r['state']['now']
        expect(integer(now), 'final clock is not an integer')
        if mode == 'month':
            expect(now == DAYS * MINUTES, 'stock month did not reach day 31')
            expect(integer(r['month_wall_us']) and r['month_wall_us'] > 0, 'invalid month duration')
            expect('parts' not in r, 'mixed monthly/daily result')
            continue
        expect('month_wall_us' not in r, 'mixed daily/monthly result')
        n = r['n_days']
        expect(integer(n) and 2 <= n <= DAYS, 'invalid day count')
        if mode == 'daily':
            expect(n == DAYS, 'daily acceptance needs all 31 days')
        parts = r['parts']
        spans = [n//2, n-n//2] if mode == 'restart' else [n]
        expect(isinstance(parts, list) and len(parts) == len(spans), 'unexpected restart boundaries')
        cursor = 14 * MINUTES if mode == 'old' else 0
        times = []
        for part, span in zip(parts, spans):
            start = part['open']
            expect(start['phase'] == 'open' and integer(start['now']) and start['now'] == cursor,
                   'open/reopen clock is not continuous')
            expect(start['enabled'] is label.startswith('on'), 'arm switch does not match label')
            rows = part['days']
            expect(isinstance(rows, list) and len(rows) == span, 'missing daily rows')
            for local_day, day in enumerate(rows, 1):
                cursor += MINUTES
                expect(day['phase'] == 'day' and integer(day['day']) and day['day'] == local_day
                       and integer(day['now']) and day['now'] == cursor,
                       'duplicate, skipped, or reordered day/minute')
                expect(integer(day['us']) and day['us'] > 0, 'invalid daily duration')
                times.append(day['us'])
            expect(part['final']['phase'] == 'final', 'missing final observation')
        expect(now == cursor, 'last observation and stored final clock disagree')
        expect(r['total_day_us'] == sum(times) and r['p50_day_us'] == quant(times,.5)
               and r['p95_day_us'] == quant(times,.95), 'declared timings disagree with observations')
        digest = parts[-1]['final']['digest']
        expect(isinstance(digest, str) and digest, 'missing replay digest')
        end_digests.add(digest)
    if mode != 'month':
        expect(len(end_digests) == 1, 'replay digests disagree between arms')

def summarize(paths,required):
    rows=[]; keys=set()
    for p in paths:
        j=json.loads(p.read_text()); key=(j['mode'],j['people'],j['seed'])
        if key in keys or j['status']!='equal': raise ValueError(('duplicate/incomplete',key))
        keys.add(key); runs=j['runs']
        try:
            validate(key[0], runs)
        except (KeyError, TypeError, IndexError) as exc:
            raise ValueError(f'malformed evidence in {p.name}: {exc}') from exc
        states=[runs[k]['state'] for k in ['off','on']]
        row=dict(mode=key[0],population=key[1],seed=key[2],events=sum(states[0]['kinds'].values()),
                 reflections=states[0]['kinds']['reflected'],action_entries=states[0]['kinds']['action_resolved'],
                 db_bytes_per_person=round(states[0]['db_bytes']/key[1],1),evidence=p.name)
        for k in ['stock','off','on']:
            if k not in runs:continue
            r=runs[k]
            if key[0]=='month': row[k]={'month_s':round(r['month_wall_us']/1e6,4)};continue
            parts=r['parts']; ds=[x for part in parts for x in part['days']]
            if len(ds)!=r['n_days']: raise ValueError('wrong number of days')
            rss=[x['rss_peak_kib'][0] for x in ds]; peak=max(x['rss_peak_kib'][1] for x in ds)
            init=parts[0]['open']['rss_peak_kib'][0]; ns={}
            for part in parts:
                for tag,data in part['final']['stages'].items():
                    b=ns.setdefault(tag,[0,0]); b[0]+=data['calls'];b[1]+=data['ns']
            row[k]=dict(days=len(ds),sum_s=round(sum(x['us'] for x in ds)/1e6,4),
                        p50_ms=round(quant([x['us'] for x in ds],.5)/1000,2),
                        p95_ms=round(quant([x['us'] for x in ds],.95)/1000,2),
                        open_ms=[round(p['open']['open_us']/1000,2) for p in parts],
                        pack_ms=[round(p['open']['pack_us']/1000,2) for p in parts],
                        rss_start_kib=init,rss_last_kib=rss[-1],rss_peak_kib=peak,
                        rss_growth_kib_per_initial_person=round((rss[-1]-init)/key[1],2),
                        rss_peak_kib_per_initial_person=round(peak/key[1],2),
                        index=[v['final'].get('subject_index') for v in parts],
                        stages_calls_ms={tag:[n,round(ns/1e6,3)] for tag,(n,ns) in ns.items()})
        rows.append(row)
    for (seed,n) in required:
        for mode in ('month','daily'):
            if (mode,n,seed) not in keys: raise ValueError(('missing required',mode,n,seed))
    return sorted(rows,key=lambda x:(x['mode'],x['population'],x['seed']))
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('files',nargs='+',type=pathlib.Path)
    ap.add_argument('--holdout',action='store_true')
    a=ap.parse_args(); expected=[(180152,150),(180502,500),(181002,1000)] if a.holdout else []
    print(json.dumps(summarize(a.files,expected),indent=2))
