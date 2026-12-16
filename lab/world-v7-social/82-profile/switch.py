"""№99 regression, old and new UIs against the same disposable Desktop."""
import json


def switch(page,base,save,seed,api,state,mode):
    before=state()
    empty=api('/app/api/worlds',dict(name='Пустой мир',seed=seed+1000,residents=60))['id']
    untouched=state()
    assert empty!=save and not api('/api/world')['posts']
    page.route('**/api/events?*',lambda r:r.fulfill(status=503,json={'error':'test'}))
    page.goto(base+'/#/people')
    page.reload()
    page.locator('[data-page=social]:visible').first.click()
    retry=page.locator('[data-retry-history]')
    retry.wait_for()
    assert page.locator('.sx-post').count()==0
    def opened():
        return page.evaluate("async()=> (await import('/app/core/store.js')).world().world_id")
    assert opened()==empty
    page.unroute('**/api/events?*')
    api('/app/api/worlds/'+save+'/open',{})
    assert state()==before
    requests=[]
    page.on('request',lambda r:requests.append('history') if '/api/events?' in r.url else None)
    page.evaluate("""() => {
        window.exposed82 = false;
        new MutationObserver(() => {
          if (document.querySelector('.sx-post, .pf-hero')) window.exposed82=true;
        }).observe(document.body,{subtree:true,childList:true});
    }""")
    retry.press('Enter')
    if mode=='stock':
        page.locator('.sx-post').first.wait_for()
        assert opened()==empty and requests
        page.reload()
    else:
        refresh=page.locator('[data-pf-reload]')
        refresh.wait_for()
        assert not requests and not page.evaluate('window.exposed82')
        assert not page.locator('.sx-post, .pf-hero').count()
        refresh.click()
    page.locator('.sx-post').first.wait_for()
    assert opened()==save and state()==before
    # Without a switch, a temporary failure must remain recoverable.
    page.route('**/api/events?*',lambda r:r.fulfill(status=503,json={'error':'test'}))
    page.reload()
    page.locator('[data-retry-history]').wait_for()
    page.unroute('**/api/events?*')
    page.locator('[data-retry-history]').press('Enter')
    page.locator('.rd-warning').wait_for(state='hidden')
    page.locator('.sx-post').first.wait_for()
    assert opened()==save and state()==before
    assert await_done(page)
    api('/app/api/worlds/'+empty+'/open',{})
    assert state()==untouched
    api('/app/api/worlds/'+save+'/open',{})
    assert state()==before
    print(json.dumps(dict(case='switch-after-503',mode=mode,seed=seed,
        mixed=mode=='stock',same_world_retry=True,reloaded=True,empty=untouched,populated=before)),flush=True)


def await_done(page):
    return page.evaluate("""async () => {
      const {SX}=await import('/app/core/social.js');
      return SX.history.state==='done' && SX.posts.size>0;
    }""")
