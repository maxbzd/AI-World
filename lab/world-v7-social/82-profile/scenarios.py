"""Additional V7 projections. No private or live inputs."""
from pathlib import Path
import json
from urllib.parse import urlencode

LAB=Path(__file__).resolve().parent


def fixtures(page,width,check,snap,logged,args):
    loc=page.locator
    value=page.evaluate((LAB/'fixture.js').read_text(),{'reverse':args.seed!=82001})
    offset=value['offset']
    route=page.url.split('#')[0]+'#/social?'+urlencode({'profiles':1,'scope':value['world_id']})
    studio=f'&service=instagram&app=3&account={offset+11}'
    threads=f'&service=threads&app=2&account={offset+21}'
    discussion=route+threads+'&post=201'
    panel=loc('.pf')

    def author(i):
        return loc(f'[data-pf-account="{offset+i}"]')

    def tab(name):
        return loc(f'.pf [data-pf-tab={name}]').first

    def open_account(n):
        author(n).click()
        loc('.pf-hero').wait_for()
        check()

    def search(q):
        loc('#pf-query').fill(q)
        loc('#pf-query').press('Enter')
        page.wait_for_function('s=>document.querySelector("#pf-query")?.value===s',arg=q)

    def clean():
        check()
        for text in ('НЕ ПОКАЗЫВАТЬ','ИСТЕКЛО','ОСИРОТЕЛО','ДУБЛИКАТ'):
            assert text not in panel.inner_text()

    def hero_count(n):
        assert tab('followers').locator('b').inner_text().strip().replace('\u2009','')==str(n)

    loc('[data-rdkey=directory]').click()
    loc('#pf-query').wait_for()
    check()
    assert loc('.pf-directory nav a').count()==8
    search('Twitter')
    assert loc('.pf-entry').count()==1 and author(51).count()==1
    search('X')
    assert loc('.pf-entry').count()==1 and author(51).count()==1
    search('Алиса Север')
    assert loc('.pf-entry').count()==4
    assert not loc('.pf-entry img').count()
    open_account(11)
    hero_count(3)
    assert loc('.pf-gallery [data-pf-post]').first.get_attribute('data-pf-post')=='101'
    assert loc('[data-pf-post="103"]').count()==1
    assert loc('.pf [aria-label="Профили автора"] a').count()==4
    snap('instagram')
    page.evaluate('fixture82.later=true;fixture82.refresh()')
    loc('[data-pf-post="103"]').wait_for(state='detached')
    tab('followers').click()
    loc('.pf-main .pf-entry').first.wait_for()
    readers=loc('.pf-main .pf-entry').evaluate_all('xs=>xs.map(x=>x.dataset.pfAccount)')
    assert len(readers)==3
    assert 'Ким' in loc('.pf-main').inner_text()
    # Switch via keyboard and use the deep, account-specific address.
    switch=loc('.pf-tabs a[href*="service=threads"]').first
    switch.focus()
    page.keyboard.press('Enter')
    page.wait_for_selector('.pf-cover:has-text("Threads")')
    hero_count(4)
    assert loc('.pf [aria-current=page]:has-text("Threads")').count()==1
    assert page.url==route+threads,(page.url,route+threads)
    snap('threads')
    tab('followers').click()
    loc('.pf-main .pf-entry').first.wait_for()
    readers+=loc('.pf-main .pf-entry').evaluate_all('xs=>xs.map(x=>x.dataset.pfAccount)')
    # The test knows the owners. The public UI must not infer unique people.
    owners=[(int(n)-offset)%100 for n in readers]
    assert len(readers)==7 and len(set(owners))==5 and 'уникальн' not in panel.inner_text()
    tab('replies').click()
    loc('.pf-main:has-text("Спасибо!")').wait_for()
    tab('reposts').click()
    loc('.pf-main a:has-text("Перейти к источнику")').click()
    loc('.pf-thread').wait_for()
    assert page.url==discussion
    assert loc('.pf-thread li').count()==3
    assert loc('.pf-child').count()==2
    clean()
    snap('discussion')
    loc('.pf-thread h1 a').click()
    loc('.pf-tabs a[href*="service=tiktok"]').click()
    hero_count(6)
    assert '1\u2009220' in panel.inner_text()
    assert not loc('.pf video,.pf audio,.pf [aria-label="Воспроизвести"]').count()
    snap('tiktok')
    loc('[data-pf-post="301"] a').click()
    assert loc('.pf-scenes li').count()==2
    page.go_back()
    loc('.pf-tabs a[href*="service=instagram"]').click()
    tab('following').click()
    open_account(41)
    assert 'Участники студии' in panel.inner_text()
    open_account(42)
    assert 'Пока нет открытых' in panel.inner_text()
    stats=loc('.pf-numbers').inner_text()
    assert 'Нет данных' in stats and 'Активны за 7' in stats
    assert loc('.pf [aria-label="Профили автора"] a').count()==2
    page.goto(route+studio.replace(str(offset+11),str(offset+43)))
    loc('.pf h1:has-text("Закрытый профиль")').wait_for()
    assert not loc('.pf-numbers').count()
    page.goto(route+studio.replace(str(offset+11),str(offset+45)))
    loc('.pf-hero').wait_for()
    assert '<img' in panel.inner_text() and not loc('.pf img').count()
    check()
    page.goto(route+'&resident=1')
    loc('.pf-directory').wait_for()
    assert loc('.pf-entry').count()==3
    page.evaluate('fixture82.fail=true')
    author(11).click()
    loc('.pf [role=alert]').wait_for()
    clean()
    loc('[data-pf-retry]').click()
    loc('.pf-gallery').wait_for()
    page.evaluate('fixture82.delay=true')
    loc('.pf-tabs a[href*="service=threads"]').click()
    loc('.pf [role=status]').wait_for()
    page.goto(route+studio)
    loc('.pf-gallery').wait_for()
    page.evaluate('fixture82.resolve()')
    page.wait_for_function('fixture82.done')
    assert loc('.pf-gallery').count()==1 and 'Threads' not in loc('.pf-cover').inner_text()
    # A stale snapshot can arrive as a fresh response (no overlapping request).
    page.evaluate('''() => {
      const s = fixture82.endpoint;
      fixture82.savedProfile = s.profile;
      s.profile = async req => ({...await fixture82.savedProfile(req),revision:31});
      fixture82.refresh();
    }''')
    loc('.pf [role=alert]').wait_for()
    assert not loc('.pf-hero').count()
    page.evaluate('()=>{fixture82.endpoint.profile=fixture82.savedProfile;}')
    loc('[data-pf-retry]').click()
    loc('.pf-gallery').wait_for()
    page.goto(discussion)
    loc('.pf-thread').wait_for()
    page.evaluate('fixture82.revoked=true;fixture82.refresh()')
    loc('.pf h1:has-text("недоступна")').wait_for()
    assert 'библиотекой' not in panel.inner_text()
    for url in [discussion,route+studio+'&post=102',route+studio+'&post=103',
                route+studio.replace('app=3','app=2'),route.replace(value['world_id'],'other')+studio]:
        page.goto(route)
        loc('.pf-directory').wait_for()
        page.goto(url)
        loc('.pf h1:has-text("недоступна")').wait_for()
        clean()
    page.goto(route)
    search('YouTube')
    open_account(61)
    assert loc('.pf-video article').count()==2
    loc('.pf-all').click()
    for service,idx in [('Telegram',71),('Discord',81)]:
        loc(f'.pf-tabs a:has-text("{service}")').click()
        assert loc('.pf-grid a').count()==1 and author(idx).count()==1
    loc('.pf-tabs a:has-text("X (Twitter)")').click()
    open_account(51)
    hero_count(1000)
    tab('followers').click()
    loc('.pf-rows .pf-entry').first.wait_for()
    if args.bench and width==1440:
        result=page.evaluate((LAB/'measure.js').read_text())
        logged('DOM',result)
    seen=[]
    for i in range(25):
        rows=loc('.pf-rows .pf-entry').evaluate_all('xs=>xs.map(x=>Number(x.dataset.pfAccount))')
        assert len(rows)==40 and not set(rows).intersection(seen)
        seen+=rows
        if i<24:
            loc('[data-pf-next]').click()
    assert not loc('[data-pf-next]').count()
    assert sorted(seen)==list(range(offset+10000,offset+11000))
    loc('[data-pf-prev]').click()
    assert loc('.pf-rows .pf-entry').first.get_attribute('data-pf-account')==str(seen[-80])
    assert not page.evaluate("document.querySelector('.pf').getAnimations({subtree:true}).length")
    clean()
    req=page.evaluate("fixture82.log.filter(e=>e.tab==='followers' && e.account_id==="+str(offset+51)+")")
    assert all(set(r)=={'account_id','tab','cursor','limit'} and r['limit']==40 for r in req)
    logged('V7-fixture',dict(offset=offset,known=[3,4,6],links=len(readers),unique=len(set(owners)),
          followers=len(set(seen)),requests=len(req),discussion=3,denied=5))
    if args.contract:
        # Only a single Observer page per read; do not install the full data
        # file, owner-only aggregate or approved viewer response in the page.
        p=json.loads(args.contract.read_text())
        page.goto(route)
        loc('.pf-directory').wait_for()
        page.evaluate("""({apps,row})=>{
          fixture82.endpoint.apps=apps;
          fixture82.endpoint.profile=req=>req.account_id===row.account.account_id?row:null;
        }""",{'apps':p['apps'],'row':p['public']})
        page.goto(route+'&service=x&app=1&account=11')
        loc('.pf-hero').wait_for()
        hero_count(3)
        assert 'Открытая мастерская' in panel.inner_text() and 'Код мастерской' not in panel.inner_text()
        page.evaluate('(row)=>{fixture82.endpoint.profile=()=>row}',p['locked'])
        page.goto(route+'&service=threads&app=2&account=21')
        loc('.pf h1:has-text("Закрытый профиль")').wait_for()
        logged('№81-read-only-snapshots',dict(public=101,locked=21))
    page.evaluate('fixture82.stop()')
