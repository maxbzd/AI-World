"""Local file entry point. Set CHROMIUM to a local Chromium executable."""
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
import os,json
D=Path(__file__).resolve().parent
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--disable-background-networking','--no-sandbox'])
 print('Chromium',b.version)
 for width in (360,768,1440):
  c=b.new_context(viewport={'width':width,'height':820},offline=True);p=c.new_page();errs=[];out=[]
  p.on('pageerror',lambda e:errs.append(str(e)));p.on('request',lambda r:out.append(r.url) if r.url.startswith(('http:','https:')) else None)
  p.goto((D/'index.html').as_uri());p.locator('#count').wait_for()
  assert p.locator('#list details').count()==12
  proof=p.locator('#final-243');assert proof.get_attribute('href')=='https://github.com/maxbzd/AI-World/pull/192#issuecomment-7839815679'
  assert all(s in proof.locator('..').inner_text() for s in ('286','309','49','46','CI','№247'))
  p.keyboard.press('Tab');assert p.locator(':focus').get_attribute('id')=='skip'
  p.keyboard.press('Tab');assert p.locator(':focus').get_attribute('id')=='lang'
  p.keyboard.press('Enter');assert p.locator('html').get_attribute('lang')=='uk'
  assert proof.inner_text()=='Підсумкова матриця №243'
  assert 'GitHub CI не запускався' in proof.locator('..').inner_text()
  for g,expected in [('primary',12),('open',192),('gpu',0),('train',0),('small',0)]:
   p.locator('#group').select_option(g)
   assert p.locator('#list details').count()==expected
   if not expected:assert p.locator('#empty').is_visible()
   assert p.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,g)
  p.locator('#group').select_option('open');p.locator('#stage').select_option('real')
  p.locator('#language').select_option('ru');assert p.locator('#list details').count()==4
  h=p.locator('#list summary').first;h.focus();p.keyboard.press('Enter')
  assert p.locator('#list details').first.get_attribute('open') is not None
  p.locator('#language').select_option('all');p.locator('#stage').select_option('error')
  assert p.locator('#list summary').count()==1
  p.locator('#list summary').click();assert 'RemoteDisconnected' in p.locator('#list').inner_text()
  p.locator('#stage').select_option('unstarted');assert p.locator('#list details').count()==183
  data=p.locator('#payload').text_content()
  for bad in ['{',data.replace('published-synthetic-cpu','demonstration',1),data.replace('StopIteration','FakeResponse',1),data.replace('synthetic','<img src=x>',1)]:
   p.locator('#import').set_input_files({'name':'bad.json','mimeType':'application/json','buffer':bad.encode()})
   expect(p.locator('#importStatus')).to_contain_text('Відхилено');assert p.locator('#list summary').count()==183
   p.locator('#importStatus').evaluate("(e)=>e.textContent=''")
  with p.expect_download() as dl:p.locator('#export').click()
  assert dl.value.path().read_bytes()==data.encode()
  p.locator('#import').set_input_files(dl.value.path());expect(p.locator('#importStatus')).to_contain_text('Підтверджено')
  p.locator('#lang').click();assert p.locator('html').get_attribute('lang')=='ru'
  assert not errs and not out,(errs,out);print(width,'RU/UK, keyboard, cohorts, filters, disclosure, import ×5, export, offline PASS');c.close()
 b.close()
