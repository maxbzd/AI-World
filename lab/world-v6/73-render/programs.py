"""Compile/link only. Do not replace the stock browser and image checks with this."""

import argparse
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from shader_sources import describe_sources
from probe import GPU, browser_for, sync_playwright, write


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/':
            return super().do_GET()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(b'<link rel="icon" href="data:,"><canvas id="city" width="1" height="1"></canvas><input id="amount" type="range" value="70">')


LINK = """async () => {
  const T = await import('/vendor/three.module.min.js');
  const a = await import('/kyiv/panorama.js');
  const {compositor} = await import('/kyiv/composite.js');
  const {createWeather, dampSurface} = await import('/kyiv/weather.js');
  const canvas = document.querySelector('#city');
  const renderer = new T.WebGLRenderer({canvas, antialias:true, powerPreference:'high-performance'});
  const gl = renderer.getContext();
  const camera = new T.PerspectiveCamera(), geo = new T.PlaneGeometry(1,1);
  const results = [];
  const material = (name, defines) => new T.ShaderMaterial({
    vertexShader: a[name+'Vertex'], fragmentShader: a[name+'Fragment'], defines
  });
  function inspect(label, scene) {
    const from = renderer.info.programs.length;
    renderer.compile(scene, camera);
    for (const program of renderer.info.programs.slice(from)) {
      const linked = gl.getProgramParameter(program.program, gl.LINK_STATUS);
      const info = gl.getProgramInfoLog(program.program);
      const shaders = gl.getAttachedShaders(program.program).map(shader => ({
        type: gl.getShaderParameter(shader, gl.SHADER_TYPE),
        compiled: gl.getShaderParameter(shader, gl.COMPILE_STATUS),
        info: gl.getShaderInfoLog(shader), source: gl.getShaderSource(shader)
      }));
      results.push({label, linked, info, shaders});
      // Keep Three's default first-use diagnostics on, including console errors.
      program.getUniforms();
    }
  }
  for (const [key, defines] of [
    ['sky', {}], ['terrain', {}], ['block', {}], ['lamp', {}], ['shore', {}],
    ['furniture', {}], ['furniture', {LUMINOUS:1}], ['furniture', {MONUMENT:1}]
  ]) {
    const mat = material(key, defines);
    const mesh = ['block','furniture'].includes(key) ? new T.InstancedMesh(geo, mat, 1) :
        key === 'lamp' ? new T.Points(geo, mat) : new T.Mesh(geo, mat);
    if (mesh.isInstancedMesh) mesh.setColorAt(0,new T.Color());
    inspect(key + Object.keys(defines).join(''), new T.Scene().add(mesh));
  }
  const sea = new T.Mesh(geo,material('terrain',{WATER_SURFACE:1}));
  inspect('compositor', compositor(sea, {group:new T.Group()}, {}).layer);
  const rain = new T.Scene();
  createWeather(rain, () => {});
  inspect('precipitation', rain);
  const pavement = new T.MeshLambertMaterial({map:new T.Texture()});
  pavement.onBeforeCompile = dampSurface;
  const scene = new T.Scene().add(new T.Mesh(geo,pavement));
  scene.fog = new T.FogExp2();
  inspect('dampSurface', scene);
  // Reuse the real onBeforeCompile hooks on a tiny synthetic city cell, including
  // sun shadows, street markings, tree instancing and winter lighting.
  const {buildings} = await import('/kyiv/architecture.js');
  const {makeGround} = await import('/kyiv/ground.js');
  const {forest} = await import('/kyiv/street.js');
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  const sun = new T.DirectionalLight();
  sun.castShadow = true;
  const {height, tile} = makeGround({half:80, size:40}, new Uint8Array(25).fill(90));
  const sample = {b:[], a:[], r:[], t:[0,0]};
  const street = new T.Scene().add(sun, sun.target, new T.HemisphereLight());
  street.fog = new T.FogExp2();
  street.add(buildings(sample, height, false, true).mesh);
  inspect('facade', street);
  street.add(tile(sample, 0, 0, false, true));
  inspect('road', street);
  street.add(forest(sample, height, 1, 0, 0, true));
  inspect('forest', street);
  renderer.dispose();
  return results;
}"""


def launch(p, legacy):
    if not legacy:
        return browser_for(p)
    return p.chromium.launch(executable_path=os.getenv('CHROMIUM'),
                             args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader',
                                   '--disable-dev-shm-usage', '--disable-webgl2'])


def run(root, out, legacy=False):
    handler = partial(Handler, directory=str(root / 'viewer'))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, \
            sync_playwright() as p, launch(p, legacy) as browser:
        Thread(target=server.serve_forever, daemon=True).start()
        page = browser.new_page()
        issues = []
        page.on('console', lambda m: issues.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: issues.append(str(e)))
        try:
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            programs = page.evaluate(LINK)
            for program in programs:
                describe_sources(program['shaders'])
            gpu = GPU.replace("getContext('webgl2')", "getContext('webgl')") if legacy else GPU
            result = dict(browser=browser.version, gpu=page.evaluate(gpu), programs=programs, errors=issues)
            write(out, result)
            print(result['browser'], result['gpu'], len(programs), issues, flush=True)
            expected = {'sky', 'terrain', 'block', 'lamp', 'shore', 'furniture', 'furnitureLUMINOUS',
                        'furnitureMONUMENT', 'compositor', 'precipitation', 'dampSurface', 'facade',
                        'road', 'forest'}
            assert {p['label'] for p in programs} == expected, programs
            assert len(programs) >= 16, programs
            assert all(row['linked'] and all(sh['compiled'] for sh in row['shaders']) for row in programs)
            assert not issues
        finally:
            server.shutdown()


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('root', type=Path)
    cli.add_argument('out', type=Path)
    cli.add_argument('--webgl1', action='store_true', help='Negative control: deliberately expect a failing link.')
    args = cli.parse_args()
    run(args.root.resolve(), args.out, args.webgl1)
