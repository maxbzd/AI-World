"""Wrong key in a delivered receipt is not success. Explicit retry consults SQLite."""
import json, os, sys, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path.cwd()/'lab/internet-2027/196-money'))
from browser import Desktop,draft
from check import dbstate,assert_entry
def run(browser,exe,width,seed):
    with tempfile.TemporaryDirectory() as data, Desktop(exe,data) as app:
        wid=app.create(seed);cash=app.cash();events=dbstate(app,wid)[0];received=[];sent=[]
        page=browser.new_page(viewport={'width':width,'height':900})
        def accept(route):
            if not route.request.url.startswith(app.url+'/'):return route.abort()
            if route.request.url!=app.url+'/api/god': return route.continue_()
            sent.append(route.request.post_data_json);resp=route.fetch(); body=resp.json()
            received.append(body.copy())
            if len(sent)==1:
                body['id']='not-the-confirmed-id';return route.fulfill(response=resp,json=body)
            return route.fulfill(response=resp)
        page.route('**/*',accept);page.goto(app.url);page.wait_for_timeout(550)
        draft(page,-12345).click()
        expect(page.locator('#gw-status')).to_contain_text('Нет подтверждения')
        assert_entry(app,wid,events,cash,-12345,1);assert len(sent)==1
        page.locator('#gd-go').click();yes=page.locator('[data-confirm=yes]')
        expect(yes).to_have_text('Повторить с тем же кодом'); yes.click()
        expect(page.locator('.gw-back')).to_have_count(0)
        assert len(sent)==2 and sent[0]==sent[1]
        assert received[0]['seq']==received[1]['seq'] and received[1]['replayed']
        delta=assert_entry(app,wid,events,cash,-12345,1)
        page.close();return dict(width=width,seed=seed,posts=2,replayed=True,cash_minor=delta[0],entries=delta[1])
if __name__=='__main__':
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ['CHROMIUM'],args=['--no-sandbox'])
        for i,w in enumerate([390,1440]):
            print(json.dumps(run(b,sys.argv[1],w,int(sys.argv[2])+i)),flush=True)
        b.close()
