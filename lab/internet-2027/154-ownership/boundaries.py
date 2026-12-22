"""Directed calendar and consent boundary. The clock jump is a labelled fixture, not a simulation benchmark."""
import argparse,json,sqlite3,tempfile
from pathlib import Path
import check as C
p=argparse.ArgumentParser();p.add_argument('--game',type=Path,required=True);p.add_argument('--stock',type=Path,required=True);args=p.parse_args();game=C.game=args.game.resolve();stock=C.stock=args.stock.resolve()
with tempfile.TemporaryDirectory(prefix='154-boundary-') as t:
 db=Path(t)/'boundary.db';C.ok(C.proc(stock,'new','--db',db,'--seed',154031,'--residents',24))
 city,(s,b,m,u)=C.roles(db);d=C.Desk(db);app=d.act(s,'launch',title='Граница месяца',monthly_fee=250)
 a=d.act(s,'address',app=app);q=d.act(b,'offer',asset=dict(type='app',app=app),price=350)
 mark=d.view(u)['cash_minor'];d.act(u,'pay_period',app=app);d.act(u,'bookmark',app=app,public_app=app);assert d.view(u)['cash_minor']==mark-250
 with sqlite3.connect(db) as c:
  now=d.view(s)['minute'];assert now==0;c.execute("update meta set value=? where key='now'",(str(now+31*1440),))
 d.deny(s,'accept','expired',offer=q,approved_price=350)
 d.no(dict(method='open_address',scope=d.view(u)['scope'],actor=u,address=a),'unpaid period')
 assert d.read(u,'export',app=app)['my_public_bookmarks']==[app]
 pay=d.req(u,'pay_period',app=app);assert d.query(pay)['charged_now_minor']==250 and d.query(pay)['charged_now_minor']==0
 assert d.view(u)['cash_minor']==mark-500
 assert d.read(u,'open_address',address=a)['app']==app
 print(json.dumps(dict(seed=154031,source='assigned clock boundary only',minute=31*1440,expired_offer_rejected=True,lapsed_membership_open_rejected=True,personal_export_retained=True,two_distinct_period_debits=500,second_period_retry=0)))
