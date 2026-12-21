"""Browser-only fault injection. These synthetic projections are *not* evidence of a native R6 world."""
import asyncio,os,json,sys
from pathlib import Path
from playwright.async_api import async_playwright
root=Path(os.environ.get('CALENDAR_UI_ROOT',Path(__file__).resolve().parents[3]));assets=root/'app/ui';out=Path(sys.argv[1])
async def main():
 async with async_playwright() as pw:
  b=await pw.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--disable-gpu','--no-sandbox'])
  page=await b.new_page();await page.add_init_script("sessionStorage.setItem('calendar120:actor:fault','1')");pending=asyncio.Event();release=asyncio.Event();external=[];errors=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  async def intercept(rt):
   url=rt.request.url
   if not url.startswith('http://calendar.test/'):external.append(url);return await rt.abort()
   if '/app/api/' not in url:
    name=url.split('/')[-1].split('?')[0];suffix=Path(name).suffix;return await rt.fulfill(content_type={'.html':'text/html','.css':'text/css','.js':'application/javascript'}[suffix],body=(assets/name).read_bytes())
   i=rt.request.post_data_json['actor']
   if i==2:pending.set();await release.wait()
   if i==4:return await rt.fulfill(status=409,json={'error':'Мир закрыт. Перечитайте список.'})
   rooms=[{'id':1,'host':1,'service':'meet','agenda':'SECREТ '+str(i),'start':600,'local_start':600,'duration':10,'version':1,'finished':False,'answer':'invited','arrival':None,'waiting':False,'attended_minutes':0,'participants':[]}] if i!=3 else []
   await rt.fulfill(json={'world_id':'fault','revision':10,'now':550,'actor':i,'people':[{'id':j,'name':'Синтетический '+str(j)} for j in [1,2,3,4]],'rooms':rooms,'zone':0,'enabled':True,'auto':False})
  await page.route('**/*',intercept);await page.goto('http://calendar.test/menu/calendar120.html?world=fault');await page.get_by_text('SECREТ 1',exact=True).wait_for()
  await page.locator('#agenda').fill('PRIVATE UNSENT DRAFT');await page.locator('#actor').select_option('2');await pending.wait();assert await page.locator('#private').is_hidden() and not await page.locator('#rooms').inner_text() and not await page.locator('#agenda').input_value()
  await page.locator('#actor').select_option('3');await page.get_by_text('Нет доступных встреч.',exact=True).wait_for();release.set();await page.wait_for_load_state('networkidle');assert not await page.get_by_text('SECREТ 2').count()
  await page.locator('#actor').select_option('4');await page.get_by_text('Мир закрыт. Перечитайте список.').wait_for();assert await page.locator('#private').is_hidden() and not await page.locator('#rooms').inner_text()
  assert not errors and not external,(errors,external)
  out.parent.mkdir(parents=True,exist_ok=True);report={'scope':'Chromium page with intercepted synthetic views; not native R6 acceptance','checks':['private DOM cleared immediately while loading','unsubmitted agenda cleared when switching resident','out-of-order allowed response discarded','denied view leaves no old body'],'errors':errors,'external_requests':external};out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n');print(report)
  await b.close()
asyncio.run(main())
