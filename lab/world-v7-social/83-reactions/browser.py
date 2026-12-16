"""Chromium smoke of the actual Rust fixture projection + ES widget."""
import argparse
import os
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from serve import make_server

def check(binary, dest):
    server = make_server(binary)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    dest.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER"), headless=True)
        for width, height in [(1280, 940), (390, 880)]:
            pg = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
            pg.set_default_timeout(7000)
            requests = []
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.on("request", lambda r: requests.append((r.method, r.url)))
            pg.goto(url)

            def expect(post, tab="comments"):
                pg.wait_for_selector(f'#thread[data-post="{post}"][data-tab="{tab}"]:not([aria-busy])')
                assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert pg.evaluate("[...document.querySelectorAll('.d83-entry, .d83-post')].every(x=>x.scrollWidth<=x.clientWidth+1)")

            def shot(name, preferred):
                if width != preferred:
                    return
                pg.evaluate("scrollTo(0,0)")
                pg.screenshot(path=dest / f"{name}-{width}.jpg", type="jpeg", quality=82)
            def switch(post):
                pg.locator(f'[data-place="{post}"]').click()
                expect(post)

            expect(111)
            assert pg.locator(".d83-entry").count() == 3
            shot("quote", 1280)
            pg.locator(".d83-origin").press("Enter")
            expect(101)
            pg.locator(".d83-post .d83-person").click()
            assert "@vera" in pg.locator("dialog").inner_text()
            pg.keyboard.press("Escape")
            for key in ["likes", "reposts", "quotes", "copies"]:
                pg.locator(f'button[data-tab="{key}"]').click()
                expect(101, key)
                assert pg.locator(".d83-entry").count()==(2 if key=="likes" else 1)
            pg.locator(".d83-entry .d83-link").click()
            expect(112)
            assert "Отдельная публикация" in pg.locator(".d83-flavor").inner_text()
            switch(103)
            shot("threads",390)
            pg.locator(".d83-parent").last.press("Enter")
            assert pg.evaluate("document.activeElement===document.querySelector('.d83-entry')")
            switch(104)
            assert "переслал" in pg.inner_text("#context") and "Сохранено" in pg.inner_text("#context")
            assert pg.locator(".d83-entry").count()==0
            shot("telegram",1280)
            switch(105)
            assert "Комната" in pg.inner_text("#context")
            shot("discord",390)
            switch(106)
            assert "14" in pg.inner_text(".d83-estimate")
            assert "0" in pg.inner_text("button[data-tab='comments']")
            switch(110)
            assert pg.locator(".d83-entry").count()==17
            n=17
            while n<513:
                pg.locator(".d83-more").click()
                n=min(n+17,513)
                pg.wait_for_function("n=>document.querySelectorAll('.d83-entry').length===n",arg=n)
            assert pg.evaluate("new Set([...document.querySelectorAll('.d83-entry')].map(x=>x.dataset.event)).size") == 513
            assert not pg.locator(".d83-more").count()
            pg.locator(".d83-parent").last.click()
            assert pg.evaluate("document.activeElement.dataset.event")== "1"
            # Stale read races, markup in posts, and loss of permission on the next page.
            await_result = pg.evaluate("""async () => {
              const {mountDiscussion}=await import('/discussion83.js');
              const holder=document.createElement('div');document.body.append(holder);
              const sample=await (await fetch('/page?post_id=111&tab=comments&after=0')).json();
              let release, hidden=false;
              const view=mountDiscussion(holder,{post_id:111,thread:async q=>{
                if(hidden)return null;
                if(q.post_id===111)return new Promise(ok=>release=()=>ok(sample));
                return {...sample,post:{...sample.post,post_id:777,text:'<img onerror="alert(1)">'},next:523};
              }});
              await view.open(777);release();await new Promise(r=>setTimeout(r,5));
              if(holder.querySelector('img')||!holder.textContent.includes('<img'))return false;
              hidden=true;holder.querySelector('.d83-more').click();
              await new Promise(r=>setTimeout(r,5));
              return !holder.textContent.includes('<img')&&!holder.querySelector('.d83-entry')&&holder.textContent.includes('недоступно');
            }""")
            assert await_result
            assert not errors, errors
            assert all(m=="GET" and u.startswith(url+"/") for m,u in requests)
            print(width,"OK",len(requests),"local GET; no mutations; 513 distinct comments; stale/XSS/ACL OK")
            pg.close()
        browser.close()
    server.shutdown()
    server.server_close()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("binary", type=Path)
    ap.add_argument("dest",type=Path)
    args=ap.parse_args()
    check(args.binary.resolve(), args.dest)
