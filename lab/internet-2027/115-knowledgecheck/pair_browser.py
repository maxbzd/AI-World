"""Exact native R6 fixture only. Chromium through file://; no network or writes to game."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run(page, snapshot, width, out):
    data=json.loads(snapshot.read_text())
    docs=sorted(data["posts"],key=lambda p:p["target"]["id"])
    assert len(docs)==2 and "personal" not in data
    first,second=(p["target"] for p in docs)
    assert first["source_seq"]==second["source_seq"] and first["author"]==second["author"]
    assert second["id"]==first["id"]+1 and docs[0]["text"]!=docs[1]["text"]
    page.locator("#file").set_input_files(snapshot)
    rows=page.locator("#rows")
    cards=rows.locator("article")
    expect(cards).to_have_count(2)
    expect(page.locator("#private")).to_be_disabled()
    expected={p["target"]["id"]:p["text"] for p in docs}
    if width==390:
        page.screenshot(path=out/"pair-390-list.png")
    shifts=[]
    for key,body in expected.items():
        query=page.locator("#query")
        query.fill("№"+str(key))
        expect(cards).to_have_count(1);expect(cards).to_contain_text(body)
        open_button=cards.get_by_role("button")
        open_button.focus()
        before=page.evaluate("window.scrollY")
        page.keyboard.press("Enter")
        detail=page.locator("#detail");expect(detail).to_be_visible()
        expect(detail).to_contain_text(body)
        expect(detail).to_contain_text("№"+str(key)+" · Автор №"+str(first["author"]))
        expect(detail).to_contain_text("Событие "+str(first["source_seq"])+" · v1")
        assert all(text not in detail.inner_text() for other,text in expected.items() if other!=key)
        if width in (768,1440) and key==second["id"]:
            page.screenshot(path=out/f"pair-{width}-second.png")
        page.keyboard.press("Escape")
        expect(open_button).to_be_focused();expect(detail).to_be_hidden()
        shifts.append(abs(before-page.evaluate("window.scrollY")))
        assert shifts[-1]<=1
    query.fill("");expect(cards).to_have_count(2)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#clear").click();expect(page.locator("#work")).to_be_hidden()
    assert rows.inner_text()==""
    return {"width":width,"ids":list(expected),"sequence":first["source_seq"],"two_distinct_details":True,
       "private_disabled":True,"back_px":shifts,"overflow":False}


def main():
    if not __debug__: raise RuntimeError("asserts required")
    a=argparse.ArgumentParser()
    for k in ("page","snapshot","out","browser"):
        a.add_argument("--"+k,type=lambda x:Path(x).resolve(),required=True)
    args=a.parse_args();args.out.mkdir(exist_ok=True,parents=True)
    before=sha256(args.snapshot.read_bytes()).hexdigest()
    with sync_playwright() as p:
        for width in (390,768,1440):
            b=p.chromium.launch(executable_path=str(args.browser),args=["--no-sandbox","--disable-dev-shm-usage"])
            try:
                c=b.new_context(viewport={"width":width,"height":900},offline=True,locale="ru-RU")
                page=c.new_page();errors=[];external=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.on("request",lambda r: external.append(r.url) if r.url.startswith(("http:","https:")) else None)
                page.goto(args.page.as_uri());row=run(page,args.snapshot,width,args.out)
                assert not errors and not external and before==sha256(args.snapshot.read_bytes()).hexdigest()
                row.update(browser=b.version,source_file_unchanged=True,errors=errors,external=external)
                print(json.dumps(row,ensure_ascii=False),flush=True);c.close()
            finally:b.close()
if __name__=="__main__":main()
