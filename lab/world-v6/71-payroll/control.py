"""Artificial transitions and deliberately bad histories are never counted as autonomous."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from engine import ENV, execute, fingerprint, require
from ledger import DAY, FIFTH, validate
from prior import PIN, prior

FEB = 31 * DAY
MAR = 59 * DAY


def prior_world(legacy, tmp, lab):
    """Compile the #52 observer in its own checkout, not in the #44 tree."""
    expected = prior()
    repo = Path(legacy).resolve()
    require(subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repo,
                                    text=True).strip() == PIN, 'wrong legacy SHA')
    require(not subprocess.check_output(['git', 'status', '--porcelain',
                                         '--untracked-files=no'], cwd=repo), 'changed legacy')
    observer, db = tmp / 'old-observer', tmp / 'legacy.db'
    path = repo / 'lab/world-v5/52-payroll'
    # Import only the pinned lab of that isolated checkout.
    subprocess.run([sys.executable, '-B', '-c',
                    'from build import build,ROOT; from pathlib import Path; import sys; '
                    'build(ROOT,Path(sys.argv[1]))', str(observer)],
                   cwd=path, check=True, env=ENV)
    encoded = subprocess.check_output([str(observer), 'new', str(db), '43011', '24', '40'],
                                      cwd=repo, env=ENV)
    old = json.loads(encoded)
    pair = [(w['seq'], w['net'], w['period']) for w in old['wages'] if w['person'] == 14]
    require(pair == [(694, 1301070, None), (806, 2082722, None)], 'prior pair')
    with closing(sqlite3.connect(db)) as c:
        extra = []
        for seq, raw in c.execute("SELECT seq,payload FROM events WHERE kind='action_resolved' "
                                  "AND subject=8 AND t>=44640 AND t<46080 ORDER BY seq"):
            for a in json.loads(raw)['actions']:
                if a['ok'] and a['primitive'].get('activity') == 'work_extra':
                    extra.extend([seq, a['minutes'], d['amount']] for who, d in a['effects']
                                 if who == 8 and d['type'] == 'cash')
        require(extra == [[732, 240, 8830], [752, 240, 8830]], 'unrelated extra work')
        require(not any('payroll71' in json.loads(raw)
                        for raw, in c.execute("SELECT payload FROM events WHERE kind IN "
                                              "('payday','business_monthly')")), 'untagged legacy')
    before = fingerprint(db)
    native = execute(tmp / 'observer-base', 'read', db)
    require('digest' in native and execute(lab, 'read', db) == native
            and before == fingerprint(db), 'legacy read or mutation')
    return dict(export=expected, raw=old['digest'], on44=native['digest'], pair=pair,
                extra=extra, sha256=before)


def red(src, tmp, base, lab, marked):
    """Duplicate true events with new sequence numbers; no real files are accepted by the CLI."""
    saved = execute(base, 'read', src)
    require(saved == execute(lab, 'read', src) and 'digest' in saved, 'invalid control')
    with closing(sqlite3.connect(src)) as c:
        rows = c.execute("SELECT seq,t,kind,subject,payload FROM events "
                         "WHERE kind IN ('payday','business_monthly') ORDER BY seq").fetchall()
    firm = next(r for r in rows if r[2] == 'business_monthly' and len(json.loads(r[4])['wages']) > 1)
    payday = next(r for r in rows if r[2] == 'payday' and json.loads(r[4])['amount_minor'] > 0)
    require((json.loads(payday[4]).get('payroll71') is not None) == marked, 'tagged input')
    failed = {}
    for case in ('repeat_payday','repeat_firm','late_payday','same_worker_twice',
                 'extra_worker','negative_firm','negative_payday','unknown_payday'):
        db = tmp / f'{marked}-{case}.db'
        with closing(sqlite3.connect(src)) as left, closing(sqlite3.connect(db)) as c:
            left.backup(c)
            seq,t,kind,subject,payload = payday if 'payday' in case else firm
            item = json.loads(payload)
            if case.startswith('repeat') or case == 'late_payday':
                c.execute('INSERT INTO events(t,kind,subject,payload) VALUES(?,?,?,?)',
                          (t+int(case == 'late_payday'),kind,subject,payload))
            else:
                if case == 'same_worker_twice':
                    item['wages'][1] = item['wages'][0]
                elif case == 'extra_worker':
                    item['wages'].append(item['wages'][0])
                elif case == 'negative_firm':
                    item['wages'][0][1] = -1
                elif case == 'negative_payday':
                    item['amount_minor'] = -1
                else:
                    item['id'] = 999999
                c.execute('UPDATE events SET payload=? WHERE seq=?', (json.dumps(item),seq))
            c.commit()
        before = fingerprint(db)
        a, g = execute(base, 'read', db), execute(lab, 'read', db)
        require('digest' in a, 'baseline rejected ' + case)
        require('error' in g and ('ведомость' in g['error'] or 'выплата' in g['error']),
                'unprotected ' + case)
        require(fingerprint(db) == before, 'mutated damaged history')
        failed[case] = dict(seq=seq, baseline_state_changed=a != saved, refused=True)
    return failed


