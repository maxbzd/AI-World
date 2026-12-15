"""Studio R6 with synthetic Web Audio. No user mic or external requests.
UI failures use an explicit Worker double. --pack additionally runs real WASM ASR.
"""
import argparse
import base64
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from studio16_cases import desktop, VOICE_KEY

MIC = """
window.mic = { mode:'speech', tracks:[], pending:0, asks:0, replies:0, jobs:0,
              open(){return this.tracks.filter(t=>t.readyState==='live').length} };
Object.defineProperty(navigator,'mediaDevices',{value:{
  getUserMedia: async ({audio,video}) => {
    mic.asks++;
    if (!audio || video || mic.mode==='deny') throw new DOMException('Denied','NotAllowedError');
    if (mic.mode==='late') await new Promise(r=>setTimeout(r,500));
    mic.ctx ??= new AudioContext();
    await mic.ctx.resume();
    const target = mic.ctx.createMediaStreamDestination();
    const buffer = mic.ctx.createBuffer(1, mic.pcm?.length || 32000, 16000);
    const data = buffer.getChannelData(0);
    if (mic.pcm) data.set(mic.pcm);
    else if (mic.mode==='noise') {
      let seed=51;
      for(let i=0;i<data.length;i++) {
        seed=(Math.imul(seed,1664525)+1013904223)>>>0;
        data[i]=(seed/2**32-.5)*.5;
      }
    } else if (mic.mode!=='silence') {
      for(let i=0;i<data.length;i++) data[i]=.4*Math.sin(i*.17)*(i%4500<2700?1:.015);
    }
    const source = mic.ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(target);
    mic.tracks.push(...target.stream.getTracks());
    mic.start = mic.ctx.currentTime + .15;
    source.start(mic.start);
    return target.stream;
  }
}});
"""

FAKE = """
window.Worker = class {
  constructor(){mic.pending++}
  terminate(){if(!this.done){this.done=true;mic.pending--}}
  postMessage(data) {
    if(data.file) {
      setTimeout(()=>this.onmessage?.({data:{ready:true}}),10);
    } else {
      mic.jobs++;
      const reply = this.onmessage;
      setTimeout(()=>{mic.replies++;reply?.({data:{text:mic.reply||'Поправка: сорок шесть.'}})},mic.delay||10)
    }
  }
};
"""


def create(page, app, fake=False):
    page.set_default_timeout(20_000)
    page.add_init_script(MIC + (FAKE if fake else ''))
    page.goto(app.ui)
    page.locator('[data-do=create]').click()
    root = page.locator('dialog[open]')
    host = root.locator('.studio-voice')
    text = root.get_by_label('Описание нового героя')
    controls = lambda name: host.locator('[data-voice='+name+']')
    return root, host, text, controls


