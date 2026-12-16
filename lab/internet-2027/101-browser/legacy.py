"""Create a real pre-#80 profile on an isolated Desktop, reopen a physical copy."""
import json
import os
from pathlib import Path
import shutil
import tempfile

from playwright.sync_api import sync_playwright

from desktop import api, client, desktop, free_port, snapshot, spawn, WIDTHS
from journey import UI


def run(pw,tmp):
    profile=tmp/'old-profile'
    port=free_port()
    original, copy = tmp/'original', tmp/'backup'
    with desktop(original,port,os.environ['OLD_HOME'],os.environ['OLD_BINARY']) as base:
        ctx=client(pw,profile,768)
        call=api(ctx,base)
        w=spawn(call,101251)
        wid=w['world_id']
        before=snapshot(call)
        p=ctx.pages[0]
        p.goto(base+'/#/social')
        p.locator('.sx-post').first.wait_for(timeout=7500)
        assert not p.locator('[data-browser-post]').count()
        p.evaluate("localStorage.setItem('legacy101.check','intact')")
        ctx.close()
    shutil.copytree(original,copy)
    with desktop(copy,port) as base:
        for width in WIDTHS:
            ctx = client(pw,profile,width)
            ui = UI(ctx,base,width)
            try:
                ui.call('/app/api/worlds/'+wid+'/open',{})
                assert snapshot(ui.call)==before
                ui.p.goto(base+'/#/social')
                ui.p.locator('[data-browser-post]').first.press('Enter')
                ui.screen('post')
                assert ui.p.evaluate("localStorage.getItem('legacy101.check')")=='intact'
                assert snapshot(ui.call)==before and not ui.errors and not ui.writes
            except Exception:
                ui.info()
                raise
            finally:
                ctx.close()
    return dict(world_id=wid,before=before,widths=WIDTHS)


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d,sync_playwright() as pw:
        print(json.dumps(run(pw,Path(d))))
