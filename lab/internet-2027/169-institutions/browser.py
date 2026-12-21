"""Open the real R6 person drawer on an already running local aiworld-server (no route mocks)."""
import argparse, json, re
from pathlib import Path
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser();p.add_argument('--origin',required=True);p.add_argument('--resident',type=int,default=2);p.add_argument('--out',type=Path,required=True);p.add_argument('--chromium',default='/usr/bin/chromium')
a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True);out=[]
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=a.chromium,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 for width in (390,768,1440):
  page=browser.new_page(viewport={'width':width,'height':900},reduced_motion='reduce')
  page.goto(a.origin.rstrip('/')+'/#/people?r='+str(a.resident),wait_until='domcontentloaded')
  page.get_by_role('tab',name='Наблюдение',exact=True).click(timeout=45000)
  tab=page.locator('[data-soc="has_councils"]').first
  tab.wait_for(timeout=45000);tab.click()
  summary=page.locator('details[data-keep^="charter-"] summary').first
  summary.wait_for(timeout=15000);summary.focus();page.keyboard.press('Enter')
  article=summary.locator('..');article.get_by_text(re.compile('Обычные предложения')).wait_for()
  # Scope to the actually effective right, not the adjacent pending/historical proposal.
  assert article.locator('small').first.is_visible()
  assert article.get_by_text(re.compile(r'^Обычные предложения вносит только организатор\.')).is_visible()
  assert article.get_by_text(re.compile(r'^Голосование завершилось ')).is_visible()
  summary_text=summary.inner_text()
  bbox=summary.bounding_box();assert bbox and 0<=bbox['x']<width and bbox['x']+bbox['width']<=width+1
  page.screenshot(path=str(a.out/f'r6-{width}.jpg'),type='jpeg',quality=78)
  before=page.request.get(a.origin.rstrip('/')+'/api/resident/'+str(a.resident)).json()['club_charters']
  page.reload(wait_until='domcontentloaded')
  page.get_by_role('tab',name='Наблюдение',exact=True).click(timeout=45000)
  page.locator('[data-soc="has_councils"]').first.click()
  again=page.locator('details[data-keep^="charter-"] summary').first
  assert again.inner_text()==summary_text
  after=page.request.get(a.origin.rstrip('/')+'/api/resident/'+str(a.resident)).json()['club_charters'];assert before==after
  out.append({'width':width,'keyboard_open':True,'same_after_reload':True,'version':after[0]['version']})
  page.close()
 browser.close()
print(json.dumps(out,ensure_ascii=False))
