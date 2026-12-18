"""Negative controls independent of R6: measure alternatives on the same Gregorian dates."""
import calendar,datetime as dt,json
def following(t,d):
    year,month=t.year+(t.month==12),1 if t.month==12 else t.month+1
    return dt.date(year,month,min(d,calendar.monthrange(year,month)[1]))
cases=wrong28=wrong_clipped=0
for y in [2019,2020,2021,2099,2100,2399,2400]:
 for m in range(1,13):
    for d in range(1,calendar.monthrange(y,m)[1]+1):
        a=b=c=dt.date(y,m,d)
        for _ in range(24):
            a+=dt.timedelta(days=28);b=following(b,b.day);c=following(c,d)
            cases+=1;wrong28+=a!=c;wrong_clipped+=b!=c
print(json.dumps(dict(comparisons=cases,fixed_28d_wrong=wrong28,chained_clipping_wrong=wrong_clipped),sort_keys=True))

