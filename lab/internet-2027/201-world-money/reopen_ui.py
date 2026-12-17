"""Reopen the SAME file before delivery; a new opening must reject the old confirmation."""
import json, os, sys, tempfile
from playwright.sync_api import sync_playwright, expect
from receipt_ui import Desktop, draft, dbstate
def check(b,exe,seed,width):
    with tempfile.TemporaryDirectory() as data, Desktop(exe,data) as app:
        wid=app.create(seed); cash=app.cash(); before=dbstate(app,wid)
        page=b.new_page(viewport={'width':width,'height':900})
        got=[]
        def send(route):
            if not route.request.url.startswith(app.url+'/'): return route.abort()
            if route.request.url!=app.url+'/api/god':return route.continue_()
            if not got: app.open(wid)
            res=route.fetch();got.append((res.status,route.request.post_data_json))
            return route.fulfill(response=res)
        page.route('**/*',send);page.goto(app.url);page.wait_for_timeout(600)
        draft(page,1337).click()
        expect(page.locator('.gw-back')).to_have_count(0)
        page.wait_for_function('id=>__aiw?.R.world.value?.world_id===id',arg=wid)
        assert dbstate(app,wid)==before and app.cash()==cash and got[0][0]==412
        page.keyboard.press('Alt+g');page.locator('[data-sel="1"]').check()
        page.locator('.gw-tile[data-key=misc]').click()
        page.locator('[data-f=rename]').fill('Лабораторный персонаж')
        page.locator('[data-ck=rename]').check();page.locator('#gd-go').click()
        page.locator('[data-confirm=yes]').click();expect(page.locator('.gw-back')).to_have_count(0)
        rows=app.journal(wid)[len(before[0]):];assert len(rows)==1 and rows[0][2]=='god'
        assert len(got)==2 and got[1][0]==200 and got[1][1]['ops']==[{'op':'rename','name':'Лабораторный персонаж'}]
        assert app.cash()==cash and app.snap()['residents'][0]['name']=='Лабораторный персонаж'
        page.close();return dict(seed=seed,width=width,old_confirm=412,receipt_count=0,rename=200,new_rows=len(rows),cash_delta=0)
if __name__=='__main__':
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.environ['CHROMIUM'],args=['--no-sandbox'])
        for i,w in enumerate((390,1440)): print(json.dumps(check(b,sys.argv[1],int(sys.argv[2])+i,w)),flush=True)
        b.close()
