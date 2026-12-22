// "Первая орбита". One small CPU renderer shared by the title screen and the actual game.
// No WebGL, sound, font or remote asset prerequisites. The map is the Planet page's 2° bitmap.
import { LAND } from '/land.js';

const TAU = 2 * Math.PI;
const {sin, cos} = Math;
const mix = (a, b, f) => a + (b - a) * f;
function ease(start, end, t) {
  const x = Math.max(0, Math.min(1, (t - start) / (end - start)));
  return x * x * (3 - 2 * x);
}

function continents() {
  const land = atob(LAND), points = [];
  for (let row = 0; row < 77; row++) {
    const lat = (89 - row * 2) * TAU / 360;
    for (let col = 0; col < 180; col += row < 6 ? 3 : row < 13 ? 2 : 1) {
      const n = row * 180 + col;
      if (!(land.charCodeAt(n >> 3) & (1 << (n % 8)))) continue;
      const lon = (col * 2 - 179) * TAU / 360;
      points.push([cos(lat) * sin(lon), sin(lat), cos(lat) * cos(lon)]);
    }
  }
  return points;
}

function tint(gradient, stops) {
  for (const [at, colour] of stops) gradient.addColorStop(at, colour);
  return gradient;
}

// Reuse a little additive glow sprite; never run a full-screen blur.
function glowStamp() {
  const sheet = document.createElement('canvas');
  sheet.width = sheet.height = 128;
  const g = sheet.getContext('2d');
  g.fillStyle = tint(g.createRadialGradient(64, 64, 0, 64, 64, 64), [
    [0,'#fffbe7'], [.046,'#ffe7b7f0'], [.15,'#ffd28299'], [.4,'#f5874b40'], [1,'#db605200'],
  ]);
  g.fillRect(0, 0, 128, 128);
  return sheet;
}

