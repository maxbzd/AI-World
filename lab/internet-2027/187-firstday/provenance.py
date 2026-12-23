"""Native save corruption and valid-copy regression (separate fictional temporary profile)."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from check import KINDS, create, dbfacts, guard, new_data, path, select, server
from playwright.sync_api import sync_playwright

def set_marker(dbpath, value):
    with sqlite3.connect(dbpath) as db:
        db.execute("UPDATE meta SET value=? WHERE key='firstday.v1'", (json.dumps(value),))

def intact(c, id, origin):
    select(c, id)
    guard(c(path(id))['origin'] == origin, 'valid metadata changed')
    card = c('/api/resident/'+str(origin['focus']))
    guard(card.get('demonstration') is (origin['kind'] != 'from_zero'), 'invalid classification')
    guard('demonstration_status' not in card, 'valid resident classified unknown')

def variants(o):
    f = o['focus']
    other = (f % 12) + 1
    cases = {
        'version': {'version': 2},
        'natural_sample': {'natural_sample': True},
        'focus_zero': {'focus': 0},
        'focus_nonfounder': {'focus': 13},
        'focus_missing': {'focus': 4294967295},
        'unknown_kind': {'kind': 'bad'},
        'unsafe_seed': {'seed': 9007199254740992},
        'wrong_catalog': {'initial_catalog': 'base' if o['kind']=='from_zero' else 'empty'},
        'unrecognized_catalog': {'initial_catalog': 'other'},
    }
    if o['kind']=='from_zero':
        cases.update({'nonempty_ids': {'demonstration_ids': [f]}, 'worker_kind': {'kind': 'worker'}})
    else:
        cases.update({
            'empty_ids': {'demonstration_ids': []},
            'wrong_founder': {'demonstration_ids': [other]},
            'duplicate_ids': {'demonstration_ids': [f,f]},
            'extra_ids': {'demonstration_ids': [f,other]},
            'out_of_range_id': {'demonstration_ids': [4294967295]},
            'different_focus': {'focus': other},
            'from_zero_kind': {'kind': 'from_zero'},
        })
    return cases

def run(args):
    report = {'seed': args.seed, 'binary_sha256': hashlib.file_digest(args.binary.open('rb'),'sha256').hexdigest(), 'worlds':[], 'ui':None}
    with tempfile.TemporaryDirectory(prefix='provenance187-') as tmp:
        d = Path(tmp)/'data'
        new_data(d)
        for i,kind in enumerate(KINDS):
            with server(args.binary.resolve(),d) as (_,c):
                id,payload=create(c,kind,args.seed*20+i,args.seed+i)
                select(c,id)
                origin=c(path(id))['origin']
                initial=dbfacts(d/'worlds'/id/'world.db')
                # Exact and reseeded copies preserve the ORIGINAL provenance, including
                # a legitimate empty from_zero founder list.
                copy=c('/app/api/worlds/'+id+'/duplicate',{'name':'Exact copy','reseed':False})['id']
                fork=c('/app/api/worlds/'+id+'/duplicate',{'name':'New future','reseed':True})['id']
                for copy_id in [copy,fork]:
                    intact(c,copy_id,origin)
                guard(dbfacts(d/'worlds'/fork/'world.db')['events']==initial['events']+1,'reseed did not record an event')
            dbpath=d/'worlds'/id/'world.db'
            passed=[]
            for case,fields in variants(origin).items():
                set_marker(dbpath,{**origin,**fields})
                damaged=dbfacts(dbpath)
                with server(args.binary.resolve(),d) as (base,c):
                    select(c,id)
                    card=c('/api/resident/'+str(origin['focus']))
                    guard(card.get('demonstration_status')=='unknown' and 'demonstration' not in card, (kind,case,'dossier trusted malformed provenance'))
                    c(path(id),expected=404)
                    c(path(id)+'/advance',{},404)
                    c('/app/api/firstday',payload,409)
                    guard(next(w for w in c('/app/api/worlds')['worlds'] if w['id']==id)['demonstration'] is True,'damaged save included in ordinary samples')
                    if args.chromium and kind=='worker' and case=='empty_ids':
                        with sync_playwright() as p:
                            browser=p.chromium.launch(executable_path=args.chromium,headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--disable-background-networking'])
                            try:
                                ctx=browser.new_context(viewport={'width':900,'height':800},locale='ru',reduced_motion='reduce')
                                ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(('http://127.0.0.1:','data:','blob:')) else r.abort())
                                page=ctx.new_page();page.set_default_timeout(15000)
                                page.goto(base+'/#/people?r='+str(origin['focus']))
                                page.locator('[data-firstday-unknown]').wait_for()
                                guard(not page.locator('[data-firstday-demo]').count(),'invalid metadata still shown as confirmed')
                                page.screenshot(path=args.out/'unknown-dossier.jpg',type='jpeg',quality=70)
                                page.goto(base+'/menu/firstday.html?world='+id)
                                # Special route must show recovery navigation, not an advance button.
                                page.get_by_role('link',name='Мои миры').wait_for()
                                guard(not page.locator('#advance').count(),'corrupt marker exposed advance button')
                                report['ui']={'unknown_dossier_visible':True,'no_demo_badge':True,'no_advance_control':True}
                            finally:browser.close()
                guard(dbfacts(dbpath)==damaged,(kind,case,'denied operation changed journal'))
                passed.append(case)
            # Restore original marker on this TEST save; verify the legitimate world
            # is usable again without resetting its journal.
            set_marker(dbpath,origin)
            with server(args.binary.resolve(),d) as (_,c):
                intact(c,id,origin)
                guard(dbfacts(dbpath)==initial,'restoring provenance changed game journal')
                done=c(path(id)+'/advance',{})
                guard(done['day_done'] and done['now']==1440+done['start'],'legitimate advance failed')
                after=dbfacts(dbpath)
                c(path(id)+'/advance',{})
                guard(after==dbfacts(dbpath),'recovered advance repeated')
            report['worlds'].append({'kind':kind,'focus':origin['focus'],'cases':passed,'valid_exact_and_reseeded_copies':True,'recovered':True,'events_before':initial['events'],'events_after':after['events']})
            print('PASS',kind,len(passed),flush=True)
        with server(args.binary.resolve(),d) as (_,c):
            id=c('/app/api/worlds',{'name':'Ordinary control','residents':12,'seed':args.seed+3,'studio':False})['id']
            select(c,id)
            card=c('/api/resident/1')
            guard('demonstration' not in card and 'demonstration_status' not in card,'ordinary old save labeled')
            guard(next(w for w in c('/app/api/worlds')['worlds'] if w['id']==id)['demonstration'] is False,'ordinary sample excluded')
            c(path(id),expected=404)
            c(path(id)+'/advance',{},404)
            report['ordinary_unmarked']=True
    (args.out/'provenance.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print('PASS',sum(len(w['cases']) for w in report['worlds']),'damaged-marker cases',flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--binary',required=True,type=Path)
    a.add_argument('--seed',required=True,type=int)
    a.add_argument('--out',required=True,type=Path)
    a.add_argument('--chromium')
    args=a.parse_args();args.out.mkdir(parents=True,exist_ok=True)
    run(args)
