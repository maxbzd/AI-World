"""A single pixel scene to separate resource lifetime from city shaders."""
import argparse
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from probe import GPU, browser_for, sync_playwright, write
from programs import Handler

EXERCISE = """async clean => {
  const T = await import('/vendor/three.module.min.js');
  const {retire} = await import('/kyiv/retire.js');
  const canvas = document.querySelector('#city');
  const renderer = new T.WebGLRenderer({canvas, antialias:true, powerPreference:'high-performance'});
  const gl = renderer.getContext();
  const camera = new T.PerspectiveCamera();
  camera.position.z = 2;
  const scene = new T.Scene();
  const tile = new T.DataTexture(new Uint8Array([122, 35, 40, 255]), 1, 1);
  tile.needsUpdate = true;
  const mesh = new T.InstancedMesh(new T.PlaneGeometry(1, 1), new T.MeshBasicMaterial({map:tile}), 1);
  scene.add(mesh);
  const background = new T.DataTexture(new Uint8Array([10, 11, 12, 255]), 1, 1);
  background.needsUpdate = true;
  scene.background = background;
  const target = new T.WebGLRenderTarget(1, 1, {depthTexture: new T.DepthTexture(1,1)});
  const result = [];
  const record = where => result.push({where, error:gl.getError(), lost:gl.isContextLost()});
  function draw() {
    renderer.setRenderTarget(target);
    renderer.render(scene, camera);
    renderer.setRenderTarget(null);
    renderer.render(scene, camera);
  }
  function release() {
    for (const [name, o] of Object.entries({mesh, geometry:mesh.geometry, tile, material:mesh.material, target, background})) {
      o.dispose();
      record(name);
    }
  }
  draw();
  record('before');
  const loss = gl.getExtension('WEBGL_lose_context');
  const event = type => new Promise(resolve => canvas.addEventListener(type, resolve, {once:true}));
  const lost = event('webglcontextlost');
  loss.loseContext();
  await lost;
  if (!gl.isContextLost()) throw Error('context not lost');
  if (clean) {
    retire(scene);
    target.dispose();
  }
  await new Promise(r=>setTimeout(r,160));
  const restored = event('webglcontextrestored');
  loss.restoreContext();
  await restored;
  draw();
  record('restore');
  release();
  renderer.dispose();
  return result;
}"""


def run(root, out):
    handler = partial(Handler, directory=str(root / 'viewer'))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, \
            sync_playwright() as p, browser_for(p) as browser:
        Thread(target=server.serve_forever, daemon=True).start()
        data = dict(browser=browser.version)
        try:
            for clean in (False, True):
                page = browser.new_page()
                errors, warnings = [], []
                page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
                page.on('console', lambda m: warnings.append(m.text) if m.type == 'warning' else None)
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                checks = page.evaluate(EXERCISE, clean)
                data['gpu'] = page.evaluate(GPU)
                page.context.close()
                result = dict(checks=checks, warnings=warnings, errors=errors)
                data['clean' if clean else 'control'] = result
                print(clean, result, flush=True)
                write(out, data)
                assert not errors, errors
                assert not any(x['lost'] for x in checks), checks
                assert not any(x['error'] for x in checks[:2]), checks
                if clean:
                    assert not any(x['error'] for x in checks), checks
                    assert not any('INVALID_OPERATION' in w for w in warnings), warnings
                elif not any(x['error'] for x in checks):
                    # A newer browser/Three may not reproduce the negative control.
                    print('No invalid deletes on this implementation in the control.')
        finally:
            server.shutdown()


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('root', type=Path)
    cli.add_argument('out', type=Path)
    args = cli.parse_args()
    run(args.root.resolve(), args.out)