function theatre(canvas, population) {
  const ctx = canvas.getContext('2d');
  const dots = continents(), flare = glowStamp();
  // Deterministic depth and phase. Do not consume the simulation's random stream.
  let seed = 8721 + population;
  function random() {
    seed = seed * 16807 % 2147483647;
    return seed / 2147483647;
  }
  const stars = Array.from({length:800}, () => [random(), random(), random()]);
  // Each light follows one independent trajectory. Cap work on very large imports.
  const beads = Array.from({length:Math.min(1200, population)}, (_, n) =>
    ({angle:random()*TAU, orbit:n%5, size:.35+random(), scatter:random()-.5}));
  const tilt = [-.26, -.22, -.19, .62, -1.14];
  const stretch = [1.72, 1.57, 1.45, 1.23, 1.13];
  let scale = 1, w = 0, h = 0;

  function light(x, y, size, alpha = 1, height = size) {
    ctx.globalAlpha = alpha;
    ctx.drawImage(flare, x-size, y-height, size*2, height*2);
    ctx.globalAlpha = 1;
  }

  // Front and back passes keep the rings physically occluded by the planet.
  function armillary(r, t, front, unfold) {
    const offset = front ? 0 : Math.PI;
    for (let i = 0; i < tilt.length; i++) {
      const a = r * mix(1, stretch[i], unfold);
      const b = a * mix(1, (i < 3 ? .23 : .35) + .055 * cos(t * 1.7 + i), unfold);
      ctx.save();
      ctx.rotate(tilt[i] * unfold + (i % 2 ? .1 : -.1) * sin(t * .8));
      ctx.lineWidth = .9;
      ctx.strokeStyle = front ? '#ffd99b80' : '#b7c6ed4d';
      ctx.beginPath();
      ctx.ellipse(0, 0, a, b, 0, offset, offset + Math.PI);
      ctx.stroke();
      // Five etched hairlines, with thinner satellite rings caught in the light.
      if (i === 0 || i === 3) {
        ctx.strokeStyle = '#fcdfbf40';
        ctx.beginPath();
        ctx.ellipse(0, 0, a * 1.045, b * 1.045, 0, offset, offset + Math.PI);
        ctx.stroke();
      }
      const spin = t * (i % 2 ? .83 : -.75) + i * .93;
      for (const point of beads) {
        if (point.orbit !== i) continue;
        const phase = point.angle + spin * (.83 + point.size * .3);
        const v = sin(phase);
        if ((v >= 0) !== front) continue;
        const k = 1 + point.scatter * (.18 + (1 - unfold) * 1.6);
        const x = k * a * cos(phase), y = k * b * v;
        const size = point.size * (front ? 1.25 : .83);
        if (size > 1.42) light(x, y, size * 6, .65);
        ctx.fillStyle = i === 4 ? '#a6e1f5' : size > .98 ? '#ffe3a6' : '#e5afa2bd';
        ctx.beginPath();
        ctx.arc(x, y, size, 0, TAU);
        ctx.fill();
      }
      const focus = spin * 1.5 + 1.88;
      if ((sin(focus) >= 0) === front) {
        const x = a*cos(focus), y = b*sin(focus);
        light(x, y, r*.14, .7);
        light(x, y, r*.11, .8, 2);
      }
      ctx.restore();
    }
  }

  function earth(radius, t, reveal) {
    const heading = -.81 + reveal * .52 + .46 * t;
    const pitch = .41 - .10*sin(t);
    const ch = cos(heading), sh = sin(heading), cp = cos(pitch), sp = sin(pitch);
    ctx.save();
    ctx.rotate(-.24);
    ctx.scale(radius, radius);
    ctx.fillStyle = tint(ctx.createRadialGradient(.48, -.65, 0, .21, -.37, 1.42), [
      [0,'#d78d71'], [.16,'#694965'], [.47,'#242443'], [.8,'#15172e'], [1,'#1d4559'],
    ]);
    ctx.beginPath();
    ctx.arc(0,0,1,0,TAU);
    ctx.fill();
    ctx.clip();
    // Project meridians through the same tilted camera as the land.
    ctx.lineWidth = .74 / radius;
    ctx.strokeStyle = '#dbdfef33';
    ctx.beginPath();
    for (let m = 0; m < 16; m++) {
      const lon = m * TAU / 16 - heading;
      const sx = sin(lon), sz = cos(lon);
      let draw = false;
      for (let j = 0; j <= 40; j++) {
        const lat = (j / 40 - .5) * Math.PI;
        const x = cos(lat) * sx, y = sin(lat), z = cos(lat) * sz;
        if (z*cp + y*sp <= 0) { draw = false; continue; }
        if (draw) ctx.lineTo(x, z*sp-y*cp);
        else ctx.moveTo(x, z*sp-y*cp);
        draw = true;
      }
    }
    for (let m = -3; m <= 4; m++) {
      const lat = m*TAU/20, y = sin(lat), z = cos(lat);
      const arc = Math.acos(Math.min(1, Math.max(-1, -y*sp/(z*cp))));
      if (!arc) continue;
      ctx.moveTo(z*sin(arc), z*sp*cos(arc)-y*cp);
      ctx.ellipse(0,-y*cp,z,z*sp,0,Math.PI/2-arc,Math.PI/2+arc);
    }
    ctx.stroke();
    // Batch the pinpoints into four translucent metallic inks.
    const colours = ['#8ac5d2bb','#b3d7d4eb','#f4b782','#ffe4a7'];
    const bins = colours.map(() => new Path2D());
    for (const [u,y,v] of dots) {
      const z = v*ch + u*sh;
      const depth = z*cp + y*sp;
      if (depth < .02) continue;
      const x = u*ch - v*sh, screenY = z*sp-y*cp;
      const bin = bins[(screenY - .45*x > .1 ? 0 : 2) + (depth < .67 ? 1 : 0)];
      bin.moveTo(x+.008,screenY);
      bin.arc(x,screenY,(.003+.005*depth)*reveal,0,TAU);
    }
    for (let j=0; j<bins.length; j++) {
      ctx.fillStyle = colours[j];
      ctx.fill(bins[j]);
    }
    const halo = tint(ctx.createLinearGradient(-.35, 1, .45, -.91), [
      [0,'#5ab9d6'], [.42,'#715680'], [.8,'#ffc582'], [1,'#fff4d3'],
    ]);
    ctx.strokeStyle = halo;
    for (const [weight,alpha] of [[.18,.06],[.09,.1],[.046,.18],[.016,.36],[.008,.85]]) {
      ctx.globalAlpha = alpha;
      ctx.beginPath();
      ctx.arc(0,0,1,0,TAU);
      ctx.lineWidth = weight;
      ctx.stroke();
    }
    ctx.restore();
  }

  // A ribbon of embers from the limb of the Earth to each opening plate, centre out.
  function firstLight(t, count, r, cy) {
    if (t < 1.27 || t > 2.6) return;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    for (let i = 0; i < count; i++) {
      const delta = i-(count-1)*.5;
      const progress = (t-1.27-.085*Math.abs(delta))/.86;
      if (progress < 0 || progress >= 1) continue;
      const reach = delta*w/count;
      const bend = reach*.9, high = -Math.min(r*1.24, h*.24);
      const startX = reach*.14, startY = -r*.67;
      const x = k => mix(mix(startX,bend,k),mix(bend,reach,k),k);
      const y = k => mix(mix(startY,high,k),mix(high,h*.48-cy,k),k);
      const v = ease(0,1,progress);
      const opacity = ease(0,.13,progress)*(1-ease(.67,1,progress));
      ctx.lineWidth = 1.2;
      for (let n = 0; n < 14; n++) {
        const k = v-n*.031;
        if (k < 0) break;
        ctx.strokeStyle = '#ffd293';
        ctx.globalAlpha = opacity*.84*(1-n/14);
        ctx.beginPath();
        ctx.moveTo(x(k),y(k)); ctx.lineTo(x(k-.03),y(k-.03));
        ctx.stroke();
      }
      light(x(v),y(v),r*.17,opacity);
      light(x(v),y(v),4,opacity);
    }
    ctx.restore();
  }

  return function draw(t, logo, count) {
    if (innerWidth !== w || innerHeight !== h) {
      w = Math.max(1,innerWidth); h = Math.max(1,innerHeight);
      scale = Math.min(devicePixelRatio || 1, 1.75, Math.sqrt(1800000 / (w*h)));
      canvas.width = Math.round(w*scale); canvas.height = Math.round(h*scale);
    }
    const u = Math.min(w*.68,h);
    const foyer = !!logo;
    const rise = ease(.04,1.03,t);
    const pull = foyer ? ease(1.23,2.17,t) : ease(1.33,2.57,t);
    const exit = foyer ? ease(2.00,2.32,t) : ease(3.80,4.48,t);
    const cx = foyer ? mix(w*.715, logo.x, pull) : w*.5;
    const cy = foyer ? mix(h*.46,logo.y,pull)-sin(Math.PI*pull)*u*.14 : h*mix(.5,count ? .247 : .365,pull);
    const full = u*(foyer ? .197 : .315);
    const radius = mix(foyer ? full : 17, full, rise);
    const r = mix(radius, foyer ? logo.radius : (count ? .16 : .25)*u, pull)*(1+.11*exit);
    const unfold = foyer ? 1-pull : ease(.13,1.33,t);
    ctx.setTransform(scale,0,0,scale,0,0);
    ctx.clearRect(0,0,w,h);
    ctx.save();
    ctx.globalAlpha = foyer ? 1-pull : rise;
    if (foyer) {
      ctx.fillStyle = tint(ctx.createLinearGradient(.26*w,0,.9*w,0), [
        [0,'#16152800'], [.35,'#19172cf5'], [1,'#111121'],
      ]);
      ctx.fillRect(0,0,w,h);
    }
    for (const [x,y,z] of stars) {
      const size = .55+z*1.1;
      if (foyer && x < .36) continue;
      ctx.fillStyle = z > .95 ? '#ffe9b9c2' : '#c6d9ff5c';
      ctx.fillRect(x*w + sin(t*.36+y*8)*z*33, y*h + cos(t*.62+x*13)*z*22, size, size);
    }
    ctx.restore();
    ctx.save();
    ctx.translate(cx,cy);
    const sun = .21 + t*.39, x = -r*cos(sun), y = -r*sin(sun);
    light(x,y,r*2.05,.65);
    armillary(r,t,false,unfold);
    earth(r,t,foyer ? 1 : rise);
    armillary(r,t,true,unfold);
    ctx.globalCompositeOperation = 'lighter';
    light(x,y,r*.51,.75);
    light(x,y,r*1.27,.57,r*.023);
    light(x,y,r*.18,1,r*.014);
    light(x,y,6);
    if (!foyer) firstLight(t,count,r,cy);
    ctx.restore();
    if (foyer) canvas.style.opacity = String(1-exit);
  };
}

