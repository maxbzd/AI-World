"""On clean base or OFF. The two broken strategies are negative controls only."""
import json
import os
import tempfile

from playwright.sync_api import sync_playwright
from host import launch, call


with tempfile.TemporaryDirectory() as profile, launch(profile, False) as (url, _), sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
    for i, width in enumerate((390, 768, 1440)):
        page = browser.new_page(viewport=dict(width=width, height=850))
        seed = 104001 + i
        created = call(page.request, url, '/app/api/worlds', dict(name=f'Клуб {seed}', residents=16, seed=seed))
        assert created['opened']
        w = call(page.request, url, '/api/world')
        page.goto(url + '/#/people?r=1')
        page.locator('.drawer .rh-actions').wait_for(timeout=8000)
        links = page.locator('.drawer [href*="forms.html"]').count()
        status = page.request.get(url + '/api/forms?world_id=' + created['id']).status
        assert links == 0 and status == 404
        head = call(page.request, url, '/api/events?limit=1')['head_seq']
        old, new = 12345, 12346
        seen = [dict(available=1, price=old) for _ in range(2)]
        local_accepted = sum(tab['available'] > 0 for tab in seen)
        latest_over = new - seen[0]['price']
        assert (local_accepted, latest_over) == (2, 1)
        print(json.dumps(dict(seed=seed, width=width, digest=w['digest'],
                              minute=w['now_minutes'], head=head, api=status, links=links,
                              synthetic_A_seats=local_accepted, synthetic_B_over=latest_over)))
        page.close()
    browser.close()
