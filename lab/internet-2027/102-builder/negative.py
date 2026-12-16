"""Adversarial transport timing on a synthetic profile; successful writes always reach real R6."""
from desktop import desktop, call
from journey import press, enter
from playwright.sync_api import sync_playwright
import argparse
import json
import os
import tempfile


def check(p, base, world):
    def api(path, data=None):
        return call(p.request,base,path,data)
    people=[x['id'] for x in api('/api/world')['residents'] if x['age']>=18]
    owner, editor, visitor=people[:3]
    def headers(actor):
        return {'X-AIWorld':'1','X-Builder-Actor':str(actor)}
    def inspect(actor, **query):
        r=p.request.post(base+'/api/builder/desk',headers=headers(actor),data=dict(world_id=world,**query))
        assert r.ok and 'no-store' in r.headers['cache-control']
        return r.json()
    def write(action, page_id, who=owner, via=None):
        snapshot=inspect(who)
        body=dict(world_id=world,actor=who,request_id=f"probe:{snapshot['revision']}",
                  target=page_id,expected_revision=snapshot['revision'],expected_minute=snapshot['minute'],action=action)
        res=p.request.post(base+'/api/builder',headers=headers(via or who),data=body)
        assert res.ok, res.status
        return res.json()
    def head():
        return api('/api/events?limit=500')['head_seq']
    initial=head()
    # Empty list and failed read are different. Cancel ignores a late, real response.
    landing=base+f'/builder.html?world_id={world}&actor={owner}'
    p.route("**/api/builder?*",lambda route: route.abort(),times=1)
    p.goto(landing)
    p.get_by_role('button',name='Повторить открытие').wait_for()
    deferred=[]
    p.route('**/api/builder?*',lambda route:deferred.append(route),times=1)
    press(p,'Повторить открытие')
    p.get_by_text("Загружаем…").wait_for()
    for _ in range(30):
        p.wait_for_timeout(30)
        if deferred:
            break
    assert len(deferred)==1
    press(p,'Отменить загрузку')
    deferred[0].continue_()
    p.wait_for_timeout(150)
    assert p.get_by_text('Загрузка отменена.').is_visible()
    press(p,'Вернуться к списку')
    p.get_by_text('Публикаций пока нет.').wait_for()
    press(p,'Редактор · режим Бога за №'+str(owner))
    press(p,'Создать страницу')
    p.get_by_label('Заголовок страницы').fill("Не для ленты")
    p.locator('textarea').fill("<i>Набросок внутри мира</i>")
    assert not p.locator('aside i').count()
    assert head()==initial

    def lose_reply(route):
        response=route.fetch()
        assert response.ok and response.json()['accepted']
        route.abort()
    p.route("**/api/builder", lose_reply, times=1)
    press(p,'Создать черновик')
    press(p,'Подтвердить')
    p.get_by_role("button",name="Повторить операцию").wait_for()
    assert head()==initial+1
    press(p,'Повторить операцию')
    p.get_by_text("Уже записано",exact=False).wait_for()
    assert head()==initial+1
    pid=initial+1
    assert not inspect(visitor,page_id=pid)['data']
    assert not write({'kind':'publish'},pid,via=visitor)['accepted']
    assert head()==initial+1
    assert p.request.post(base+'/api/builder/desk',data={'world_id':world}).status==403
    assert p.request.get(base+f'/api/builder?world_id={world}&page_id={pid}').status==400
    assert 'Не для ленты' not in str(api('/api/events?limit=500'))
    def share(allow):
        return write({'kind':'collaborate','payload':{'editor':editor,'allow':allow}},pid)
    assert share(True)['accepted']
    enter(p,base,editor)
    intercepted=[]
    def revoke_before_delivery(route):
        response=route.fetch()
        assert response.json()['data']['content']['title']=='Не для ленты'
        assert share(False)['accepted']
        intercepted.append(True)
        route.fulfill(response=response)
    p.route('**/api/builder/desk',revoke_before_delivery,times=1)
    press(p,'Править')
    p.locator('form, #notice.error').first.wait_for()
    assert intercepted and inspect(editor,page_id=pid)['data'] is None
    assert not p.locator('form').count(), 'obsolete private reply displayed after access revoked'
    assert 'Не для ленты' not in p.locator('body').inner_text()
    assert write({'kind':'publish'},pid)['accepted']
    old=f"/builder.html?world_id={world}&site_id={pid}&page_id={pid}&version=1"
    p.goto(base+old)
    p.locator("article.publication").wait_for()
    assert not p.locator('article i').count() and '<i>' in p.locator("article").inner_text()
    clone=api('/app/api/worlds/'+world+'/duplicate',dict(name="Копия",reseed=False))['id']
    assert clone!=world
    api('/app/api/worlds/'+clone+'/open',{})
    p.goto(base+old)
    p.locator('.error').wait_for()
    assert not p.locator('article').count()
    assert p.request.get(base+'/api/builder?world_id='+clone).status==409
    assert p.request.get(base+'/api/builder?world_id='+world).status==409
    api('/app/api/worlds/'+world+'/open',{})
    assert head()==initial+4
    return dict(initial=initial,head=head(),lost_ack_replayed=True,revoked_before_render=True,
                switch_rejected=True,world=world,clone=clone,late_reply_discarded=True)


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--seed',type=int,default=102003)
    args.add_argument('--legacy',default=os.environ.get('AIWORLD_LEGACY'))
    options=args.parse_args()
    with tempfile.TemporaryDirectory() as data,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'),headless=True)
        p=browser.new_page(viewport=dict(width=390,height=850),reduced_motion='reduce')
        p.set_default_timeout(6000)
        with desktop(data,False,options.legacy) as base:
            old=call(p.request,base,'/app/api/worlds',dict(name="Старый",residents=16,seed=options.seed))
            before=call(p.request,base,'/api/world')['digest']
        with desktop(data) as base:
            call(p.request,base,'/app/api/worlds/'+old['id']+'/open',{})
            assert before==call(p.request,base,'/api/world')['digest']
            print(json.dumps(dict(seed=options.seed,legacy=bool(options.legacy),**check(p,base,old['id']))))
        browser.close()
