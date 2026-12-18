#!/usr/bin/env python3
"""Independent owner-local game acceptance. New synthetic worlds and two unrelated learning pairs.
All game mutations via standard new/run/fork and owner CLI. SQLite is only read."""
import argparse, concurrent.futures, contextlib, hashlib, json, os, sqlite3, subprocess, tempfile
from pathlib import Path
ap=argparse.ArgumentParser()
ap.add_argument('--stock',required=True,type=Path)
ap.add_argument('--candidate',required=True,type=Path)
ap.add_argument('--source',required=True,type=Path,help='checkout for relative data/world/kyiv-2019')
ap.add_argument('--expected-sha',help='optional exact git revision of --source')
ap.add_argument('--out',required=True,type=Path)
ap.add_argument('--seeds',required=True,nargs='+',type=int)
ap.add_argument('--require-fixed',action='store_true',help='Assert that views on a superseded branch and disable using an old token fail cleanly.')
a=ap.parse_args()
a.source=a.source.resolve();a.stock=a.stock.resolve();a.candidate=a.candidate.resolve();a.out=a.out.resolve()
a.out.mkdir(parents=True,exist_ok=True)
def exec_(cmd):
    p=subprocess.run(list(map(str,cmd)),cwd=a.source,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=90)
    return p.returncode,p.stdout.strip(),p.stderr.strip()
def must(cmd):
    rc,out,err=exec_(cmd)
    assert not rc, (list(cmd)[-2:],rc,err[:400])
    return out
def stock(cmd,db,*args):
    return must([a.stock,cmd,'--db',db,*args])
def jcmd(db,cmd,*args):
    return [a.candidate,'--db',db,cmd,*args]
def api(db,cmd,*args):
    return json.loads(must(jcmd(db,cmd,*args)))
def status(db):
    return api(db,'status')
def act(db,who,label,operation,ticket=None):
    tk,r,t=ticket or status(db)
    return jcmd(db,'act',tk,r,t,who,label,json.dumps(operation,separators=(',',':')))
def yes(db,who,label,operation):
    return json.loads(must(act(db,who,label,operation)))
