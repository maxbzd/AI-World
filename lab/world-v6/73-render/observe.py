"""Diagnostic run of the original stock file, with a passive first-link observer.

Unlike probe.py --mode trace there are no extra screenshots, waits or API calls
between inputs. Stock runs in a separate process without this observer remain
the acceptance test. Never change the return of any WebGL call.
"""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

from playwright.sync_api import Browser

from probe import desktop, write, TRACE

LIVE = """(() => {
  (""" + TRACE + """)();
  // Keep this report separate from Three's error and do not use console.error.
  const send = data => console.debug('aiw73:' + JSON.stringify({
    location: document.querySelector('#location b')?.textContent,
    view: window.__aiw && [__aiw.r, __aiw.weather, __aiw.overview],
    draws: window.__aiw?.draws, elapsed: Math.round(performance.now()),
    ...data
  }));
  // When the context is already lost getAttachedShaders cannot retrieve
  // the failing pair. Keep only weak references to inputs on the caller side.
  const proto = WebGL2RenderingContext.prototype;
  const source = proto.shaderSource, attach = proto.attachShader;
  const code = new WeakMap(), inputs = new WeakMap();
  proto.shaderSource = function(shader, text) {
    const result = source.call(this, shader, text);
    if (shader) code.set(shader, text);
    return result;
  };
  proto.attachShader = function(program, shader) {
    const result = attach.call(this, program, shader);
    if (!program || !shader) return result; // context loss may return null handles
    const list = inputs.get(program) || [];
    list.push(shader);
    inputs.set(program, list);
    return result;
  };
  const get = proto.getProgramParameter;
  let current;
  proto.getProgramParameter = function(program, key) {
    current = program;
    try { return get.call(this, program, key); }
    finally { current = null; }
  };
  window.failedPrograms.push = program => {
    if (!program.shaders.length && inputs.has(current)) {
      program.inputsOnly = true;
      program.shaders = inputs.get(current).map((shader, i) => ({source: code.get(shader), type: i}));
    }
    send({program});
  };
  document.addEventListener('webglcontextrestored', e => send({contextRestored: e.target.id}), true);
  document.addEventListener('webglcontextlost', e => send({
    contextLost: e.target.id, reason: e.statusMessage
  }), true);
})();"""


def run(args):
    out = args.out.resolve()
    root = args.root.resolve()
    out.mkdir(parents=True, exist_ok=False)
    target = root / 'scripts/smoke_kyiv.py'
    original = Browser.new_page
    result = dict(programs=[], errors=[], warnings=[], contextEvents=[], complete=False)

    def note(message):
        text = message.text
        if message.type == 'debug' and text.startswith('aiw73:'):
            event = json.loads(text[len('aiw73:'):])
            if 'program' in event:
                for shader in event['program']['shaders']:
                    source = shader.pop('source')
                    if source:
                        name = f"program-{len(result['programs'])}-{shader['type']}.glsl"
                        (out / name).write_text(source, encoding='utf-8')
                        shader['file'] = name
                result['programs'].append(event)
            else:
                result['contextEvents'].append(event)
            print('observed:', event, flush=True)
        elif message.type in ('error', 'warning'):
            result['errors' if message.type == 'error' else 'warnings'].append(text)
        else:
            return
        write(out / 'observed.json', result)

    def observe(browser, *pos, **kw):
        page = original(browser, *pos, **kw)
        result['browser'] = browser.version
        page.add_init_script(LIVE)
        page.on('console', note)
        page.on('pageerror', lambda exc: result['errors'].append(str(exc)))
        return page

    with desktop(args.exe, root=root) as (base, call):
        digest = call('/api/world')['digest']
        try:
            with patch.object(Browser, 'new_page', observe), \
                    patch.object(sys, 'argv', [str(target)]), \
                    patch.dict(os.environ, {'AIWORLD_URL': base}):
                runpy.run_path(str(target), run_name='__main__')
            result['complete'] = True
            assert not result['errors'] and not result['programs']
        finally:
            write(out / 'observed.json', result)
            assert call('/api/world')['digest'] == digest


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('exe', type=Path)
    cli.add_argument('root', type=Path)
    cli.add_argument('out', type=Path)
    run(cli.parse_args())
