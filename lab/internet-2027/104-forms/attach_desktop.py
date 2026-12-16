"""Run native Attach in the real #107 follow-up Desktop on disposable worlds."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit, parse_qs

from playwright.sync_api import sync_playwright
from host import launch
from links_desktop import host_page

TITLE = 'Учебная мастерская'
ADDRESS = 'attach104.sim/club'
PIN_KEYS = ('world_id','site_id','page_id','owner_id','version','published_seq')
BOOKING = {'kind':'booking','start_minute':2800,'duration_minutes':45}
FORMS, BUILDER = '/api/forms', '/api/builder'


def pin(page):
    return {k:page[k] for k in PIN_KEYS}


def button(p, name):
    p.get_by_role('button',name=name,exact=True).press('Enter')


class Case:
    def __init__(self, binary, profile, seed, browser, width, shots):
        from desktop import desktop
        self.desktop=binary,profile,desktop
        self.seed,self.browser,self.width,self.shots=seed,browser,width,shots
        self.errors,self.external=[],[]
        profile.mkdir()
        (profile/'.synthetic107').touch()
        with self.start() as g:
            self.world=g.create(seed)
            w=g.api('/api/world')
            assert not w['businesses'] and all(not r.get('real') for r in w['residents'])
            self.owner,self.visitor,self.other=[r['id'] for r in w['residents'] if r['age']>=18 and r['cash_uah']>=130][:3]
            self.clone=g.api('/app/api/worlds/'+self.world+'/duplicate',dict(name='Отдельная история',reseed=False))['id']
            assert self.clone!=self.world
            self.initial=g.snapshot()
        self.site=self.seed_owner('registry','create_site',name=TITLE,app=None,business_id=None,
                                  visibility='public_with_owner')['receipt']['result']['id']
        self.seed_owner('address','register',ADDRESS.split('/')[0],cost=100,days=1,amount_minor=100)

    def start(self):
        binary,profile,desktop=self.desktop
        return desktop(profile,binary)

    def seed_owner(self, op, kind, target=None, cost=0, **payload):
        binary,profile,_=self.desktop
        q=dict(op=op,world_id=self.world,seed=self.seed,actor=self.owner,target=target,
               action=dict(kind=kind,**({'payload':payload} if payload else {})))
        out=json.loads(subprocess.check_output([binary.parent/'examples/owner107',
            profile/'worlds'/self.world/'world.db',json.dumps(q,ensure_ascii=False)]))
        assert out['delta_minor']==-cost and out['receipt']['accepted'],out
        return out

    def open(self,g,world=None):
        world=world or self.world
        g.api('/app/api/worlds/'+world+'/open',{})
        assert g.api('/api/world')['world_id']==world

    def edit(self,g,kind,page=None,**payload):
        head=g.snapshot()
        q=dict(world_id=self.world,actor=self.owner,expected_revision=head['head'],expected_minute=head['minute'],
               request_id='build:'+str(head['head']),target=page,
               action=dict(kind=kind,**({'payload':payload} if payload else {})))
        out=g.api(BUILDER,q,{'X-Builder-Actor':str(self.owner)})
        assert out['accepted'] and out['event_refs']==[head['head']+1],out
        return out

    def edition(self,g,page,version):
        return pin(host_page(g,self.world,self.site,page,version))

    def command(self,g,kind,actor,**fields):
        head=g.snapshot()
        return dict(world_id=self.world,actor=actor,expected_revision=head['head'],
                    expected_minute=head['minute'],request_id=f'{kind}:{actor}:{head["head"]}',
                    intent=dict(kind=kind,**fields))

    def form(self,g,c,reason='applied'):
        before=g.snapshot()
        out=g.api(FORMS,c,{'X-Form-Actor':str(c['actor'])})
        assert out['reason']==reason,out
        assert out['amount_minor']==out['cost_minutes']==0
        after=g.snapshot()
        assert after['balance_minor']==before['balance_minor'] and after['minute']==before['minute']
        if reason=='applied':
            assert out['accepted'] and out['event_refs']==[before['head']+1] and after['head']==before['head']+1
        elif reason=='replayed':
            assert out['accepted'] and out['event_refs']==[c['expected_revision']+1] and after==before
        else:
            assert not out['accepted'] and out['event_refs']==[] and after==before
        return out

    def state(self,g,actor=None,**fields):
        q=dict(world_id=self.world,**fields)
        if actor is None:
            return g.api(FORMS+'?'+urlencode(q))
        return g.api(FORMS+'/desk',q,{'X-Form-Actor':str(actor)})

    def options(self,g,source,actor=None,status=200):
        who=self.owner if actor is None else actor
        out=g.api(FORMS+'/attachment-options',{'source':source},{'X-Form-Actor':str(who)},expected=status)
        if status!=200:
            return out
        tip=g.snapshot()
        assert set(out)=={'world_id','source','revision','minute','options'},out
        assert out['world_id']==self.world and out['source']==source
        assert (out['revision'],out['minute'])==(tip['head'],tip['minute'])
        for option in out['options']:
            assert set(option)=={'target','title','kind','unit_minor'}
            assert option['target']['owner_id']==who and option['target']['world_id']==self.world
        return [c['target'] for c in out['options']]

    def target(self,g,id):
        return next(p['target'] for p in self.state(g)['pages'] if p['target']['page_id']==id)

    def create_form(self,g,kind,price=0,who=None):
        service={'kind':kind}
        if kind=='booking': service=BOOKING
        if kind=='vote': service=dict(kind=kind,left='Чтение',right='Практика')
        c=self.command(g,'publish',who or self.owner,previous=None,terms=dict(title=TITLE,
                       unit_minor=price,service=service,source=None))
        return self.target(g,self.form(g,c)['event_refs'][0])

    def tab(self,g):
        p=self.browser.new_page(viewport={'width':self.width,'height':900},locale='ru',reduced_motion='reduce')
        p.set_default_timeout(12000)
        p.on('pageerror',lambda e:self.errors.append(str(e)))
        def fence(route):
            if not route.request.url.startswith(g.origin+'/'):
                self.external.append(route.request.url)
                route.abort()
            else:
                route.continue_()
        p.route('**/*',fence)
        return p

    def shot(self,p,name):
        assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
        if self.shots:
            self.shots.mkdir(parents=True,exist_ok=True)
            p.evaluate('document.fonts.ready')
            p.screenshot(path=self.shots/f'{self.width}-{name}.jpg',quality=76,full_page=True)

    def editor(self,g,application,exact_label=False):
        p=self.tab(g)
        p.goto(g.origin+'/#/people?r='+str(self.owner))
        p.get_by_role('link',name='Сайты мира',exact=True).press('Enter')
        button(p,'Редактор · режим Бога за №'+str(self.owner))
        button(p,'Править')
        button(p,'Опубликовать');button(p,'Подтвердить')
        p.get_by_text('Форма для выпуска 1',exact=True).wait_for()
        p.get_by_label('Существующая форма',exact=exact_label).select_option(str(application['page_id']))
        self.shot(p,'editor')
        button(p,'Прикрепить к выпуску 1')
        assert 'условия и прежние квитанции сохранятся' in p.locator('dialog').inner_text()
        old=g.snapshot()
        p.keyboard.press('Escape')
        p.locator('dialog[open]').wait_for(state='detached')
        assert g.snapshot()==old
        button(p,'Прикрепить к выпуску 1')
        sent=[]
        def lose(route):
            c=route.request.post_data_json
            assert c['intent']['kind']=='attach'
            assert set(c['intent'])=={'kind','target','source'}
            sent.append(c)
            r=route.fetch(max_redirects=0)
            assert r.ok and r.json()['event_refs']==[old['head']+1] and r.json()['reason']=='applied'
            route.abort()
        p.route('**/api/forms',lose,times=1)
        button(p,'Подтвердить')
        p.get_by_text('Нет подтверждения прикрепления.',exact=False).wait_for()
        def read(req):
            if req.method=='POST' and urlsplit(req.url).path==FORMS:
                sent.append(req.post_data_json)
        p.on('request',read)
        button(p,'Повторить прикрепление')
        p.get_by_text('Уже прикреплено · выпуск 1',exact=False).wait_for()
        assert len(sent)==2 and sent[0]==sent[1]
        assert g.snapshot()['head']==old['head']+1
        p.close()
        return sent[0]

    def browse_application(self,g,ref,source):
        p=self.tab(g)
        p.goto(g.origin+'/#/browser')
        address=p.get_by_role('textbox',name='Адрес или название')
        address.fill(ADDRESS);address.press('Enter')
        p.get_by_text('Публичный выпуск 1',exact=True).wait_for()
        self.shot(p,'viewer')
        before=g.snapshot()
        button(p,'Заявка · форма №'+str(ref['page_id']))
        p.wait_for_url('**/forms.html?*')
        p.get_by_text('Форма опубликованной страницы',exact=True).wait_for()
        fields=parse_qs(urlsplit(p.url).query)
        assert fields['page_id']==[str(ref['page_id'])] and fields['version']==[str(ref['version'])]
        assert fields['source_seq']==[str(source['published_seq'])]
        assert g.snapshot()==before
        p.get_by_label('Житель №').fill(str(self.other))
        button(p,'Войти в режим Бога')
        p.get_by_text('Расписание и ответы',exact=True).wait_for()
        p.get_by_label('Роль').select_option('volunteer')
        button(p,'Проверить условия');button(p,'Подтвердить')
        p.get_by_text('Записано · событие',exact=False).wait_for()
        out=g.snapshot()
        assert out['head']==before['head']+1 and out['balance_minor']==before['balance_minor']
        self.shot(p,'application')
        self.open(g,self.clone)
        p.get_by_text('Форма недоступна для этого выпуска или мир изменился.',exact=True).wait_for()
        assert not p.locator('main article,dialog[open]').count()
        p.close()
        self.open(g)
        assert g.snapshot()==out
        return out['head']


def content(price=12345, update='Пробный текст.'):
    return dict(title=TITLE,blocks=[
        dict(kind='text',text=update),
        dict(kind='product',title='Материалы',amount_minor=price),
        dict(kind='schedule',title='Урок',start_minute=2800,duration_minutes=45)])


def case(c,use_editor,exact_label=False):
    with c.start() as g:
        c.open(g)
        money=g.snapshot()['balance_minor']
        assert c.initial['balance_minor']-money==100
        a=c.create_form(g,'application')
        b=c.create_form(g,'booking',12345)
        vote=c.create_form(g,'vote')
        wrong_price=c.create_form(g,'booking',12346)
        stranger=c.create_form(g,'application',who=c.other)
        def submit(ref,answer,total=0):
            return c.form(g,c.command(g,'submit',c.visitor,target=ref,answer=answer,total_minor=total))['event_refs'][0]
        seq_a=submit(a,dict(kind='application',role='volunteer'))
        seq_b=submit(b,dict(kind='booking'),12345)
        seq_vote=submit(vote,dict(kind='vote',option=0))
        original={row['submission_id']:row for row in c.state(g,c.visitor)['entries']}
        assert set(original)=={seq_a,seq_b,seq_vote}
        pid=c.edit(g,'create',site_id=c.site,route='/club',content=content())['page_id']
        if use_editor:
            req=c.editor(g,a,exact_label)
            src=c.edition(g,pid,1)
            assert req['intent']['source']==src
            assert c.options(g,src)==[b,vote]
        else:
            c.edit(g,'publish',pid)
            src=c.edition(g,pid,1)
            assert c.options(g,src)==[a,b,vote]
            req=c.command(g,'attach',c.owner,target=a,source=src)
            c.form(g,req)
        head=g.snapshot()
        g.api(FORMS+'/attachment-options',{'source':src},expected=403)
        assert c.options(g,src,c.other)==[]
        c.options(g,{**src,'world_id':c.clone},status=409)
        assert g.snapshot()==head
        c.form(g,req,'replayed')
        c.form(g,{**req,'intent':{**req['intent'],'target':b}},'conflict')

        def attach(t,s,why='applied'):
            return c.form(g,c.command(g,'attach',c.owner,target=t,source=s),why)

        attach(wrong_price,src,'unavailable')
        attach(stranger,src,'unavailable')
        attach(b,{**src,'world_id':c.clone},'unavailable')
        attach(b,{**src,'owner_id':c.other},'unavailable')
        attach(b,{**src,'site_id':src['site_id']+1},'unavailable')
        attach(b,{**src,'published_seq':src['published_seq']-1},'unavailable')
        attach(a,src,'stale')
        attach(b,src);attach(vote,src)
        n_a,n_b,n_vote=(c.target(g,p['page_id']) for p in (a,b,vote))
        assert all(new['version']==old['version']+1 for new,old in zip((n_a,n_b,n_vote),(a,b,vote)))
        assert c.options(g,src)==[]
        attach(n_a,src,'duplicate')
        fresh_page=c.edit(g,'create',site_id=c.site,route='/other',content=content())['page_id']
        c.edit(g,'publish',fresh_page)
        different=c.edition(g,fresh_page,1)
        attach(n_a,different,'unavailable')
        assert c.options(g,different)==[]
        def bound(t,who=None):
            return c.state(g,who,page_id=t['page_id'],version=t['version'],source_seq=src['published_seq'])
        [read_b]=bound(n_b)['pages']
        assert read_b['taken'] and read_b['terms']=={**original[seq_b]['terms'],'source':src}
        assert bound(n_b,c.visitor)['entries']==[original[seq_b]]
        assert bound(n_a,c.visitor)['entries']==[original[seq_a]]
        assert bound(n_vote)['pages'][0]['votes']==[1,0]
        c.form(g,c.command(g,'submit',c.visitor,target=n_a,answer=dict(kind='application',role='participant'),total_minor=0),'duplicate')
        c.form(g,c.command(g,'submit',c.visitor,target=n_vote,answer=dict(kind='vote',option=1),total_minor=0),'duplicate')
        c.form(g,c.command(g,'submit',c.other,target=n_b,answer=dict(kind='booking'),total_minor=12345),'busy')
        assert c.state(g,c.visitor)['entries']==list(original.values())
        after_first=g.snapshot()

    c.seed_owner('address','bind',ADDRESS,page=dict(world_id=c.world,kind='page',id=pid,site_id=c.site,version=1))
    with c.start() as g:
        c.open(g)
        assert g.snapshot()['head']==after_first['head']+1
        c.form(g,req,'replayed')  # replay after stopping/reopening the actual save
        new_application=c.browse_application(g,n_a,src)
        c.edit(g,'save',pid,content=content(12346))
        c.edit(g,'publish',pid)
        changed=c.edition(g,pid,2)
        assert c.options(g,src)==[] and n_b not in c.options(g,changed)
        c.form(g,c.command(g,'attach',c.owner,target=n_b,source=changed),'unavailable')
        c.form(g,c.command(g,'submit',c.other,target=n_b,answer=dict(kind='booking'),total_minor=12345),'unavailable')
        assert not c.state(g,page_id=n_b['page_id'],version=n_b['version'],source_seq=src['published_seq'])['pages']

        # A later public edition with identical form terms can be reattached
        # while the old public form is already unavailable.
        c.edit(g,'save',pid,content=content(update='Другая заметка, те же условия.'))
        c.edit(g,'publish',pid)
        resumed=c.edition(g,pid,3)
        assert n_b in c.options(g,resumed)
        relink=c.form(g,c.command(g,'attach',c.owner,target=n_b,source=resumed))['event_refs'][0]
        r_b=c.target(g,b['page_id'])
        assert r_b['version']==n_b['version']+1 and r_b['published_seq']==relink
        c.form(g,c.command(g,'submit',c.other,target=r_b,answer=dict(kind='booking'),total_minor=12346),'price')
        c.form(g,c.command(g,'submit',c.other,target=r_b,answer=dict(kind='booking'),total_minor=12345),'busy')
        after_relink=g.snapshot()

    # Closed editor denies new attachments, not withdrawal of a pre-attach
    # native receipt that was already part of the player's own schedule.
    from desktop import Host
    binary,profile,_=c.desktop
    with patch.dict(os.environ,AIWORLD_BUILDER='0'), launch(profile,binary=str(binary)) as (url,proc):
        g=Host(url,proc);c.open(g)
        assert g.snapshot()==after_relink
        c.options(g,resumed,status=404)
        c.form(g,c.command(g,'attach',c.owner,target=r_b,source=resumed),'unavailable')
        c.form(g,c.command(g,'cancel',c.other,target=b,submission_id=seq_b),'unavailable')
        cancelled=c.form(g,c.command(g,'cancel',c.visitor,target=b,submission_id=seq_b))['event_refs'][0]

    with c.start() as g:
        c.open(g)
        incoming=c.state(g,c.visitor)['entries']
        restored=next(e for e in incoming if e['submission_id']==seq_b)
        assert restored=={**original[seq_b],'cancelled_seq':cancelled}
        assert c.state(g,page_id=r_b['page_id'],version=r_b['version'],source_seq=resumed['published_seq'])['pages'][0]['taken'] is False
        again=c.form(g,c.command(g,'submit',c.other,target=r_b,answer=dict(kind='booking'),total_minor=12345))['event_refs'][0]
        c.edit(g,'withdraw',pid)
        c.form(g,req,'replayed')  # history, not authorization to resurrect the link
        assert c.options(g,resumed)==[] and c.state(g,page_id=r_b['page_id'],version=r_b['version'])['pages']==[]
        final=g.snapshot()
        assert final['balance_minor']==money and final['minute']==0
        assert any(row['submission_id']==new_application for row in c.state(g,c.owner)['entries'])
    with c.start() as g:
        c.open(g)
        assert g.snapshot()==final
    assert not c.external and not c.errors,(c.external,c.errors)
    return dict(seed=c.seed,width=c.width,editor=use_editor,exact_editor_label=exact_label,old_application=seq_a,old_booking=seq_b,
                attached_application=req['expected_revision']+1,visitor_application=new_application,
                reattached_booking=relink,cancelled_old_booking=cancelled,new_booking=again,
                last=final['head'],form_id=a['page_id'],form_version=n_a['version'],
                options_gated=True,wrong_source_rejected=True,old_price_rejected=True,
                exact_replay=True,no_duplicate=True,balance_minor_delta=0,minutes_delta=0,
                errors=c.errors,external=c.external)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    ap=argparse.ArgumentParser()
    ap.add_argument('prepared',type=Path)
    ap.add_argument('seed',type=int)
    ap.add_argument('--editor',action='store_true',help='requires actual #102 UI with native Attach')
    ap.add_argument('--exact-editor-label',action='store_true')
    ap.add_argument('--widths',type=int,nargs='+',default=[390,1440])
    ap.add_argument('--shots',type=Path)
    args=ap.parse_args()
    sys.path.insert(0,str(args.prepared.resolve()/'recipe/lab/internet-2027/107-webcheck'))
    binary=Path(os.environ['AIWORLD_BINARY']).resolve()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        for i,width in enumerate(args.widths):
            with tempfile.TemporaryDirectory(prefix='forms104-attach-') as tmp:
                c=Case(binary,Path(tmp)/'profile',args.seed+i,browser,width,args.shots)
                print(json.dumps(case(c,args.editor,args.exact_editor_label)),flush=True)
        browser.close()
