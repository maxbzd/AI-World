"""Paired cold-start Studio ASR. Synthetic fixtures only. No audio files as inputs."""
import argparse
import base64
import csv
import hashlib
import json
import math
import os
import random
import runpy
import threading
from array import array
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
UI = ROOT / 'app/ui'
old = runpy.run_path(str(ROOT / 'scripts/voice-local-bench.py'))


def cases(name='fresh'):
    with (HERE / f'{name}.tsv').open(encoding='utf-8') as f:
        for x in csv.DictReader(f, delimiter='\t'):
            yield int(x['id']), x['lang'], int(x['noise']), x['phrase'], x['facts']


def render(piper_dir, name):
    generate = old['neural_audio'](piper_dir) if piper_dir else None
    out = {}
    for i, lang, noise, phrase, _ in cases(name):
        # Indices 0/1 choose only speaking rate, never trigger #51's additive noise.
        pace = ((i - 1) // 2) % 2
        parts = [old['sound'](pace, lang, part, generate) for part in phrase.split('|')]
        data = (b'\0\0' * 9600).join(parts)
        if noise:
            rng = random.Random(74000 + i)
            data = array('h', (max(-32768, min(32767, x + rng.randint(-240, 240)))
                               for x in array('h', data))).tobytes()
        out[i] = data
    return out


def score(phrase, tagged, text):
    groups = [group.split(':', 1)[1] for group in tagged.split(';')]
    s = old['score'](phrase, ';'.join(groups), text)
    bits = ''.join(str(old['score']('', group, text)['misses']) for group in groups)
    assert bits.count('1') == s['misses']
    return s['errors'], bits


RUN = """async ({data, language, split}) => {
  const pcm = Float32Array.from(new Int16Array(Uint8Array.from(atob(data),
    c=>c.charCodeAt(0)).buffer), v=>v/32768);
  const seconds = pcm.length / 16000;
  const start = performance.now();
  const worker = new Worker(workerURL, {type: 'module'});
  const signal = new AbortController().signal;
  try {
    const signalPresent = lib.hasSignal(pcm);
    await lib.ask(worker, {file: document.querySelector('input').files[0]}, signal);
    const loaded = performance.now();
    // Like Studio, a real pack was loaded before recording. A signal
    // rejection is a blank outcome, not grounds to drop this pair.
    if (!signalPresent) return {text:'', converted:'', offers:0, flags:0, blocked:1,
                                segments:0, total:loaded-start, asr:0};
    const result = await lib.ask(worker, {language, pcm, split}, signal);
    const finished = performance.now();
    const rejected = !lib.localText(result.text,seconds);
    const text = rejected ? '' : result.text;
    const marks = review.inspectSpeech(text);
    const buttons = marks.filter(m=>m.digits);
    let converted = text;
    // A counterfactual, not player actions. Use exactly the suggestions available in the UI.
    for (const m of buttons.reverse()) {
      converted = converted.slice(0,m.start)+m.digits+converted.slice(m.end);
    }
    return {text, converted, offers:buttons.length, flags:marks.length,
      blocked:Number(rejected), segments:result.segments ?? 1,
      total:finished-start, asr:finished-loaded};
  } finally { worker.terminate(); }
}"""


def evaluate(pw, model, arm, source, caseset, clips, indices):
    browser = pw.chromium.launch(executable_path=os.environ['CHROMIUM'],
        args=['--disable-dev-shm-usage', '--host-resolver-rules=MAP * ~NOTFOUND'])
    ctx = browser.new_context(service_workers='block')
    page = ctx.new_page()
    setup = 'http://127.0.0.1:38074/test'
    page.route(setup, lambda route: route.fulfill(content_type='text/html', body='<input type=file>'))
    page.goto(setup)
    page.locator('input').set_input_files(str(model.resolve()))
    ctx.set_offline(True)
    requests = []
    ctx.on('request', lambda _: requests.append('request'))
    page.on('websocket', lambda _: requests.append('socket'))
    page.evaluate("""async ([lib, worker, review]) => {
      const url = s => URL.createObjectURL(new Blob([s], {type:'text/javascript'}));
      window.lib = await import(url(lib)); window.workerURL = url(worker);
      window.review = await import(url(review));
      if (navigator.onLine) throw Error('not offline');
    }""", [(UI / file).read_text(encoding='utf-8') for file in
           ('voice-local.js', 'voice-local-worker.js', 'voice-review.js')])
    for i, lang, noise, phrase, tagged in cases(caseset):
        if indices and i not in indices:
            continue
        pcm = clips[i]
        rss = []
        stop = threading.Event()
        sample = threading.Thread(target=old['monitor'], args=(stop, rss))
        sample.start()
        try:
            result = page.evaluate(RUN, {'data': base64.b64encode(pcm).decode(),
                                         'language': 'multi' if arm == 'M' else lang,
                                         'split': arm == 'C'})
        finally:
            stop.set()
            sample.join()
        if requests:
            raise RuntimeError('unexpected connection attempt')
        errors, misses = score(phrase, tagged, result.pop('text'))
        c_errors, c_misses = score(phrase, tagged, result.pop('converted'))
        row = dict(source=source, arm=arm, n=i, lang=lang,
                   pcm=hashlib.sha256(pcm).hexdigest(), samples=len(pcm)//2,
                   rss=round(max(rss)/1048576, 1), requests=len(requests),
                   errors=errors, missed=misses, digits_errors=c_errors, digits_missed=c_misses,
                   **{k: round(v, 2) for k, v in result.items()})
        print(json.dumps(row, separators=(',', ':'), allow_nan=False), flush=True)
    browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packs', type=Path, help='directory with base.awv and/or small.awv')
    parser.add_argument('--piper-dir', type=Path, help='omit for eSpeak NG')
    parser.add_argument('--arms', default='ABCM', help='A=Base, B=Small, C=Base+pause, M=Base auto RU/UK')
    parser.add_argument('--ids', type=int, nargs='+')
    parser.add_argument('--set', choices=('fresh', 'check'), default='fresh')
    args = parser.parse_args()
    if not args.arms or not set(args.arms) <= set('ABCM') or len(args.arms) != len(set(args.arms)):
        parser.error('unexpected or duplicate arm')
    if args.ids and (len(args.ids) != len(set(args.ids)) or
                     not set(args.ids) <= {x[0] for x in cases(args.set)}):
        parser.error('unknown or duplicate input')
    with ProcessPoolExecutor(max_workers=1) as pool:
        clips = pool.submit(render, args.piper_dir, args.set).result()
    with sync_playwright() as pw:
        for arm in args.arms:
            pack = args.packs / ('small.awv' if arm == 'B' else 'base.awv')
            evaluate(pw, pack, arm, 'piper' if args.piper_dir else 'espeak', args.set, clips, args.ids)
