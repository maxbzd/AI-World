#!/usr/bin/env python3
"""Same-state comparison: remembering on one's own vs reopening a real, addressed correction.
No writable DB access here. Every branch and every advance use the R6 CLI, not an edited clock."""
import argparse,json,sqlite3,subprocess,tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--stock',required=True,type=Path);p.add_argument('--candidate',required=True,type=Path);p.add_argument('--seeds',nargs='+',required=True,type=int);a=p.parse_args()
stock,cli=str(a.stock.resolve()),str(a.candidate.resolve())
def cmd(*argv):
    r=subprocess.run(list(map(str,argv)),capture_output=True,text=True)
    if r.returncode:raise RuntimeError(r.stderr.strip()[:200])
    return r.stdout
def run(db,days):cmd(stock,'run','--db',db,'--days',days,'--mind','mock','--parallel',0)
def act(db,actor,k,**op):
    w,r,t=json.loads(cmd(cli,'--db',db,'status'))
    return json.loads(cmd(cli,'--db',db,'act',w,r,t,actor,k,json.dumps(op)))
def trial(root,seed):
    paths=[];row={'seed':seed,'case':17+(seed%40)*6,'attempts':[]}
    db=root/'source.db';cmd(stock,'new','--db',db,'--seed',seed,'--residents',16)
    with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as c:people=[json.loads(x[0]) for x in c.execute("SELECT payload FROM events WHERE kind='born' ORDER BY seq")]
    people=[r['id'] for r in people if r['born']<=-19*365*1440 and r['cash_minor']>=20000]
    pupil,teacher=people[:2]
    cmd(cli,'--db',db,'enable');source=act(db,teacher,'intro',op='introduce',learner=pupil,sourced=True)
    lesson=act(db,pupil,'lesson',op='enroll',origin=source['seq'],peer=teacher,sourced=True)
    case=row['case'];last=0;counter=None
    for day in [1,30,180]:
        run(db,day-last);last=day;stage={'day':day}
        if day==30 and counter:
            # First practice was on day 1. Thirty complete days since practice is day 31,
            # not day 30. Keep this unaided, disposable fork out of the primary trial.
            doubt=root/'no-rehearsal.db';cmd(stock,'fork','--db',db,'--out',doubt)
            for elapsed in range(30,34):
                run(doubt,1)
                try:
                    stage['doubt_after_elapsed_days']=act(doubt,pupil,'doubt',op='apply',lesson=lesson['seq'],case=case,seen=None)
                    assert stage['doubt_after_elapsed_days']['attempt']['memory']=='doubtful'
                    stage['elapsed_days']=elapsed;break
                except RuntimeError as e:stage.setdefault('doubt_refusals',[]).append([elapsed,str(e)])
        if day>1 and counter:
            other=root/f'reread-{day}.db';cmd(stock,'fork','--db',db,'--out',other);paths.append(other)
            try:stage['reread']=act(other,pupil,f'check-{day}',op='apply',lesson=lesson['seq'],case=case,seen=counter['seq'])
            except RuntimeError as e:stage['reread_refused']=str(e)
        try:stage['no_reread']=act(db,pupil,f'check-{day}',op='apply',lesson=lesson['seq'],case=case,seen=None)
        except RuntimeError as e:stage['no_reread_refused']=str(e)
        row['attempts'].append(stage)
        if day==1 and 'no_reread' in stage:
            try:counter=act(db,teacher,'counter',op='counter',lesson=lesson['seq'],case=2)
            except RuntimeError as e:stage['counter_refused']=str(e)
        if day==30 and 'reread' in stage:
            # Send later on a disposable fork. It cannot change either equal-budget comparison.
            send=root/'voluntary-report.db';cmd(stock,'fork','--db',other,'--out',send);run(send,1)
            try:
                stage['reported_next_day']=act(send,pupil,'share',op='report',attempt=stage['reread']['seq'])
                check=act(send,pupil,'share',op='report',attempt=stage['reread']['seq'])
                assert check==stage['reported_next_day'] and check['attempt'] is None
            except RuntimeError as e:stage['report_refused']=str(e)
            db=other
        if day==180 and counter and 'reread' not in stage:
            # If the requested instant was busy, record that refusal above. A later appointment
            # is a recovery, not a pass for the exact 180-day time point.
            for delay in range(1,4):
                run(other,1)
                try:
                    stage['delayed_reread']=act(other,pupil,f'later-{delay}',op='apply',lesson=lesson['seq'],case=case,seen=counter['seq'])
                    stage['delayed_day']=day+delay;break
                except RuntimeError as e:stage.setdefault('later_refusals',[]).append([day+delay,str(e)])
    return row
for seed in a.seeds:
    with tempfile.TemporaryDirectory(prefix='learning173-transfer-') as d:
        try:out=trial(Path(d),seed)
        except RuntimeError as e:out={'seed':seed,'blocked':str(e)}
        print(json.dumps(out,ensure_ascii=False),flush=True)
