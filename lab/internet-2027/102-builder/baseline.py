"""Run on the unchanged base and on the candidate with experiment OFF."""
import json
import os
import tempfile
from playwright.sync_api import sync_playwright
from desktop import desktop, call


with tempfile.TemporaryDirectory() as data, sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'), headless=True)
    with desktop(data, enabled=False) as base:
        for i, width in enumerate((390, 768, 1440)):
            p = browser.new_page(viewport={'width': width, 'height': 850}, reduced_motion='reduce')
            p.set_default_timeout(8000)
            seed = 102001 + i
            init = call(p.request, base, '/app/api/worlds',
                        dict(name=f'Проверка {seed}', residents=16, seed=seed))
            assert init['opened']
            w = call(p.request, base, '/api/world')
            p.goto(base+'/#/people?r=1')
            p.locator('.drawer .rh-actions').wait_for()
            links = p.locator('.drawer [href*="builder.html"]').count()
            status = p.request.get(base+'/api/builder?world_id='+init['id']).status
            assert links == 0 and status == 404
            head = call(p.request, base, '/api/events?limit=1')['head_seq']
            print(json.dumps(dict(seed=seed,width=width,links=links,api=status,
                                  digest=w['digest'],minute=w['now_minutes'],head=head)))
            p.close()
    browser.close()
