"""OFF entry point and an unseeded-by-seller world: no fabricated shops or automatic sale."""
import json
import os
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect
from desktop import desktop
from verify import reopen, read


with TemporaryDirectory() as profile, sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'),headless=True)
    with desktop(profile, enabled=False, binary=os.environ['BASE_BINARY']) as game:
        world=game.call('/app/api/worlds',dict(name='Старое сохранение',seed=140400,residents=16))['id']
        original=game.state()
        assert not original['tills']
    with desktop(profile, enabled=False) as game:
        reopen(game,world)
        p=browser.new_page(viewport={'width':768,'height':850},reduced_motion='reduce')
        p.goto(game.url+'/#/people?r=1')
        p.locator('.drawer .rh-actions').wait_for()
        assert p.get_by_role('link',name='Магазины').count()==0
        game.call('/api/stores?world_id='+world,status=404)
        assert game.state()==original
        p.close()
    with desktop(profile) as game:
        reopen(game,world)
        assert read(game)['offers']==[] and read(game,1)['products']==[]
        p=browser.new_page(viewport={'width':390,'height':850},reduced_motion='reduce')
        p.goto(game.url+'/#/people?r=1')
        p.get_by_role('link',name='Магазины').press('Enter')
        expect(p.locator('.empty')).to_be_visible()
        p.locator('#mode').press('Enter')
        expect(p.locator('#notice')).to_contain_text('нужна открытая фирма')
        expect(p.locator('#sell')).to_be_hidden()
        assert game.state()==original
        p.close()
    browser.close()
    print(json.dumps(dict(seed=140400,digest=original['digest'],head=original['head'],
                          off_links=0,off_api=404,on_offers=0,on_products=0,extra_events=0)))
