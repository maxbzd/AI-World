"""Read the longest conversation in both directions, including taller-than-viewport items."""
from pathlib import Path
import json
import os
import tempfile

from playwright.sync_api import sync_playwright

from accept import check, settle
from desktop import desktop
from edges import opened, repaint


def traverse(page, keys, direction):
    pressed = 0
    for i, expected in enumerate(keys):
        for attempt in range(40):
            actual = page.evaluate("document.activeElement.dataset.rdkey")
            if actual == expected:
                break
            check(i and actual == keys[i-1], 'wrong message', direction, expected, actual)
            page.keyboard.press(direction)
            pressed += 1
            page.evaluate('new Promise(r => requestAnimationFrame(()=>requestAnimationFrame(r)))')
        else:
            raise AssertionError(('reader stuck', direction, expected, actual))
        check(page.evaluate("""()=>{
            const bound=document.querySelector('.chat-body').getBoundingClientRect();
            const m=document.activeElement.getBoundingClientRect();
            return m.bottom > bound.top && m.top < bound.bottom;
        }"""), 'off screen', expected)
        if i == len(keys)//2:
            repaint(page)
            check(page.evaluate('document.activeElement.dataset.rdkey') == expected)
    return pressed


def main(browser, root):
    with desktop(root, os.environ['BASE']) as a:
        world = a.create(182001)
        for days in (14, 76):
            a.api('/api/run', {'days':days})
        before = a.snapshot()
        p, errors = opened(browser, a, 200)
        settle(p)
        counts = list(map(int, p.locator('.thread .tcnt').all_text_contents()))
        p.locator('.thread').nth(counts.index(max(counts))).press('Enter')
        keys = p.locator('.msg').evaluate_all('els => els.map(e=>e.dataset.rdkey)')
        check(len(keys) == len(set(keys)) == max(counts) and len(keys)>10)
        tall = p.locator('.msg').evaluate_all('els=>els.filter(e=>e.offsetHeight>e.parentElement.clientHeight).length')
        check(tall > 0, 'no oversized messages')
        p.keyboard.press('Home')
        down = traverse(p, keys, 'ArrowDown')
        up = traverse(p, list(reversed(keys)), 'ArrowUp')
        p.close()
        check(not errors and before == a.snapshot(), errors)
        print(json.dumps(dict(seed=182001, world_id=world, snapshot=before,
                              keys=keys, tall=tall, down=down, up=up)))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        bw = pw.chromium.launch(executable_path=os.environ['CHROMIUM'], args=['--no-sandbox'])
        main(bw,Path(tmp))
        bw.close()