def test_ui(app, page, sample):
    root, host, text, b = create(page, app, fake=True)
    text.fill('Сохранить начало')
    note = host.get_by_role('status')
    start, stop, send, cancel = [b(a) for a in ('start','stop','send','cancel')]
    expect(host.get_by_label('Распознавание речи')).to_have_value('local')
    expect(start).to_be_disabled()
    pack = host.get_by_label('Файл модели Whisper')
    pack.set_input_files({'name':'empty.awv','mimeType':'application/octet-stream','buffer':b''})
    expect(start).to_be_disabled()
    pack.set_input_files(str(sample))
    expect(start).to_be_enabled()
    assert page.evaluate("mic.asks") == 0
    page.evaluate("mic.mode='deny'")
    start.click()
    expect(note).to_contain_text('Нет доступа')
    page.evaluate("mic.mode='late'")
    start.click()
    expect(note).to_contain_text('Разрешите')
    cancel.click()
    page.wait_for_timeout(600)
    assert page.evaluate("mic.open()+mic.pending") == 0

    def record(mode='speech'):
        page.evaluate("x=>mic.mode=x", mode)
        before = page.evaluate('mic.asks')
        start.evaluate('(b)=>{b.click();b.click()}')
        expect(note).to_contain_text('Идёт запись')
        assert page.evaluate('mic.asks') == before+1 and page.evaluate('mic.open()') == 1
        page.wait_for_function('mic.ctx.currentTime - mic.start >= .85')
        stop.click()
        # Recorder.onstop is asynchronous. A hidden previous button can still
        # have the right label; the JS double-click below bypasses actionability.
        expect(send).to_be_visible()
        expect(note).to_contain_text('Микрофон выключен')
        expect(send).to_contain_text('на устройстве')
        assert page.evaluate('mic.open()') == 0

    for mode in ('silence','noise'):
        record(mode)
        send.click()
        expect(note).to_contain_text('Тишина')
    assert page.evaluate('mic.jobs') == 0
    record()
    cancel.click()
    expect(text).to_have_value('Сохранить начало')
    record()
    page.evaluate('mic.delay=800')
    send.evaluate('(b)=>{b.click();b.click()}')
    page.wait_for_function('mic.jobs===1')
    cancel.click()
    page.wait_for_function('mic.replies===1')
    assert page.evaluate('mic.pending+mic.open()') == 0
    expect(text).to_have_value('Сохранить начало')
    record()
    send.click()
    page.wait_for_function('mic.jobs===2')
    text.fill('Правка вручную')
    page.wait_for_function('mic.replies===2')
    expect(text).to_have_value('Правка вручную')
    record()
    page.evaluate('mic.delay=10')
    send.click()
    expect(text).to_have_value('Правка вручную Поправка: сорок шесть.')
    assert not app.model.sent
    text.fill('а' * 5999)
    record()
    send.click()
    expect(note).to_contain_text('Не хватает')
    assert len(text.input_value()) == 5999
    text.fill('Без изменений')
    start.click()
    expect(note).to_contain_text('Идёт запись')
    root.locator('[data-tool=exit]').click()
    page.wait_for_function('!mic.pending && !mic.open()')
    page.locator('[data-do=chat]').click()
    chat = page.locator('.st-chat')
    expect(chat.locator('[data-voice=start]')).to_be_enabled()
    chat.get_by_label('Сообщение соавтору').fill('Не переносить другому герою')
    chat.locator('[data-voice=start]').click()
    expect(chat.locator('.studio-voice [role=status]')).to_contain_text('Идёт запись')
    page.locator('[data-pick][aria-pressed=false]').first.click()
    page.wait_for_function('!mic.pending && !mic.open()')
    expect(chat.get_by_label('Сообщение соавтору')).to_have_value('')
    chat.locator('[data-do=close]').click()
    page.locator('[data-do=create]').click()
    start.click()
    expect(note).to_contain_text('Идёт запись')
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    assert page.evaluate('mic.pending+mic.open()') == 0
    record()
    page.evaluate('mic.delay=1500')
    send.click()
    page.wait_for_function('mic.jobs===5')
    app.world(51092)
    expect(note).to_contain_text('Мир изменился')
    expect(text).to_have_value('Без изменений')
    assert not app.model.sent
    record()
    page.evaluate("mic.delay=10;mic.reply='В школе есть. '.repeat(8)")
    send.click()
    expect(note).to_contain_text('Не удалось разобрать')
    expect(text).to_have_value('Без изменений')
    start.click()
    expect(note).to_contain_text('Идёт запись')
    page.evaluate("addEventListener('pagehide',()=>sessionStorage.setItem('mic-test',mic.open()+mic.pending))")
    page.reload()
    live = page.evaluate("sessionStorage.getItem('mic-test')")
    assert live == '0', live
    print('UI double: missing/empty pack, microphone denial/late grant, duplicate start/send, silence, '
          'noise, stop, cancellation, manual edits, overflow, hero switch, modal close, real page reload, ASR loop, real world switch: OK')
    page.close()


