"""Separate microdiagnostic: same Debian SwiftShader; vary only driver worker count in a temp cwd."""
from pathlib import Path
import json
import os
import time
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright

TEST = """() => {
  const canvas = document.querySelector('canvas'), gl = canvas.getContext('webgl2', {
    stencil:true,alpha:true,antialias:true,powerPreference:'high-performance'
  }), values = [];
  const pr = gl.createProgram(), px = new Uint8Array(4);
  function shader(type, text) {
    const s = gl.createShader(type);
    gl.shaderSource(s, '#version 300 es\\n'+text);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s));
    gl.attachShader(pr,s);
  }
  shader(gl.VERTEX_SHADER, 'void main(){ gl_Position = vec4(vec2((gl_VertexID << 1) & 2,gl_VertexID & 2)*2.-1.,0.,1.); }');
  shader(gl.FRAGMENT_SHADER, 'precision highp float;out vec4 color;void main(){vec2 p=gl_FragCoord.xy*.007;for(int i=0;i<10;i++)p+=sin(p.yx);color=vec4(.5+.5*cos(p),.7,1.);}');
  gl.linkProgram(pr);
  if (!gl.getProgramParameter(pr,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(pr));
  gl.useProgram(pr);
  for(let i=0;i<5;i++){
    const t=performance.now();
    gl.drawArrays(gl.TRIANGLES,0,3);
    gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,px);
    if (gl.getError() !== 0) throw Error('GL failed');
    values.push(performance.now()-t);
  }
  return {values, pixel:Array.from(px), renderer:gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL)};
}"""


def diagnose(count):
    initial = os.getcwd()
    with TemporaryDirectory() as folder:
        try:
            # Configure only this browser's working directory. No system/browser install changes.
            os.chdir(folder)
            if count:
                Path('SwiftShader.ini').write_text(f'[Processor]\nThreadCount={count}\n')
            flags = ['--use-angle=swiftshader', '--enable-unsafe-swiftshader']
            with sync_playwright() as p, p.chromium.launch(
                    executable_path=os.getenv('CHROMIUM'), args=flags) as browser:
                t = time.monotonic()
                page = browser.new_page()
                errors = []
                page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.set_content('<canvas width="660" height="480"></canvas>')
                result = page.evaluate(TEST)
                result.update(requested_workers=count or 'default', browser=browser.version,
                              elapsed=round(time.monotonic()-t, 2), errors=errors)
                info = browser.new_browser_cdp_session().send('SystemInfo.getProcessInfo')['processInfo']
                for proc in info:
                    if proc['type'].lower() == 'gpu':
                        result['gpu_cpu_seconds'] = proc['cpuTime']
                        # Total threads, NOT a count of renderer workers.
                        tasks = Path(f"/proc/{proc['id']}/task")
                        if tasks.is_dir():
                            result['gpu_process_threads'] = len(list(tasks.iterdir()))
                assert not errors, errors
                return result
        finally:
            os.chdir(initial)


if __name__ == '__main__':
    for workers in [0, 2, 1, 4, 0]:
        print(json.dumps(diagnose(workers)), flush=True)
