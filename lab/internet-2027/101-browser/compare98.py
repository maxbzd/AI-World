"""Compare an in-memory #98 bookmark and persisted #101 bookmark on the same save."""
import json
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import sync_playwright

from desktop import client, desktop, free_port, snapshot, spawn
from journey import UI


def compare(ui, seed):
    p=ui.p
    world=spawn(ui.call,seed)
    start=snapshot(ui.call)
    p.goto(ui.base+'/#/internet')
    net=lambda name:p.locator('[data-net="'+name+'"]')
    shell=lambda name:p.locator('.net98[data-page="'+name+'"]').wait_for()
    def firefox():
        shell('home')
        net('personal').click()
        net('browser').select_option('1')
        assert net('browser').input_value()=='1'
    firefox()
    p.locator('[data-zone=directory]').press('Enter')
    shell('site')
    net('save').press('Enter')
    net('home').press('Enter')
    shell('home')
    assert p.locator('[data-zone=saved]').count()==1
    p.reload()
    firefox()
    shell_after=p.locator('[data-zone=saved]').count()
    assert shell_after==0
    net('open101').press('Enter')
    ui.screen('home')
    assert ui.field('profile').input_value()=='1'
    ui.url('/post/'+str(world['posts'][0]['id']))
    ui.screen('post')
    ui.ready('star','post')
    p.reload()
    ui.screen('post')
    assert ui.field('profile').input_value()=='1'
    ui.ready('saved','saved')
    browser_after=ui.field('visit').count()
    assert browser_after==1
    assert snapshot(ui.call)==start and not ui.writes and not ui.errors
    return dict(seed=seed,world_id=world['world_id'],journal=start['journal'],
                shell_after=shell_after,browser_after=browser_after)


if __name__=='__main__':
    with sync_playwright() as pw,tempfile.TemporaryDirectory() as d:
        with desktop(Path(d)/'data',free_port(),sys.argv[1],sys.argv[2]) as base:
            ctx=client(pw,Path(d)/'profile',768)
            ui=UI(ctx,base,768)
            try:
                print(json.dumps(compare(ui,101401)))
            except Exception:
                ui.info()
                raise
            finally:
                ctx.close()
