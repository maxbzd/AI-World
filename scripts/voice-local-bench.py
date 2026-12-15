"""CPU ASR on synthetic PCM. No API, user recordings, transcript logs or network."""
import argparse
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import statistics
import subprocess
import threading
from array import array
from concurrent.futures import ProcessPoolExecutor

import psutil
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
LINES = ROOT / "lab/world-v5/51-voice/voice-local-lines.tsv"


def phrases(split):
    items = LINES.read_text(encoding="utf-8").strip().splitlines()
    assert len(items) == 42
    for i, line in enumerate(items):
        if (split == 'control') == (i % 14 >= 10):
            yield (i, *line.split('\t'))


def neural_audio(folder):
    """Optional independent synthetic controls, not real users. Only local models."""
    import onnxruntime as ort
    from piper import PiperVoice, SynthesisConfig
    from piper.config import PiperConfig

    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    voices = {}
    for lang, name in [('ru', 'ru_RU-dmitri-medium'), ('uk', 'uk_UA-ukrainian_tts-medium')]:
        file = folder / (name + '.onnx')
        config = PiperConfig.from_dict(json.loads(file.with_suffix('.onnx.json').read_text(encoding='utf-8')))
        session = ort.InferenceSession(str(file), options, providers=['CPUExecutionProvider'])
        voices[lang] = PiperVoice(session=session, config=config)

    def generate(i, language, text):
        voice = voices[language]
        cfg = SynthesisConfig(speaker_id=0, noise_scale=0, noise_w_scale=0,
                              length_scale=1.08 if i % 2 else .95)
        raw = b''.join(chunk.audio_int16_bytes for chunk in voice.synthesize(text.lower(), syn_config=cfg))
        return subprocess.check_output(['ffmpeg', '-loglevel', 'error', '-f', 's16le', '-ar',
            str(voice.config.sample_rate), '-ac', '1', '-i', '-', '-ar', '16000', '-f', 's16le', '-'],
            input=raw)

    return generate


def sound(i, language, phrase, generate=None):
    pieces = []
    for part, text in enumerate(phrase.split('|')):
        lang = ('ru', 'uk')[part] if language == 'multi' else language
        if generate:
            pieces.append(generate(i, lang, text))
            continue
        wav = subprocess.check_output(["espeak-ng", "--stdout", "-v", lang, "-s",
                                       str(134 if i % 2 else 159), text])
        pcm = subprocess.check_output(["ffmpeg", "-loglevel", "error", "-i", "-", "-ar", "16000",
                                       "-ac", "1", "-f", "s16le", "-"], input=wav)
        pieces.append(pcm)
    data = (b'\0\0' * 7200).join(pieces)
    if i % 14 in (3, 12):
        rng = random.Random(51 + i)
        data = array('h', (max(-32768, min(32767, x + rng.randint(-180, 180)))
                           for x in array('h', data))).tobytes()
    return data


def fixtures(split, piper_dir, language):
    # Release the offline synthesizer and its tensor arena before measuring Chrome.
    generator = neural_audio(piper_dir) if piper_dir else None
    return {i: sound(i, lang, text, generator) for i,lang,text,_ in phrases(split)
            if not language or lang == language}


def tokens(text):
    return re.findall(r"[^\W_]+", text.lower().replace('ё', 'е'))


def score(phrase, facts, answer):
    reference, actual = tokens(phrase), tokens(answer)
    row = list(range(len(actual) + 1))
    for i, t in enumerate(reference, 1):
        last, row = row, [i]
        for j, u in enumerate(actual, 1):
            row.append(min(row[-1]+1, last[j]+1, last[j-1]+(t != u)))
    groups = facts.split(';')
    padded = ' ' + ' '.join(actual) + ' '
    missed = sum(not any((' ' + ' '.join(tokens(alt)) + ' ') in padded
                         for alt in fact.split('/')) for fact in groups)
    return dict(words=len(reference), errors=row[-1], facts=len(groups), misses=missed)


def monitor(stop, rss):
    root = psutil.Process()
    while not stop.wait(.05):
        total = 0
        for p in root.children(recursive=True):
            try:
                if 'chrom' in p.name().lower():
                    total += p.memory_info().rss
            except psutil.NoSuchProcess:
                pass
        rss.append(total)


def distribution(values):
    data = sorted(values)
    return [round(statistics.median(data), 1), round(data[math.ceil(.95 * len(data))-1], 1)]


