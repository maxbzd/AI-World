"""Counterfactual rule comparison, NOT a physical game or a measured popularity model."""
import json
# At each decision: mode enabled, same service, A interest, B interest, A invite,
# B agrees to attend, not ended. Expected: permitted to attempt the native trip.
rows=[
 ('unilateral',1,1,1,0,0,0,1,0),('mutual_only',1,1,1,1,0,0,1,0),
 ('invited_only',1,1,1,1,1,0,1,0),('other_service',1,0,1,1,1,1,1,0),
 ('withdrawn',1,1,1,1,1,1,0,0),('disabled',0,1,1,1,1,1,1,0),
 ('explicit',1,1,1,1,1,1,1,1)]
cases={}
for tag,f in [('auto_from_match',lambda on,s,a,b,i,y,k:on and s and a and b and k),('portable_agreement',lambda on,s,a,b,i,y,k:on and a and b and i and y and k),('separate_consent',lambda on,s,a,b,i,y,k:on and s and a and b and i and y and k)]:
 bad=[name for name,*values,expected in rows if bool(f(*values))!=bool(expected)];cases[tag]={'cases':len(rows),'errors':bad}
assert not cases['separate_consent']['errors']
print(json.dumps(cases,sort_keys=True))
