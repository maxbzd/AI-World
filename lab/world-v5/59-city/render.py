"""Contrast rAF cadence with wheel-to-confirmed-camera latency, including WebGL readback."""
import json
from pathlib import Path
from statistics import median, quantiles
import sys

from compare import CASES, browser_for, desktop, pose, session, sync_playwright
from desktop import ROOT


def rendered(frame):
    values = frame.evaluate("""async () => {
      const canvas = document.querySelector('#city'), times = [], api = window.__aiw;
      const gl = canvas.getContext('webgl2'), pixel = new Uint8Array(4);
      for (let i=0; i<14; i++) {
        const previous = api.r, before = performance.now();
        canvas.dispatchEvent(new WheelEvent('wheel',{deltaY:i%2 ? -1 : 1,cancelable:true}));
        while (!api.ready || api.r === previous) {
          if (performance.now() - before > 15000) throw Error('no confirmed render');
          await new Promise(requestAnimationFrame);
        }
        if (api.errors.length || gl.isContextLost()) throw Error('lost render');
        gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
        if (gl.getError() !== gl.NO_ERROR) throw Error('readback failed');
        if (i>=2) times.push(performance.now()-before);
      }
      return times;
    }""")
    return dict(samples_ms=[round(v,2) for v in values],p50_ms=round(median(values),2),
                p95_ms=round(quantiles(values,n=20,method='inclusive')[-1],2))


def run(exe, baseline, destination):
    result = {}
    for phase,root in [('before',Path(baseline).resolve()),('after',ROOT)]:
        with desktop(exe,root=root) as (base,call),sync_playwright() as p,browser_for(p) as browser:
            digest=call('/api/world')['digest']
            result[phase] = {'digest':digest, 'engine':browser.version}
            for city,hero,date in CASES:
                page,frame,errors = session(browser,base,city)
                initial=pose(frame)
                if phase=='after':
                    from scenarios import open_day
                    open_day(frame,hero,date)
                    assert pose(frame)==result['before'][city]['pose']
                else:
                    assert not frame.locator('#follow-day').count()
                result[phase][city]=dict(pose=initial,confirmed=rendered(frame))
                print(phase,city,result[phase][city]['confirmed'],flush=True)
                if phase=='after':
                    frame.click('#follow-exit')
                    result[phase][city]['closed']=rendered(frame)
                    print('closed',city,result[phase][city]['closed'],flush=True)
                assert not errors,errors
                page.context.close()
            assert call('/api/world')['digest']==digest
    assert result['before']['digest']==result['after']['digest']
    Path(destination).write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    run(*sys.argv[1:])
