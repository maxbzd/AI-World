import { lanes, directionFor } from './streetscape.js';

// Opposite approaches share a phase. Allow time for a bus to leave the box.
export function phaseGroup(node, u, v) {
  const axis = node.arms[0];
  return Math.abs(axis.u * u + axis.v * v) > 0.707 ? 0 : 1;
}
export function aspect(t, group) {
  const local = (t + group * 19) % 38;
  return local < 13 ? 'green' : local < 15 ? 'amber' : 'red';
}

// Join directed lane centrelines once, using shared map nodes. Match continuations
// one to one so that two independent queues never feed the same lane.
export function traffic(network, height) {
  const outgoing = new Map(),
    links = [],
    routes = [];
  for (const s of network.segments) {
    s.tracks = new Map();
    for (const lane of lanes(s.w, s.one).centres) {
      const dir = directionFor(s.one, lane, network.left);
      const a = dir === 1 ? s.a : s.b,
        b = dir === 1 ? s.b : s.a;
      const u = dir * s.u,
        v = dir * s.v,
        shift = s.w * lane * dir;
      const link = { s, dir, a, b, u, v, shift, len: s.len };
      s.tracks.set(lane, link);
      links.push(link);
      if (!outgoing.has(a)) outgoing.set(a, []);
      outgoing.get(a).push(link);
    }
  }
  const matches = [];
  for (const p of links)
    for (const q of outgoing.get(p.b) || []) {
      const dot = p.u * q.u + p.v * q.v;
      if (dot < 0.89 || p.s.highway !== q.s.highway || Math.abs(p.shift - q.shift) > 2.1) continue;
      matches.push({
        p,
        q,
        cost: Math.abs(p.shift - q.shift) + (1 - dot) * 16 + (p.s.name === q.s.name ? 0 : 2),
      });
    }
  matches.sort((a, b) => a.cost - b.cost);
  for (const { p, q } of matches)
    if (!p.next && !q.prev) {
      p.next = q;
      q.prev = p;
    }
  function chain(first) {
    if (first.route) return;
    const route = { parts: [], len: 0, stops: [], platforms: [], cars: [] };
    for (let p = first; p && !p.route; p = p.next) {
      p.route = route;
      p.start = route.len;
      route.parts.push(p);
      route.len += p.len;
      if (p.b.clearance && p.next) {
        route.stops.push({
          at: route.len - p.b.clearance - 4.65,
          group: phaseGroup(p.b, p.u, p.v),
          junction: route.len,
        });
      }
    }
    routes.push(route);
  }
  for (const p of links) if (!p.prev) chain(p);
  for (const p of links) chain(p);
  function spawn(s, lane, d, bus) {
    const p = s.tracks.get(lane),
      route = p.route;
    const at = p.start + (p.dir === 1 ? d : s.len - d);
    const x = s.a.x + s.u * d - s.v * lane * s.w,
      z = s.a.z + s.v * d + s.u * lane * s.w;
    const car = {
      route,
      at,
      x,
      z,
      y: height(x, z),
      u: p.u,
      v: p.v,
      bus,
      passengers: bus ? 7 + Math.floor(at % 19) : 0,
      dwell: 0,
      visits: 0,
      half: bus ? 4.71 : 2.24,
      speed: 0,
      maxSpeed: bus ? 6.5 : 7.65 + Math.abs(lane),
      cos: 1,
      sin: 0,
      dx: 0,
      dy: 0,
      dz: 0,
    };
    route.cars.push(car);
    return car;
  }
  function position(car) {
    const { parts } = car.route;
    let i = 0;
    while (i + 1 < parts.length && parts[i + 1].start <= car.at) i++;
    const p = parts[i],
      d = car.at - p.start;
    // Interpolate the two offset lines over a short bend instead of
    // snapping the vehicle body when the centreline changes heading.
    let x = p.a.x + p.u * d - p.v * p.shift,
      z = p.a.z + p.v * d + p.u * p.shift;
    let u = p.u,
      v = p.v;
    const q = d < p.len * 0.5 ? p.prev : p.next;
    if (q) {
      const span = Math.min(4, p.len / 2, q.len / 2),
        toStart = q === p.prev;
      const offset = toStart ? d : d - p.len;
      if (Math.abs(offset) < span) {
        const k = (1 - Math.abs(offset) / span) * 0.5,
          n = toStart ? p.a : p.b;
        x += (n.x + offset * q.u - q.v * q.shift - x) * k;
        z += (n.z + offset * q.v + q.u * q.shift - z) * k;
        u += k * (q.u - u);
        v += k * (q.v - v);
      }
    }
    const length = Math.hypot(u, v);
    car.cos = (u * car.u + v * car.v) / length;
    car.sin = (u * car.v - v * car.u) / length;
    car.dx = x - car.x;
    car.dz = z - car.z;
    car.dy = height(x, z) - car.y;
  }
  // Only curbside sections with enough room for a complete vehicle and its
  // deceleration zone are eligible. Platforms share the same lane coordinates
  // as the signal and queue simulation.
  function platforms(space) {
    const all = [];
    for (const route of routes) {
      if (!route.cars.some((c) => c.bus)) continue;
      for (const p of route.parts) {
        const s = p.s,
          side = network.left ? -1 : 1;
        const start = (p.a.clearance || 0) + 12,
          end = p.len - (p.b.clearance || 0) - 12;
        if (end - start < 6 || p.shift * side < s.w * 0.21 || s.highway) continue;
        const along = (start + end) * 0.5;
        const off = (s.w * 0.5 + 1.28) * side;
        const x = p.a.x + along * p.u - off * p.v,
          z = p.a.z + along * p.v + off * p.u;
        if (!space(x, z) || all.some((b) => Math.hypot(x - b.x, z - b.z) < 52)) continue;
        const stop = {
          x,
          z,
          u: p.u,
          v: p.v,
          at: p.start + along,
          queue: 4,
          side,
          name: s.name || 'Остановка',
        };
        route.platforms.push(stop);
        all.push(stop);
      }
    }
    return all;
  }
  let passed = 0,
    boarded = 0,
    dropped = 0;
  function boarding(c, dt) {
    if (c.dwell > 0) {
      c.dwell = Math.max(0, c.dwell - dt);
      return 0;
    }
    if (c.served && Math.abs(c.at - c.served.at) > 7) c.served = null;
    for (const stop of c.route.platforms) {
      if (c.served === stop || stop.at < c.at - 0.0001) continue;
      const gap = stop.at - c.at;
      if (gap > 0.02) return gap;
      const out = Math.min(c.passengers, 1 + ((c.visits * 3 + Math.floor(stop.at)) % 6));
      const add = Math.min(46 - c.passengers + out, stop.queue);
      stop.queue -= add;
      c.passengers += add - out;
      c.visits++;
      boarded += add;
      dropped += out;
      c.served = stop;
      c.dwell = 2.5 + 0.35 * (out + add);
      return 0;
    }
    return Infinity;
  }
  function step(t, dt, stats) {
    let waiting = 0;
    for (const r of routes) {
      if (!r.cars.length || r.len < 24) continue;
      for (const stop of r.platforms) {
        if (Math.floor(t / 5) > Math.floor((t - dt) / 5)) stop.queue = Math.min(10, stop.queue + 1);
      }
      r.cars.sort((a, b) => a.at - b.at);
      for (let i = 0; i < r.cars.length; i++) {
        const c = r.cars[i],
          front = r.cars[(i + 1) % r.cars.length];
        let room = front.at - c.at + (i === r.cars.length - 1 ? r.len : 0) - front.half - c.half - 1.45;
        for (const stop of r.stops) {
          const gap = stop.at - c.at - c.half;
          if (gap < -0.001 || gap > room) continue;
          const light = aspect(t, stop.group);
          if (light === 'red' || (light === 'amber' && gap >= (c.speed * c.speed) / 7)) room = gap;
        }
        if (c.bus) room = Math.min(room, boarding(c, dt));
        c.travel = Math.min(
          Math.max(0, room),
          dt * Math.min(c.speed + 2.45 * dt, c.maxSpeed, Math.sqrt(6.6 * Math.max(0, room))),
        );
      }
      for (const c of r.cars) {
        if (dt > 0) c.speed = c.travel / dt;
        if (c.speed < 0.1) waiting++;
        for (const stop of r.stops) if (c.at < stop.junction && c.at + c.travel >= stop.junction) passed++;
        c.at = (c.at + c.travel) % r.len;
        position(c);
      }
    }
    stats.crossings = passed;
    stats.boarded = boarded;
    stats.dropped = dropped;
    stats.waiting = waiting;
    stats.seconds = t;
  }
  return { spawn, step, routes, platforms };
}
