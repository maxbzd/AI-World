"""Separate actual WebGL console errors from JS exceptions, without mocking API failures."""
import json
from pathlib import Path
import sys

from compare import CASES, browser_for, desktop, ready, sync_playwright
from scenarios import open_day, settled


def run(exe, target):
    results = {}
    with desktop(exe) as (base, call), sync_playwright() as p, browser_for(p) as browser:
        for city, hero, date in CASES:
            page = browser.new_page(viewport={'width':1150,'height':750},reduced_motion='reduce')
            page.set_default_timeout(90000)
            issues = []
            phase = 'initial'
            page.on('console', lambda msg: issues.append((phase,msg.text[:300])) if msg.type=='error' else None)
            page.on('pageerror', lambda msg: issues.append((phase,str(msg)[:300])))
            page.goto(base+'/#/world?city='+city)
            frame = page.wait_for_selector('#wd-frame').content_frame()
            assert ready(frame)['city']==city
            frame.wait_for_function('window.frameElement.cityWorld.snapshot?.residents.length > 0')
            phase='panel'
            open_day(frame,hero,date)
            phase='home'
            frame.click('[data-home]')
            settled(frame)
            if city=='kyiv':
                phase='employer'
                frame.click('[data-seq="1422"]')
                settled(frame)
            else:
                phase='trip-without-district'
                before=ready(frame)
                frame.click('#follow-change')
                frame.fill('#follow-search','2')
                frame.click('[data-resident="2"]')
                frame.select_option('#follow-date','2019-01-15')
                frame.click('[data-seq="522"]')
                assert 'другой город' in frame.locator('#follow-caption').inner_text()
                assert (before['x'],before['z'])==(ready(frame)['x'],ready(frame)['z'])
            phase='exit'
            frame.click('#follow-exit')
            ready(frame)
            page.wait_for_timeout(300)
            page.context.close()
            results[city]=issues
            print(city,issues,flush=True)
    Path(target).write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
    assert not any(results.values()),results


if __name__=='__main__':
    run(*sys.argv[1:])
