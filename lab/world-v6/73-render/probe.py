"""Run unchanged stock smoke and diagnose WebGL separately. No test interception."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'lab/world-v5/59-city'))
from compare import browser_for, desktop, ready, sync_playwright  # noqa: E402

GPU = """() => {
  const gl = document.querySelector('#city').getContext('webgl2');
  const ext = gl.getExtension('WEBGL_debug_renderer_info');
  return {
    renderer: gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER),
    version: gl.getParameter(gl.VERSION), shading: gl.getParameter(gl.SHADING_LANGUAGE_VERSION),
    maxVaryings: gl.getParameter(gl.MAX_VARYING_VECTORS),
    maxTextures: gl.getParameter(gl.MAX_TEXTURE_IMAGE_UNITS)
  };
}"""

# Only observe actual failing LINK_STATUS queries; never modify their result.
TRACE = """() => {
  const proto = WebGL2RenderingContext.prototype;
  const get = proto.getProgramParameter;
  window.failedPrograms = [];
  proto.getProgramParameter = function(program,key) {
    const value = get.call(this,program,key);
    if (key === this.LINK_STATUS && value === false) {
      if (this.isContextLost()) {
        window.failedPrograms.push({contextLost:true, shaders:[]});
        return value;
      }
      // Check a second time *only* for diagnostics. Three and its console
      // still receive the untouched, original false result.
      const ext = this.getExtension('KHR_parallel_shader_compile');
      const complete = ext && get.call(this, program, ext.COMPLETION_STATUS_KHR);
      window.failedPrograms.push({
        complete, repeatedLink: get.call(this, program, this.LINK_STATUS),
        link: this.getProgramInfoLog(program),
        shaders: (this.getAttachedShaders(program) || []).map(shader => ({
          type: this.getShaderParameter(shader, this.SHADER_TYPE),
          compiled: this.getShaderParameter(shader, this.COMPILE_STATUS),
          info: this.getShaderInfoLog(shader), source: this.getShaderSource(shader)
        }))
      });
    }
    return value;
  };
}"""


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def smoke(root, base, output):
    # Keep a progress log even when a slow driver or renderer kills the subprocess.
    log = output / 'stock.log'
    with log.open('w', encoding='utf-8') as stream:
        try:
            result = subprocess.run(
                [sys.executable, 'scripts/smoke_kyiv.py'], cwd=root,
                env=dict(os.environ, AIWORLD_URL=base), text=True,
                stdout=stream, stderr=subprocess.STDOUT, timeout=720)
            code = result.returncode
        except subprocess.TimeoutExpired:
            stream.write('Supervisor timeout after 720 seconds.\n')
            code = 124
    stdout = log.read_text(encoding='utf-8').replace(str(root), '.')
    stdout = stdout.replace(str(Path(playwright.__file__).resolve().parent), 'playwright')
    print(stdout, flush=True)
    write(output / 'stock.json', dict(exit=code, stdout=stdout))
    return code


def trace(base, out):
    with sync_playwright() as p, browser_for(p) as browser:
        page = browser.new_page(viewport={'width': 1150, 'height': 750}, reduced_motion='reduce')
        # Extra diagnostics may need to wait through the slow navigation that
        # failed in stock. These deadlines do not change smoke_kyiv.py.
        page.set_default_timeout(120000)
        page.set_default_navigation_timeout(300000)
        start = time.monotonic()
        page.add_init_script('(' + TRACE + ')()')
        errors = []
        warnings = []
        stage = 'embedded'
        page.on('pageerror', lambda e: errors.append([stage, 'exception', str(e)]))
        page.on('console', lambda m: errors.append([stage, m.type, m.text]) if m.type == 'error' else None)
        page.on('console', lambda m: warnings.append([stage, m.text]) if m.type == 'warning' else None)
        page.goto(base + '/#/world')
        frame = page.wait_for_selector('#wd-frame').content_frame()
        ready(frame)
        info = dict(browser=browser.version, gpu=frame.evaluate(GPU), errors=errors, warnings=warnings, programs=[], steps=[])

        def checkpoint(target):
            state = ready(target)
            programs = target.evaluate('window.failedPrograms.splice(0)')
            for i, program in enumerate(programs):
                for shader in program['shaders']:
                    path = out / f"{stage}-{i}-{shader['type']}.glsl"
                    source = shader.pop('source')
                    if source is not None:
                        path.write_text(source, encoding='utf-8')
                info['programs'].append(dict(stage=stage, **program))
            info['steps'].append(dict(stage=stage, triangles=state['triangles'], errors=len(errors),
                                      elapsed=round(time.monotonic() - start, 2)))
            print(stage, state['triangles'], programs, 'console errors:', len(errors), flush=True)
            write(out / 'trace.json', info)
            if programs or stage in ('banks', 'rain'):
                page.screenshot(path=out / (stage + '.png'), timeout=240000)

        checkpoint(frame)
        stage = 'summer'
        page.eval_on_selector('#wd-frame', "f=>f.dataset.worldDate='2019-06-01'")
        frame.wait_for_function('window.__aiw.season===1')
        checkpoint(frame)
        stage = 'square'
        frame.click('#sights')
        frame.click('#maidan')
        checkpoint(frame)
        stage = 'winter-night'
        frame.click('#weather')
        frame.select_option('#hour', '23')
        frame.select_option('#season', index=3)
        checkpoint(frame)
        stage = 'standalone'
        page.goto(base + '/kyiv.html')
        page.set_viewport_size({'width': 390, 'height': 740})
        checkpoint(page)
        info['standalone_gpu'] = page.evaluate(GPU)
        stage = 'street-address'
        page.fill('#search', 'Хрещатик 10')
        page.locator('#results button').first.click()
        checkpoint(page)
        page.set_viewport_size({'width': 510, 'height': 360})
        for i in range(10):
            stage = f'district-{i}'
            page.locator('#atlas').evaluate('b=>b.click()')
            page.locator('#districts button').nth(i).evaluate('b=>b.click()')
            checkpoint(page)
        stage = 'traffic'
        page.click('#traffic')
        page.click('#traffic')
        page.click('#camera')
        page.click('#street')
        checkpoint(page)
        for stage in ('whole', 'banks', 'fog', 'maidan', 'clouds', 'grey', 'rain', 'snow', 'clear'):
            if stage in ('whole', 'banks', 'maidan'):
                page.locator('#' + stage).evaluate('b=>b.click()')
            elif stage == 'fog':
                page.click('#weather')
                page.click('[data-mode="fog"]')
                page.press('#amount', 'Home')
                page.press('#amount', 'End')
                page.keyboard.press('Escape')
            else:
                if stage == 'clouds':
                    page.click('#weather')
                page.click(f'[data-mode="{stage}"]')
            checkpoint(page)
        page.context.close()
        write(out / 'trace.json', info)
        return errors or info['programs']


def run(args):
    root = args.root.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    with desktop(args.exe, root=root) as (base, call):
        digest = call('/api/world')['digest']
        code = smoke(root, base, args.out) if args.mode != 'trace' else 0
        failures = trace(base, args.out) if args.mode != 'smoke' else []
        assert call('/api/world')['digest'] == digest
        assert not failures and code == 0, (failures, code)


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('exe', type=Path)
    cli.add_argument('root', type=Path)
    cli.add_argument('out', type=Path)
    cli.add_argument('--mode', choices=['smoke', 'trace', 'both'], default='both')
    run(cli.parse_args())