def controls(tmp, base, lab):
    out = {}
    controls = {}
    for variant, exe, mode in [('A',base,'A'), ('off',lab,'A'), ('B',lab,'B')]:
        db = tmp / ('case-' + variant + '.db')
        trace = execute(exe,'cases',db,mode)
        book = validate(trace,mode)
        signature = fingerprint(db)
        if variant == 'off':
            require(signature == out['A']['sha256'] and trace == controls['A'], 'off fixture')
            continue
        controls[variant] = trace
        require([r['net'] for r in trace['extras'] if r['id'] == 19 and r['kind']=='stipend'] == [12300]*3,
                'separate stipend')
        side = [r for r in trace['extras'] if r['kind']=='work_extra' and r['id']==24
                and 4*DAY <= r['at'] < 5*DAY]
        require(len(side)==2 and side[0]['net']==side[1]['net']>0 and
                side[0]['seq'] < side[1]['seq'] and
                [r['at'] for r in side]==[FIFTH+60,FIFTH+180], f'two extra shifts: {side}')
        focus = [x for x in book['payments'] if x['id'] in (14,15,16,20,22,23,24)
                 and FEB <= x['at'] < MAR]
        out[variant] = dict(sha256=signature, totals=book['totals'], focus=focus, extra=trace['extras'],
                            corrupt=red(db,tmp,base,lab,mode=='B'))
    def pays(mode, rid, month=FEB):
        return [(p['at']-month,p['payer'],r['net']) for p in controls[mode]['posts']
                for r in p['rows'] if r['id']==rid and r['net'] is not None
                and month <= p['at'] <= month+FIFTH]
    def sources(mode, rid, month=FEB):
        return [payer for _,payer,net in pays(mode,rid,month) if net>0]
    for rid in range(2,8):
        require(sources('A',rid) == ([501] if rid == 2 else [None] if rid >= 6 else []),
                f'entry {rid}')
        require(sources('B',rid) == ([501,None] if rid == 2 else [None]), f'prior {rid}')
        require(sources('B',rid,MAR) == ([501] if rid<=3 else [501,None]), f'march {rid}')
    for rid in range(8,14):
        require(sources('A',rid)==([None] if rid==8 else [501]), f'leaving {rid}')
        require(sources('B',rid)==([501,None] if rid==8 else [501]), f'leaving prior {rid}')
    require(sources('A',14) == [501] and sources('B',14) == [501,None], 'mixed January')
    require(sources('A',22) == [502] and sources('B',22) == [501,502], 'two firms')
    require(sources('A',24) == [] and sources('B',24) == [None], 'cash gap')
    for rid in (15,16,23):
        require(sources('A',rid) == [] and sources('B',rid) == [501], f'quit/move/zero {rid}')
    for rid in (17,21):
        require(not sources('A',rid) and not sources('B',rid), f'zero {rid}')
    for rid in (18,19):
        require(sources('A',rid) == sources('B',rid) == [None], f'status {rid}')
    require(0 < pays('B',20)[0][2] < pays('A',20)[0][2], 'raise split')
    out['date_cases'] = {str(rid): {mode:pays(mode,rid) for mode in ('A','B')} for rid in range(2,25)}
    return out, controls