// Real elapsed time, not a frame counter. Failure and backgrounding are both immediate exits.
export function project(canvas, count, logo, done) {
  const draw = theatre(canvas, count);
  const plates = canvas.parentElement.querySelectorAll('.opening-plate').length;
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  const controller = new AbortController(), opts = {signal:controller.signal};
  const duration = logo ? 2320 : 4480;
  const start = performance.now();
  let raf, end;
  function stop() {
    if (controller.signal.aborted) return;
    controller.abort();
    cancelAnimationFrame(raf);
    clearTimeout(end);
    done();
  }
  function frame() {
    const elapsed = performance.now() - start;
    if (elapsed >= duration || !canvas.isConnected || document.hidden ||
        media.matches || document.body.classList.contains('no-motion')) return stop();
    try {
      let target;
      if (logo) {
        if (!logo.isConnected) return stop();
        const box = logo.getBoundingClientRect();
        // mark.svg: the fingerprint's centre and inner rim in its 502 × 81 viewBox.
        target = {x:box.x+box.width*261/502,y:box.y+box.height/2,radius:box.width*19/502};
      }
      draw(elapsed/1000,target,plates);
      raf = requestAnimationFrame(frame);
    } catch { stop(); }
  }
  media.addEventListener('change',stop,opts);
  window.addEventListener('pagehide',stop,opts);
  document.addEventListener('visibilitychange',stop,opts);
  if (logo) {
    window.addEventListener('keydown',stop,opts);
    window.addEventListener('pointerdown',stop,opts);
    window.addEventListener('hashchange',stop,opts);
  }
  end = setTimeout(stop,duration+120);
  frame();
  return stop;
}