def snapshot(db):
    with contextlib.closing(sqlite3.connect(f'file:{db}?mode=ro',uri=True)) as c:
        return list(c.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'))
def metadata(db):
    with contextlib.closing(sqlite3.connect(f'file:{db}?mode=ro',uri=True)) as c:
        return list(c.execute('SELECT key,value FROM meta ORDER BY key'))
def born(db):
    return [p['id'] for _,_,kind,_,payload in snapshot(db) if kind=='born' for p in [json.loads(payload)] if p['born']<=-19*365*1440 and p['cash_minor']>=20000 and not p.get('real',False)]
def primitive(db,receipt):
    return next(json.loads(s[-1])['actions'] for s in snapshot(db) if s[0]==receipt['action'])
def perspective(db,n,tk=None):
    return api(db,'view',tk or status(db)[0],n)
def walk(db,days):
    return stock('run',db,'--days',days,'--mind','mock','--parallel',0)
def clone(db,dst):
    stock('fork',db,'--out',dst)
def trial(root,seed):
    db=root/'slot.db'
    stock('new',db,'--seed',seed,'--residents',16)
    p,t,q,s,z=born(db)[:5]
    enabled=api(db,'enable')
    notes={'seed':seed,'pupil_teacher_pairs':[[p,t],[q,s]],'uninvolved':z,'rejects':[]}
    def reject(label,cmd):
        before=snapshot(db)
        code,_,err=exec_(cmd)
        assert code and snapshot(db)==before,(label,err,code)
        notes['rejects'].append([label,err.removeprefix('Error: ')])
    def recv(actor,peer,l):
        msg=yes(db,peer,l+'-intro',{'op':'introduce','learner':actor,'sourced':True})
        course=yes(db,actor,l+'-enroll',{'op':'enroll','origin':msg['seq'],'peer':peer,'sourced':True})
        return msg,course
    im,l=recv(p,t,'p')
    iq,m=recv(q,s,'q')
    walk(db,1)
    # Each recipient in a separate lesson. Save a normal alternative before either private lesson.
    alt=root/'alt.db'
    clone(db,alt)
    known=lambda x: {'op':'apply','lesson':l['seq'],'case':x,'seen':None}
    peer0=perspective(db,t)
    other0=perspective(db,s)
    pupil_b0=perspective(db,q)
    public0=perspective(db,z)
    assert public0==[]
    # Same request name/receipt numbers in two legitimate continuations, different decisions.
    ap_a=yes(db,p,'slot-practice',known(54)) # changes content: vocab rejects
    ap_b=yes(alt,p,'slot-practice',known(55)) # doubled word: vocab accepts
    assert ap_a['seq']==ap_b['seq'] and ap_a['at']==ap_b['at'] and ap_a['attempt']!=ap_b['attempt'],(ap_a,ap_b)
    assert perspective(db,t)==peer0 and perspective(db,s)==other0 and perspective(db,q)==pupil_b0 and perspective(db,z)==[]
    assert any(x.get('receipt',{}).get('seq')==ap_a['seq'] and x['operation'].get('case')==54 for x in perspective(db,p))
    native=primitive(db,ap_a)
    assert len(native)==1 and native[0]['primitive']['kind']=='leisure'
    types=[d['type'] for who,d in native[0]['effects']]
    assert 'message' not in types and all(who==p for who,d in native[0]['effects'])
    notes['private']={'primary':ap_a,'sibling':ap_b,'effects':types,'peer_and_two_nonparticipants_unchanged':True}
    report={'op':'report','attempt':ap_a['seq']}
    reject('unfinished-practice',act(db,p,'unfinished-report',report))
    # Same resident another received lesson and another teacher cannot send this report.
    reject('other-student',act(db,q,'other-student-report',report))
    reject('other-teacher',act(db,s,'other-teacher-report',report))
    reject('own-teacher',act(db,t,'own-teacher-report',report))
    reject('unrelated-lesson-as-practice',act(db,p,'mistaken-lesson',{'op':'report','attempt':m['seq']}))
    # Standard fork from alternative after private practice, then closed-world restore in place.
    old=status(db)
    restored=root/'backup.db'
    clone(alt,restored)
    assert not Path(str(db)+'-wal').exists() or Path(str(db)+'-wal').stat().st_size==0
    os.replace(restored,db)
    fresh=status(db)
    assert old[1:]==fresh[1:] and old[0]!=fresh[0] and old[0].rsplit(':',1)[0]==fresh[0].rsplit(':',1)[0]
    reject('previous-continuation-write',act(db,t,'counter-after-restore',{'op':'counter','lesson':l['seq'],'case':2},ticket=old))
    # Not an invented token: can the actual previous post-branch handle still act as a read context?
    pre_meta,pre_events,pre_status=metadata(db),snapshot(db),status(db)
    rc,out,err=exec_(jcmd(db,'view',old[0],p))
    assert (metadata(db),snapshot(db),status(db))==(pre_meta,pre_events,pre_status)
    if a.require_fixed: assert rc and not out, 'previous-continuation view must not return any rows'
    stale_shows_sibling=not rc and any(x.get('operation',{}).get('case')==55 for x in json.loads(out))
    assert any(x.get('operation',{}).get('case')==55 for x in perspective(db,p,fresh[0]))
    assert not any(x.get('operation',{}).get('case')==54 for x in perspective(db,p,fresh[0]))
    # Same tip/time *now*: retain a native snapshot so the old release can still be measured after it mistakenly disables the restored world.
    preserved=root/'before-toggle.db'
    clone(db,preserved)
    expected_events,expected_meta,expected_status=snapshot(db),metadata(db),status(db)
    disable_now=exec_(jcmd(db,'disable',old[0]))
    assert snapshot(db)==expected_events
    if disable_now[0]:
        assert (metadata(db),status(db))==(expected_meta,expected_status), 'a refused toggle must not change settings'
    else:
        assert status(db)[0] is None, 'non-failing disable did not actually disable'
        assert not Path(str(db)+'-wal').exists() or Path(str(db)+'-wal').stat().st_size==0
        os.replace(preserved,db)
        assert (metadata(db),status(db),snapshot(db))==(expected_meta,expected_status,expected_events)
    if a.require_fixed: assert disable_now[0], 'old divergent handle accepted when tip and minute were equal'
    # Genuine old request ID exists in sibling too; do not return primary receipt on replay.
    reject('previous-continuation-retry-practice',act(db,p,'slot-practice',known(54),ticket=old))
    # Old context can be intentionally used in its own timeline after a regular advance; record behavior separately.
    notes['restore']={'equal_tip_and_minute':fresh[1:],'different_marker':True,'different_practices':True,'old_view_returned_sibling':stale_shows_sibling,'old_view_error':err or None,'old_disable_at_identical_tip_succeeded':not disable_now[0],'old_disable_at_identical_tip_error':disable_now[2] or None}
    assert perspective(db,p,enabled[0])==perspective(db,p), 'a valid ancestor remains useful for viewing an ongoing world'
    ca=yes(db,t,'counter-after-restore',{'op':'counter','lesson':l['seq'],'case':2})
    cb=yes(db,s,'other-course-example',{'op':'counter','lesson':m['seq'],'case':2})
    walk(db,1)
    # Separate recipients share a theme but neither can use another course's addressed message.
    reject('other-learner-counter',act(db,p,'misfiled-counter',{'op':'apply','lesson':l['seq'],'case':55,'seen':cb['seq']}))
    reject('other-pupil-using-lesson',act(db,q,'wrong-lesson',{'op':'apply','lesson':l['seq'],'case':55,'seen':ca['seq']}))
    reject('mistaken-native-action-number',act(db,p,'wrong-half',{'op':'report','attempt':ap_b['action']}))
    reject('unrelated-learner-as-sender',act(db,q,'copied-report',report))
    reject('explicit-wrong-addressee',act(db,p,'wrong-address',{**report,'peer':s}))
    peer1=perspective(db,t)
    other1=perspective(db,s)
    pupil2=perspective(db,q)
    outside1=perspective(db,z)
    assert not any(x.get('shared')==ap_b['seq'] for x in peer1) and outside1==[]
    # Two ordinary owner submissions for the same completed practice vs a single native review & delivery.
    no_early=root/'no-first-report.db'
    clone(db,no_early)
    race=status(db)
    arr=[act(db,p,'report-alpha',report,ticket=race),act(db,p,'report-beta',report,ticket=race)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        out=list(ex.map(exec_,arr))
    win=[(k,r) for k,r in enumerate(out) if r[0]==0]
    assert len(win)==1,out
    k,r=win[0]
    sent=json.loads(r[1]);snap_after=snapshot(db)
    assert sent['minutes']>0 and sent['attempt'] is None and sent['peer']==t and status(db)[1]==race[1]+2
    assert json.loads(must(arr[k]))==sent and snapshot(db)==snap_after
    reject('fresh-id-duplicate',act(db,p,'fresh-duplicate',report))
    reject('same-id-different-practice',act(db,p,['report-alpha','report-beta'][k],{'op':'report','attempt':l['seq']}))
    pacts=primitive(db,sent)
    assert len(pacts)==1 and pacts[0]['primitive']['kind']=='review'
    msg=[(who,d) for ar in pacts for who,d in ar['effects'] if d['type']=='message']
    assert len(msg)==1 and msg[0][0]==p and msg[0][1]['to']==t
    body=msg[0][1].get('text','')
    assert 'Практика #' in body and 'Копия: принять' in body and str(ap_b['seq']) in body
    assert all(word not in body for word in ['Урок #','потом потом','vocabulary','correct','recalled','Сначала печатать'])
    now=perspective(db,t)
    assert [row for row in now if row not in peer1]==[{'from':p,'at':sent['at'],'shared':sent['seq']}]
    assert perspective(db,q)==pupil2 and perspective(db,s)==other1 and perspective(db,z)==outside1
    assert any(row.get('receipt',{}).get('seq')==ap_b['seq'] for row in perspective(db,p))
    notes['report']={'valid':sent,'exact_retry_identical':True,'race':[r[0] for r in out],'race_error':out[1-k][2],'one_delivery':msg,'two_other_pair_views_and_uninvolved_unchanged':True}
    # A real delivery refusal, distinct from absence of consent, wrong actor or unfinished work.
    # In the paired counterfactual the prior similar report has NOT been sent; nobody contacts a teacher to get around the refusal.
    more={'op':'apply','lesson':l['seq'],'case':61,'seen':None}
    current_p=yes(db,p,'separate-practice',more)
    control_p=yes(no_early,p,'separate-practice',more)
    assert current_p['attempt']==control_p['attempt'] and current_p['attempt']['accepts']
    walk(db,1);walk(no_early,1)
    assert status(db)[2]>=current_p['at']+current_p['minutes']
    pp=perspective(db,p);tp=perspective(db,t);world_state=(metadata(db),snapshot(db),status(db))
    completed={'op':'report','attempt':current_p['seq']}
    refusal=exec_(act(db,p,'new-finished-report',completed))
    assert refusal[0] and 'almost the same' in refusal[2],(refusal[0],refusal[2])
    assert (metadata(db),snapshot(db),status(db))==world_state
    assert perspective(db,t)==tp and perspective(db,p)==pp and not any(x.get('shared')==current_p['seq'] for x in tp)
    assert sum(x.get('receipt',{}).get('seq')==current_p['seq'] for x in pp)==1
    comparison=yes(no_early,p,'new-finished-report',{'op':'report','attempt':control_p['seq']})
    cm=primitive(no_early,comparison)
    assert len(cm)==1 and cm[0]['primitive']['kind']=='review'
    assert sum(who==p and d['type']=='message' and d.get('to')==t for action in cm for who,d in action['effects'])==1
    notes['finished_refusal']={'attempt':current_p['seq'],'its_minute':current_p['at'],'checked_at':status(db)[2],'reason':refusal[2],'own_private_copy_unchanged':True,'peer_unchanged':True,'world_metadata_events_unchanged':True,'paired_no_earlier_report_accepted':comparison['seq']}
    # Last test, in own disposable slot: the current teacher report remains when turning the experiment off; the stale owner can no longer do so.

    before=snapshot(db)
    pre_meta,pre_status=metadata(db),status(db)
    if a.require_fixed:
        # A common ancestor can still be used to *read*, but is not an authorization to turn off any of its continuations.
        old_common=exec_(jcmd(db,'disable',enabled[0]))
        assert old_common[0] and (metadata(db),status(db),snapshot(db))==(pre_meta,pre_status,before)
    code,dout,derr=exec_(jcmd(db,'disable',old[0]))
    assert snapshot(db)==before
    notes['restore']['old_disable_succeeded']=(code==0 and status(db)[0] is None)
    notes['restore']['old_disable_error']=derr or None
    if a.require_fixed:
        assert code and (metadata(db),status(db),snapshot(db))==(pre_meta,pre_status,before)
        api(db,'disable',pre_status[0])
        assert status(db)[0] is None and snapshot(db)==before
        reopened=api(db,'enable')
        assert reopened[0]!=pre_status[0] and reopened[1:]==pre_status[1:]
        assert exec_(jcmd(db,'view',pre_status[0],p))[0] and exec_(jcmd(db,'disable',pre_status[0]))[0]
        assert status(db)==reopened and len(perspective(db,p))==len(pp)
        notes['restore']['all_meta_and_events_unchanged_on_stale_operations']=True
        notes['restore']['common_ancestor_reads_not_disables']=True
        notes['restore']['fresh_disable_reenable_invalidates_old_ticket']=True
    # Public artifact: never export the DB, tickets, local paths or generated people's names.
    return {
        'seed': seed, 'population':16, 'pupil_mentor_pairs':[[p,t],[q,s]], 'uninvolved':z,
        'rejected_without_event_change': [label for label,_ in notes['rejects']],
        'original_and_sibling_practices': {
            'at':ap_a['at'],'seq':ap_a['seq'],'minutes_each':ap_a['minutes'],
            'case_54':ap_a['attempt'],'case_55':ap_b['attempt'],'native_effect_types':types,
            'all_native_effects_belong_to_learner':True,'message_effects':0,
            'three_nonparticipants_and_mentor_unchanged':True},
        'restore':notes['restore'],
        'voluntary_report':{
            'at':sent['at'],'seq':sent['seq'],'sender':p,'receiver':t,'native_reviews':1,
            'minutes':sent['minutes'],'native_messages':len(msg),'attempt_payload_in_mail':False,
            'wrong_case_verdict_shared_as_decided_not_silently_corrected':True,
            'competing_requests':2,'successes':len(win),'exact_retry_extra_events':0,
            'recipient_learning_view_adds_only_report_notice':True,'three_uninvolved_views_unchanged':True
        },
        'similar_finished_report':{
            'private_attempt_seq':current_p['seq'],'practiced_at':current_p['at'],'tried_at':notes['finished_refusal']['checked_at'],
            'r6_decision':'declined_similar_prior_message','events_or_meta_modified':False,
            'perspectives_modified':False,'paired_no_prior_report_delivered_seq':comparison['seq']
        }
    }
def sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(262144),b''):
            h.update(block)
    return h.hexdigest()
rev=must(['git','rev-parse','HEAD'])
if a.expected_sha: assert rev==a.expected_sha,(rev,a.expected_sha)
results=[]
for seed in a.seeds:
    with tempfile.TemporaryDirectory(dir=a.out,prefix=f'world-{seed}-') as td:
        result=trial(Path(td),seed)
        print(json.dumps(result,ensure_ascii=False),flush=True)
        results.append(result)
meta={'format':1,'revision':rev,'cli_sha256':sha256(a.candidate),'stock_sha256':sha256(a.stock),'require_fixed':a.require_fixed,'worlds':results}
(a.out/'results.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n')

