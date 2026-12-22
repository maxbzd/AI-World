"""Run in an isolated worktree with the selected, real #98 and #178 code applied."""
import argparse,json,pathlib,tempfile
from playwright.sync_api import sync_playwright
from check import server,new_data,guard,path,dbfacts
a=argparse.ArgumentParser();a.add_argument('--binary',required=True,type=pathlib.Path);a.add_argument('--chromium',required=True);a.add_argument('--out',required=True,type=pathlib.Path);args=a.parse_args()
args.out.mkdir(exist_ok=True,parents=True)
with tempfile.TemporaryDirectory(prefix='joint187-') as tmp, sync_playwright() as p:
    d=pathlib.Path(tmp)/'data';new_data(d)
    b=p.chromium.launch(executable_path=args.chromium,headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--disable-background-networking'])
    try:
        with server(args.binary.resolve(),d) as (base,c):
            ctx=b.new_context(viewport={'width':1024,'height':850},locale='en',reduced_motion='reduce')
            ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(('http://127.0.0.1:','data:','blob:')) else r.abort())
            page=ctx.new_page();page.set_default_timeout(20000);page.goto(base+'/menu/');page.locator('[data-firstday]').click();page.locator('[data-start=service]').click();page.locator('#focus').wait_for()
            id=page.url.split('world=')[1];s=c(path(id));who=next(r for r in s['residents'] if r['id']==s['origin']['focus']);db=d/'worlds'/id/'world.db';before=dbfacts(db)
            page.get_by_role('button',name='Enter the full R6 world').click();page.locator('#play-tabs').wait_for()
            page.goto(base+'/#/people?r='+str(who['id']));page.locator('[data-firstday-demo]').wait_for();page.locator('[data-act=internet]').click()
            page.wait_for_function("document.querySelector('.net98 h1')?.textContent=== "+json.dumps(who['name']))
            guard(dbfacts(db)==before,'opening #98 public profile wrote game data')
            profile98=page.locator('.net98 h1').inner_text();page.screenshot(path=args.out/'joint98.jpg',type='jpeg',quality=66)
            page.locator('#play-open').click();page.get_by_text('Мой герой',exact=True).first.click();page.wait_for_url('**/player.html');page.locator('#profile').wait_for()
            guard(c('/api/player')['world_id']==id and not c('/api/player')['profile'],'#178 auto-created hero')
            page.locator('#player').click();page.locator('#enroll').wait_for();guard(dbfacts(db)==before,'view or mode switch wrote a resident')
            page.locator('#enroll').click();page.locator('#work').wait_for();after=dbfacts(db)
            guard(after['events']>before['events'] and after['origin']==before['origin'],'no distinct journal action')
            guard(len(c('/api/world')['residents'])==13,'wrong population after voluntary enrollment')
            page.screenshot(path=args.out/'joint178.jpg',type='jpeg',quality=66)
            page.goto(base+'/menu/firstday.html?world='+id);page.locator('#advance').click();page.wait_for_function('document.querySelector("#advance")?.disabled')
            outcome=c(path(id));guard(outcome['day_done'] and len(outcome['residents'])==13,'failed joint day')
            result={'dep98':'b3779cda835413c33c195e8c1937992ba5e9a599','dep178':'94f195249d2e2cc549219a101f1ddb2b08ef6e6b','dep155':'not composed; August not accepted','seed':s['origin']['seed'],'focus_id':who['id'],'real_98_profile':profile98,'events_before':before['events'],'events_after_enrollment':after['events'],'events_after_day':dbfacts(db)['events'],'residents':13,'elapsed_game_minutes':outcome['now']-s['now'],'origin_preserved':True,'paid_calls':0}
            (args.out/'joint.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print('PASS',result);ctx.close()
    finally:b.close()
