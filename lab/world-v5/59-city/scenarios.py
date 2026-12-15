"""Physical clicks, captures and failure paths, local Desktop with empty temporary storage."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from compare import browser_for, desktop, pose, ready, session, shoot, sync_playwright


def choose(frame, actor, date=None):
    frame.fill('#follow-search', str(actor))
    frame.click(f'[data-resident="{actor}"]')
    if date:
        frame.select_option('#follow-date', date)


def open_day(frame, actor, date=None):
    frame.click('#camera')
    frame.click('#follow-day')
    choose(frame, actor, date)


def settled(frame):
    frame.wait_for_function("document.querySelector('#follow:not([data-moving])') && window.__aiw.ready")
    return ready(frame)


def source(frame, seq):
    return frame.locator(f'[data-seq="{seq}"]')


def record(page, frame, output):
    # Capture from real clicks, with wall time in a sidecar. Sampling is not a GPU performance trace.
    times = []
    with TemporaryDirectory() as folder:
        def snap():
            times.append(round(page.evaluate('performance.now()')))
            shoot(page, Path(folder) / f'{len(times):03}.jpg')
        snap()
        frame.click('#follow-play')
        for _ in range(64):
            page.wait_for_timeout(260)
            snap()
            if frame.locator('#follow-play').get_attribute('aria-pressed') == 'false':
                break
        else:
            raise AssertionError('playback did not stop')
        assert source(frame, 1423).get_attribute('aria-current') == 'step'
        assert settled(frame)['r'] == 1120
        snap()
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-framerate','4',
                        '-i',str(Path(folder) / '%03d.jpg'),'-vcodec','libx264','-preset','fast',
                        '-threads','2','-crf','25','-pix_fmt','yuv420p','-movflags','+faststart',
                        str(output / 'day.mp4')], check=True)
    return [t-times[0] for t in times]


def primary(base, browser, output, movie):
    page, frame, errors = session(browser, base, 'kyiv', 'no-preference')
    urls = []
    page.on('request', lambda req: urls.append(req.url) if req.url.startswith(base+'/api/events?') else None)
    original = pose(frame)
    open_day(frame,17,'2019-02-07')
    assert original == pose(frame)
    assert 'Приём на работу' in source(frame,1422).inner_text()
    assert 'Деснянский' in source(frame,1422).inner_text()
    assert len(urls) == 2, urls
    result = dict(original=original)
    if movie:
        result['capture_ms'] = record(page,frame,output)
    frame.click('[data-home]')
    home = settled(frame)
    assert home['r']==1120 and home['az']==.56
    assert 'Дарницкий' in frame.locator('#follow-caption').inner_text()
    shoot(page,output/'home.jpg')
    frame.click('#follow-next')
    assert 'Место не указано' in frame.locator('#follow-caption').inner_text()
    assert pose(frame)['x']==home['x']
    frame.click('#follow-next')
    work = settled(frame)
    assert work['r']==1120 and work['az']==.56
    assert (work['x'],work['z']) != (home['x'],home['z'])
    shoot(page,output/'work.jpg')
    result.update(home=home['loaded'],work=work['loaded'])
    frame.click('#follow-play')
    frame.click('#follow-play')
    assert frame.locator('#follow-play').get_attribute('aria-pressed')=='false'
    frame.select_option('#follow-date','2019-01-03')
    assert 'Попытка встречи' in source(frame,155).inner_text()
    frame.select_option('#follow-date','2019-01-17')
    assert 'Заявка на работу' in source(frame,602).inner_text()
    assert 'Деснянский' not in source(frame,602).inner_text()
    frame.click('#follow-play')
    frame.click('#follow-change')
    choose(frame,38)
    assert not source(frame,602).count()
    assert frame.locator('#follow-play').get_attribute('aria-pressed')=='false'
    frame.click('#follow-change')
    choose(frame,17,'2019-02-07')
    frame.click('#follow-play')
    frame.evaluate("document.querySelector('#city').dispatchEvent(new WheelEvent('wheel',{deltaY:-35,cancelable:true}))")
    assert frame.locator('#follow-play').get_attribute('aria-pressed')=='false'
    assert ready(frame)['r'] < 1120
    frame.click('#follow-play')
    frame.click('#follow-exit')
    assert not frame.locator('#follow').count()
    after = pose(frame)
    n=len(urls)
    page.wait_for_timeout(3900)
    assert pose(frame)==after and n==len(urls)
    assert not frame.evaluate("document.body.matches('.following,.follow-veil')")
    assert not frame.locator('link[href*="follow-day.css"]').count()
    result['events_requests_after_exit']=len(urls)-n
    page.emulate_media(reduced_motion='reduce')
    open_day(frame,17)
    frame.click('[data-home]')
    assert settled(frame)['az']==.56
    frame.evaluate("""() => {
        const host = frameElement, old = host.cityWorld.snapshot;
        host.cityWorld = {snapshot:{...old,world_id:'different'}};
        host.dispatchEvent(new Event('cityworld'));
    }""")
    assert frame.locator('#follow-retry').is_visible()
    assert not frame.locator('#follow-story').is_visible()
    frame.click('#follow-exit')
    page.evaluate("location.hash='#/world?city=odesa'")
    page.wait_for_selector('#wd-frame',state='hidden')
    assert 'нет 3D-модели' in page.locator('#wd-status').inner_text()
    page.goto(base+'/kyiv.html?city=odesa')
    page.wait_for_function("document.querySelector('#status').textContent.includes('нет 3D-модели')")
    assert not page.evaluate('window.__aiw.ready')
    assert not errors,errors
    page.context.close()
    return result


def alternate(base,browser,output):
    page,frame,errors=session(browser,base,'warsaw')
    open_day(frame,34,'2019-01-08')
    assert 'Тренировка' in source(frame,342).inner_text()
    assert 'Изучение языка' in source(frame,343).inner_text()
    assert 'Видео' in source(frame,344).inner_text()
    frame.click('[data-home]')
    assert settled(frame)['r']==1120
    shoot(page,output/'warsaw-home.jpg')
    frame.click('#follow-exit')
    page.route('**/api/events?**',lambda route: route.fulfill(status=503,body='offline'))
    open_day(frame,34)
    assert frame.locator('#follow-retry').is_visible()
    assert frame.locator('#follow-play').is_disabled()
    assert frame.locator('#follow-list [data-seq]').count()==0
    frame.click('#follow-retry')
    page.evaluate("location.hash='#/people'")
    frame.wait_for_selector('#follow',state='detached')
    assert not errors,errors
    page.context.close()


def independent(base,call,browser,output):
    world=call('/api/world')
    raw=call('/api/events?after=0&limit=5000')['events']
    actors={r['id']:r for r in world['residents'] if r['city'] in ('berlin','london','lviv','prague','tbilisi')}
    e=next(e for e in reversed(raw) if e['kind']=='action_resolved' and e['subject'] in actors)
    actor=actors[e['subject']]
    page,frame,errors=session(browser,base,actor['city'])
    open_day(frame,actor['id'],e['date'][:10])
    assert e['date'][11:] in source(frame,e['seq']).inner_text()
    frame.click('[data-home]')
    assert settled(frame)['r']==1120
    shoot(page,output/'independent.jpg')
    page.set_viewport_size(dict(width=600,height=740))
    assert frame.evaluate("""() => {
      const b=document.querySelector('#follow').getBoundingClientRect();
      return b.right<=innerWidth && b.bottom<=innerHeight && b.left>=0;
    }""")
    frame.press('#follow-play','Escape')
    assert not frame.locator('#follow').count()
    assert not errors,errors
    page.context.close()
    return dict(digest=world['digest'],events=len(raw),hero=actor['id'],city=actor['city'],
                seq=e['seq'],time=e['date'])


def run(exe, output, mode='all'):
    output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p,browser_for(p) as browser:
        result={}
        if mode in ('all','primary','recheck','alternate'):
            with desktop(exe) as (base,call):
                before=call('/api/world')['digest']
                if mode!='alternate':
                    result['primary']=primary(base,browser,output,mode in ('all','primary'))
                    print('Kyiv',result['primary'],flush=True)
                if mode!='primary':
                    alternate(base,browser,output)
                    print('Warsaw',flush=True)
                assert before==call('/api/world')['digest']
                result['digest']=before
        if mode in ('all','recheck','independent'):
            with desktop(exe,seed=59029,days=9) as (base,call):
                result['independent']=independent(base,call,browser,output)
                print('New world',result['independent'],flush=True)
                assert call('/api/world')['digest']==result['independent']['digest']
        (output / (mode+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':
    run(*sys.argv[1:])
