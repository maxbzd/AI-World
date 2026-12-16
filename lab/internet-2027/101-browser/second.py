"""Second-pass keyboard-only cases, beyond the original journey."""
from pathlib import Path
import tempfile, json
from playwright.sync_api import sync_playwright
from desktop import WIDTHS, desktop, free_port, client, snapshot, spawn
from journey import UI


def verify(ui,seed):
    p=ui.p
    w=spawn(ui.call,seed)
    before=snapshot(ui.call)
    p.goto(ui.base+'/#/social')
    p.locator('[data-browser-post]').first.press('Enter')
    ui.screen('post')
    first=ui.field('address').input_value()
    ui.ready('aside','person')
    ui.url('/post/'+str(w['posts'][1]['id']),new=True)
    ui.screen('post')
    assert ui.tabs()==3
    for expected in ['person','post','home']:
        ui.field('switch').last.press('Delete')
        ui.screen(expected)
    assert ui.tabs()==1
    p.reload()
    ui.screen('home')
    for expected in ['post','person','post']:
        ui.ready('reopen',expected)
    assert ui.tabs()==3, (ui.tabs(),'expected 3 real tabs, no phantom home')
    ui.field('switch').last.press('Home')
    ui.screen('post')
    assert ui.field('address').input_value()==first
    ui.field('switch').first.press('ArrowRight')
    ui.screen('person')
    ui.field('switch').nth(1).press('End')
    ui.screen('post')
    p.evaluate("() => { Storage.prototype.setItem=()=>{throw new Error('quota')}; }")
    ui.ready('new','home')
    assert ui.tabs()==4
    assert 'недоступно' in ui.panel.inner_text()
    ui.field('profile').select_option('2')
    ui.screen('home')
    assert ui.tabs()==1
    ui.field('profile').select_option('0')
    ui.screen('home')
    assert ui.tabs()==4,'lost in-memory tabs on profile switch'
    assert not ui.errors and not ui.writes
    assert snapshot(ui.call)==before
    return dict(seed=seed,width=ui.width,restored=3,memory_only=4,journal=before['journal'])


if __name__=='__main__':
    with sync_playwright() as pw:
        for i,width in enumerate(WIDTHS):
            with tempfile.TemporaryDirectory() as d,desktop(Path(d)/'world',free_port()) as base:
                ctx=client(pw,Path(d)/'profile',width)
                try:
                    print(json.dumps(verify(UI(ctx,base,width),101501+i)),flush=True)
                finally:
                    ctx.close()
