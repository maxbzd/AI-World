"""Start temporary Desktop with the exact #98 and #100 sources; no network interception."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import sync_playwright

from desktop import api, client, desktop, free_port, snapshot, WIDTHS
from journey import UI


def run(pw,tmp,args,width,seed):
    port = free_port()
    save, profile = tmp/'save', tmp/'profile'
    desktop_bin = args.bin/'AIWorld'
    with desktop(save,port,args.home,desktop_bin) as base:
        ctx = client(pw,profile,width)
        call = api(ctx,base)
        created=call('/app/api/worlds',dict(name='Кружок',seed=seed,residents=20))
        assert created['opened']
        wid=created['id']
        ctx.close()
    (save/'case101.test-only').touch()
    result={'seed':seed,'world_id':wid,'width':width}
    for mode in ['start','restart','transfer']:
        if mode!='restart':
            case=json.loads(subprocess.check_output([args.bin/'examples/case101',save,wid,mode]))
            result[mode]=case
        with desktop(save,port,args.home,desktop_bin) as base:
            ctx=client(pw,profile,width)
            ui=UI(ctx,base,width,args.screens)
            p, call = ui.p,ui.call
            try:
                call('/app/api/worlds/'+wid+'/open',{})
                before = snapshot(call)
                assert case['seq']==before['head']
                requests=[]
                p.on('request',lambda r:requests.append(r.post_data_json)
                     if r.method=='POST' and r.url==base+'/api/browser' else None)
                if mode=='start':
                    p.goto(base+'/#/internet')
                    p.locator('.net98[data-page=home]').wait_for()
                    p.locator('[data-net=personal]').click()
                    p.locator('[data-net=browser]').select_option('1')
                    p.locator('[data-net=open101]').click()
                    ui.screen('home')
                    assert ui.field('profile').input_value()=='1'
                    ui.url('/post/'+str(case['from']))
                    ui.screen('post')
                    assert ui.field('mention').inner_text()=='circle.sim'
                    ui.ready('mention-tab','post')
                    assert ui.tabs()==2
                    assert ui.field('address').input_value()=='circle.sim'
                    assert ui.panel.locator('p[dir]').inner_text()=='Занятия по рисунку'
                    ui.ready('star','post')
                    assert requests[0]['op']=='lookup' and requests[0]['source']['id']==case['from']
                    assert requests[-1]['op']=='follow'
                    pin=requests[-1]['link']
                    assert pin['destination']['id']==case['to']
                    assert pin['world_id']==wid and pin['source']['world_id']==wid
                    result['old_link']=pin
                    ui.shoot('circle')
                elif mode=='restart':
                    p.goto(base+'/#/browser')
                    ui.screen('post')
                    assert ui.tabs()==2 and ui.field('profile').input_value()=='1'
                    assert ui.field('star').get_attribute('aria-pressed')=='true'
                    assert ui.panel.locator('p[dir]').inner_text()=='Занятия по рисунку'
                    assert requests==[dict(op='follow',link=pin)]
                    assert before==result['before_start']
                else:
                    p.goto(base+'/#/browser')
                    ui.screen('unavailable')
                    assert 'старой ссылке' in ui.panel.inner_text()
                    assert not ui.panel.locator('p[dir]').count()
                    ui.ready('saved','saved')
                    ui.ready('visit','unavailable')
                    ui.shoot('archived')
                    assert all(q==dict(op='follow',link=pin) for q in requests) and len(requests)>=3
                    assert 'Книжный обмен' not in ui.panel.inner_text()
                    ui.url('CiRcLe.sim')
                    ui.screen('post')
                    assert ui.panel.locator('p[dir]').inner_text()=='Книжный обмен'
                    assert requests[-1]==dict(op='lookup',address='circle.sim')
                    ui.ready('reload-tab','post')
                    updated = requests[-1]['link']
                    result['new_link']=updated
                    assert updated['destination']['id']==case['to']
                    assert updated['address']==pin['address'] and updated['hops']!=pin['hops']
                    assert ui.field('star').get_attribute('aria-pressed')=='false'
                    ui.ready('back','unavailable')
                    assert not ui.panel.locator('p[dir]').count()
                    assert requests[-1]==dict(op='follow',link=pin)
                assert not ui.errors and ui.writes==['browser']*len(requests)
                assert snapshot(call)==before
                result['before_'+mode]=before
                result['calls_'+mode]=[q['op'] for q in requests]
            except Exception:
                ui.info()
                raise
            finally:
                ctx.close()
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('home',type=Path)
    parser.add_argument('bin',type=Path)
    parser.add_argument('--seed',type=int,default=101301)
    parser.add_argument('--screens',type=Path)
    parser.add_argument('--widths',type=int,nargs='+',default=WIDTHS)
    args=parser.parse_args()
    if args.screens:
        args.screens.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        for i,width in enumerate(args.widths):
            with tempfile.TemporaryDirectory() as d:
                print(json.dumps(run(pw,Path(d),args,width,args.seed+i)),flush=True)