// Only a cold, unfragmented title visit. Artwork sits behind the live menu, never takes focus.
export function foyer() {
  // A visit to the menu cancels any aborted Studio navigation, including Continue.
  try { sessionStorage.removeItem('aiworld.launch.v1'); } catch { return; }
  if (location.hash || location.search || document.hidden ||
      performance.getEntriesByType('navigation')[0]?.type !== 'navigate' ||
      matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  try {
    if (sessionStorage.getItem('aiworld.title.v1') || localStorage.getItem('aiw.motion') === 'false') return;
    sessionStorage.setItem('aiworld.title.v1','1');
  } catch { return; }
  const observer = new MutationObserver(watch);
  const deadline = setTimeout(() => observer.disconnect(), 1200);
  function watch() {
    const logo = document.querySelector('.door .wordmark');
    if (!logo || !document.getElementById('entry')) return;
    observer.disconnect(); clearTimeout(deadline);
    if (location.hash || innerWidth < 900) return;
    const canvas = document.createElement('canvas');
    canvas.className = 'opening-foyer';
    canvas.setAttribute('aria-hidden','true');
    document.getElementById('main').before(canvas);
    try { project(canvas,180,logo,() => canvas.remove()); } catch { canvas.remove(); }
  }
  observer.observe(document.getElementById('page'),{childList:true,subtree:true});
  watch();
}
