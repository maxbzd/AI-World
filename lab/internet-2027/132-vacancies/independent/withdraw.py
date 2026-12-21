from test import *
s=json.loads((D/'meta.json').read_text());actor=s['actor'];owner=s['owners'][2];C=s['C'];d=D/'withdraw.db';assert not d.exists();backup(D/'qa132663.db',d);old=snap(d)
aid,j=offer(d,owner,C,actor,'indeed',2222100); assert 'NEW independent draft not submitted' in str(view(d,owner))
a=act(d,owner,'withdraw',vacancy=j);no_sign=call(d,request(d,actor,'sign',application=aid),True)
v=view(d,owner);record=next(x for x in v['applications'] if x['id']==aid);assert record['stage']=='withdrawn' and record['cv'] is None and 'NEW independent draft not submitted' not in str(v)
state=snap(d);assert rosters(state,actor)==rosters(old,actor) and ppay(d,actor)==ppay(D/'qa132663.db',actor)
print(json.dumps({'withdrawal_seq':a,'old_employer':person(state,actor)['employer'],'revoked_offer_rejected':True,'recruiter_cv_after_withdrawal':record['cv']}))
