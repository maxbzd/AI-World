"""Run unchanged stock smoke and diagnose WebGL separately. No test interception."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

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
    if (key === this.LINK_STATUS && value === false && !this.isContextLost()) {
      window.failedPrograms.push({
        link: this.getProgramInfoLog(program),
        shaders: this.getAttachedShaders(program).map(shader => ({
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
    result = subprocess.run(
        [sys.executable, 'scripts/smoke_kyiv.py'], cwd=root,
        env=dict(os.environ, AIWORLD_URL=base), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=480)
    print(result.stdout, flush=True)
    write(output / 'stock.json', dict(exit=result.returncode, stdout=result.stdout.replace(str(root), '.')))
    return result.returncode


def trace(base, out):
    with sync_playwright() as p, browser_for(p) as browser:
        page = browser.new_page(viewport={'width': 510, 'height': 360}, reduced_motion='reduce')
        page.set_default_timeout(120000)
        page.add_init_script('(' + TRACE + ')()')
        errors = []
        stage = 'home'
        page.on('pageerror', lambda e: errors.append([stage, 'exception', str(e)]))
        page.on('console', lambda m: errors.append([stage, m.type, m.text]) if m.type == 'error' else None)
        page.goto(base + '/kyiv.html')
        ready(page)
        gpu = page.evaluate(GPU)
        print(browser.version, gpu, flush=True)
        info = dict(browser=browser.version, gpu=gpu, errors=errors, programs=[])
        for stage in ['home', 'whole', 'banks', 'fog', 'maidan', 'clouds', 'grey', 'rain', 'snow', 'clear']:
            if stage in ('whole', 'banks', 'maidan'):
                page.locator('#' + stage).evaluate('b => b.click()')
            elif stage != 'home':
                page.locator(f'[data-mode="{stage}"]').evaluate('b => b.click()')
            state = ready(page)
            page.screenshot(path=out / (stage + '.png'))
            programs = page.evaluate('window.failedPrograms.splice(0)')
            for i, program in enumerate(programs):
                for shader in program['shaders']:
                    path = out / f"{stage}-{i}-{shader['type']}.glsl"
                    path.write_text(shader.pop('source'), encoding='utf-8')
                info['programs'].append(dict(stage=stage, **program))
            print(stage, state['triangles'], programs, 'console errors:', len(errors), flush=True)
            write(out / 'trace.json', info)
        page.context.close()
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