RUN = """async ({data, language}) => {
  const pcm = Float32Array.from(new Int16Array(Uint8Array.from(atob(data),
    c=>c.charCodeAt(0)).buffer), v=>v/32768);
  const seconds = pcm.length / 16000;
  const start = performance.now();
  const worker = new Worker(workerURL, {type: 'module'});
  const signal = new AbortController().signal;
  try {
    if (!lib.hasSignal(pcm)) return {text: '', rejected: true, total: 0, asr: 0};
    await lib.ask(worker, {file: document.querySelector('input').files[0]}, signal);
    const loaded = performance.now();
    const {text} = await lib.ask(worker, {language, pcm}, signal);
    return {text: lib.safeText(text) ? text : '', rejected: !lib.localText(text,seconds), total: performance.now()-start, asr: performance.now()-loaded};
  } finally { worker.terminate(); }
}"""


def evaluate(pw, model, split, clips):
    browser = pw.chromium.launch(executable_path=os.environ['CHROMIUM'],
                                 args=['--disable-dev-shm-usage', '--host-resolver-rules=MAP * ~NOTFOUND'])
    ctx = browser.new_context(service_workers="block")
    page = ctx.new_page()
    page.route('http://127.0.0.1:38051/test', lambda route: route.fulfill(content_type='text/html',
                                                                          body='<input type="file">'))
    page.goto('http://127.0.0.1:38051/test')
    page.locator('input').set_input_files(str(model.resolve()))
    ctx.set_offline(True)
    requests = []
    ctx.on('request', lambda req: requests.append(req.url.split(':')[0]))
    page.evaluate("""async ([lib, worker]) => {
      const url = s => URL.createObjectURL(new Blob([s], {type: 'text/javascript'}));
      window.lib = await import(url(lib)); window.workerURL = url(worker);
      if (navigator.onLine) throw Error('not offline');
    }""", [(ROOT / 'app/ui' / ('voice-local' + suffix + '.js')).read_text(encoding='utf-8')
           for suffix in ('','-worker')])
    rows = []
    for i, lang, phrase, facts in phrases(split):
        if i not in clips:
            continue
        pcm = clips[i]
        rss = []
        stop = threading.Event()
        sample = threading.Thread(target=monitor, args=(stop, rss))
        sample.start()
        try:
            result = page.evaluate(RUN, {'data': base64.b64encode(pcm).decode(), 'language': lang})
        finally:
            stop.set()
            sample.join()
        row = dict(n=i+1, lang=lang, model=model.name, split=split,
                   pcm=hashlib.sha256(pcm).hexdigest(), audio_ms=len(pcm)/32,
                   rss_mib=round(max(rss, default=0)/1048576, 1), **score(phrase, facts, result.pop('text')),
                   **result)
        rows.append(row)
        print(json.dumps(row), flush=True)
    browser.close()
    assert not requests, requests
    for kind in ('ru', 'uk', 'multi', 'all'):
        subset = [r for r in rows if kind in (r['lang'], 'all')]
        if not subset:
            continue
        stats = {k:sum(r[k] for r in subset) for k in ('words','errors','facts','misses')}
        print(json.dumps(dict(lang=kind, split=split, model=model.name, n=len(subset),
                              rejected=sum(bool(r.get('rejected')) for r in subset),
                              exact_facts=sum(r['misses']==0 for r in subset), **stats,
                              total_ms=distribution([r['total'] for r in subset]),
                              asr_ms=distribution([r['asr'] for r in subset]),
                              peak_mib=max(r['rss_mib'] for r in subset), requests=len(requests))), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('packs', nargs='+', type=Path)
    parser.add_argument('--split', choices=['dev','control'], required=True)
    parser.add_argument('--lang', choices=['ru','uk','multi'], help='Optional same-input regression subset')
    parser.add_argument('--piper-dir', type=Path, help='Directory with the specified local Piper fixtures')
    args = parser.parse_args()
    assert score('нет сорок шесть', 'нет;сорок шесть/46', 'нет 46')['misses'] == 0
    assert score('нет сорок шесть', 'нет;сорок шесть/46', '146')['misses'] == 2
    assert score('а а', 'а', '')['errors'] == 2
    with ProcessPoolExecutor(max_workers=1) as pool:
        clips = pool.submit(fixtures, args.split, args.piper_dir, args.lang).result()
    with sync_playwright() as pw:
        for model in args.packs:
            evaluate(pw, model, args.split, clips)
