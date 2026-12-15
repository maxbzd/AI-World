// Never interpolate between ground-level targets. The transition is an editorial
// cut under a veil, then a small eased arc at constant altitude over the district.
export function districtCamera({ fly, api, turn, veil, reduced, failed }) {
  let timer = 0, frame = 0;

  function stop() {
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    veil(false);
  }

  function show(target, done) {
    stop();
    if (!target) return done();
    const quiet = reduced();
    const angle = 0.56, radius = 1120, tilt = 1.16;
    function move() {
      fly(target.x, target.z, radius, quiet ? angle : angle - 0.13, tilt, target.name);
      const start = performance.now();
      let since;
      function check(now) {
        if (api.errors.length || now - start > 45000) {
          stop();
          return failed();
        }
        // The old frame may still be on screen while the new tiles load.
        if (api.ready && api.x === target.x && api.z === target.z && api.r === radius) {
          veil(false);
          if (quiet || reduced()) return done();
          since ??= now;
          const t = Math.min(1, (now - since) / 1100);
          turn(angle - 0.13 * (1 - t * t * (3 - 2 * t)));
          if (t === 1) {
            // Let the renderer consume the final heading before announcing a settled frame.
            frame = requestAnimationFrame(done);
            return;
          }
        }
        frame = requestAnimationFrame(check);
      }
      frame = requestAnimationFrame(check);
    }
    if (quiet) move();
    else {
      veil(true);
      timer = setTimeout(move, 190);
    }
  }

  return { stop, show };
}