def real(app, page, args, broken, audio):
    if not args.no_keys:
        app.setup()
        app.api('settings', {'keys':{'DEEPGRAM_API_KEY':VOICE_KEY}})
    app.world(51109)
    root, host, field, b = create(page, app)
    status = host.get_by_role('status')
    engine = host.get_by_label('Распознавание речи')
    if args.no_keys:
        expect(engine).to_have_value('local')
        expect(host.locator('option[value=deepgram]')).to_be_disabled()
        assert not root.locator('[data-tool=draft-model]').count()
    else:
        expect(engine).to_have_value('deepgram')
        engine.select_option('local')
    host.get_by_label('Язык диктовки').select_option('uk' if args.no_keys else 'ru')
    field.fill('Было:')
    file = host.get_by_label('Файл модели Whisper')
    file.set_input_files(str(broken))
    b('start').click()
    expect(status).to_contain_text('повреждён', timeout=15000)
    assert page.evaluate('mic.asks') == 0
    expect(field).to_have_value('Было:')
    page.evaluate('''encoded=>{mic.pcm=Float32Array.from(new Int16Array(Uint8Array.from(atob(encoded),
        c=>c.charCodeAt(0)).buffer),v=>v/32768).map(x=>x*.95)}''',
        base64.b64encode(audio).decode())
    file.set_input_files(str(args.pack.resolve()))
    b('start').click()
    expect(status).to_contain_text('Идёт запись', timeout=90000)
    if args.shots:
        args.shots.mkdir(parents=True,exist_ok=True)
        host.screenshot(path=args.shots/'recording.png')
    page.wait_for_function('t=>mic.ctx.currentTime - mic.start >= t', arg=len(audio)/32000 + .4)
    expect(status).to_contain_text('Идёт запись')
    b('stop').click()
    expect(b('send')).to_contain_text('на устройстве')
    assert page.evaluate('mic.open()') == 0
    assert not app.model.sent
    b('send').click()
    expect(status).to_contain_text('Проверьте имена', timeout=90000)
    assert field.input_value().startswith('Было: ') and not app.model.sent
    assert not root.locator('[data-tool=draft-add]').count()
    if args.shots:
        root.screenshot(path=args.shots/'before-correction.png')
    correction = ('Лідія, перекладачка зі Львова.' if args.no_keys
                  else 'Дмитрий, 46 лет. Ведёт кружок для соседей.')
    field.fill(correction)
    if args.shots:
        root.screenshot(path=args.shots/'edited.png')
    assert not app.model.sent
    if args.no_keys:
        root.locator('[data-tool=exit]').click()
        page.locator('[data-do=create]').click()
        expect(field).to_have_value(correction)
        assert not app.model.sent
        print('WASM: no API keys → local UK dictation → manual edit → reopened draft, no submission')
        page.close()
        return
    app.model.kind='question'
    root.locator('[data-tool=draft-model]').click()
    expect(root.locator('.st-draft-note')).to_contain_text('сумму')
    assert len(app.model.sent)==1 and app.model.sent[0][1]['message']==correction
    assert not root.locator('[data-tool=draft-add]').count()
    assert len(app.api(app.prefix + 'prepare', {'offline': True})['people']) == 5
    root.locator('[data-tool=exit]').click()
    page.locator('[data-do=chat]').click()
    chat = page.locator('.st-chat')
    expect(chat.get_by_label('Распознавание речи')).to_have_value('local')
    expect(chat.locator('[data-voice=start]')).to_be_enabled()
    print('WASM: corrupt pack blocked before mic; valid pack → WebAudio/Opus → editable text; '
          'only manually corrected text reached loopback editor; no resident created')
    page.close()


def run(args):
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder = Path(tmp)
        broken = folder / 'wrong.awv'
        with broken.open('wb') as f:
            f.truncate(66097962)
        if args.pack:
            bench = runpy.run_path(str(Path(__file__).with_name('voice-local-bench.py')))
            synth = bench['neural_audio'](args.piper_dir) if args.piper_dir else None
            voice = ('uk', 'Лідія працює перекладачкою у Львові') if args.no_keys else (
                     'ru', 'Ему тридцать шесть нет сорок шесть')
            audio = bench['sound'](1, *voice, synth)
            del synth
        with desktop(str(args.exe.resolve()), folder) as app:
            if not args.no_keys:
                app.setup()
            app.world(51091)
            browser = pw.chromium.launch(executable_path=os.environ['CHROMIUM'],
                args=['--disable-dev-shm-usage','--autoplay-policy=no-user-gesture-required',
                      '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            ctx = browser.new_context(service_workers='block',viewport={'width':1360,'height':860})
            forbidden, errors = [], []
            def guard(route):
                url=route.request.url
                if url.startswith(app.base + '/') and '/dictation' not in url:
                    route.continue_()
                else:
                    forbidden.append('unexpected request')
                    route.abort()
            ctx.route('**/*', guard)
            ctx.on('page', lambda p: p.on('pageerror', lambda _:errors.append('page error')))
            if not args.real_only:
                test_ui(app, ctx.new_page(), broken)
            if args.pack:
                real(app, ctx.new_page(), args, broken, audio)
            browser.close()
            assert not errors and not forbidden, (errors, forbidden)
            print('No external browser or Deepgram requests, no page errors')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('exe', type=Path)
    parser.add_argument('--pack', type=Path)
    parser.add_argument('--piper-dir', type=Path)
    parser.add_argument('--shots', type=Path)
    parser.add_argument('--real-only',action='store_true')
    parser.add_argument('--no-keys', action='store_true', help='Independent UK audio, no editor or ASR keys')
    args = parser.parse_args()
    if args.no_keys:
        args.real_only = True
    if args.real_only and not args.pack:
        parser.error('real run needs --pack')
    run(args)
