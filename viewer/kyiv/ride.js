import * as T from '../vendor/three.module.min.js';
export function rideCamera(detail, origin, skip) {
  const cars = (detail?.userData.routes || []).flatMap((r) => (r.len >= 26 ? r.cars : []));
  if (!cars.length) return;
  function score(c) {
    const d = Math.hypot(c.x + c.dx - origin.x, c.z + c.dz - origin.z);
    return (
      (c.bus ? 260 : 0) +
      (c.bus && c.route.platforms.length ? 300 : 0) +
      Math.min(c.route.len - c.at, 125) -
      d
    );
  }
  cars.sort((a, b) => score(b) - score(a));
  const car = cars[(cars.indexOf(skip) + 1) % cars.length],
    route = car.route;
  let last = car.at;
  const eye = new T.Vector3(),
    target = new T.Vector3();
  let start = true;
  return {
    car,
    detail,
    update(camera, dt) {
      const { x, y, z, dx, dy, dz, u, v, cos, sin, bus, at } = car;
      if (at < last) return null;
      last = at;
      const a = u * cos + v * sin,
        b = -u * sin + v * cos;
      const pos = new T.Vector3(x + dx, y + dy, z + dz),
        dist = bus ? 19 : 12;
      const k = start ? 1 : 1 - Math.exp(-dt * 8);
      eye.lerp(pos.clone().add(new T.Vector3(-a * dist + b * 2.1, dist * 0.58, -b * dist - a * 2.1)), k);
      target.lerp(pos.add(new T.Vector3(a * 1.8, 1.43, b * 1.8)), k);
      start = false;
      camera.position.copy(eye);
      camera.lookAt(target);
      const segment = route.parts.find((p) => p.start + p.len > at);
      const next = route.platforms.find((s) => s.at >= at && car.served !== s);
      const distance = next ? Math.round(next.at - at) : null;
      const name = segment?.s.name || 'Улица';
      const speed = Math.round(car.speed * 3.6);
      const status =
        (bus ? 'Автобус · ' + car.passengers + ' пасс.' : 'Автомобиль') +
        ' · ' +
        speed +
        ' км/ч' +
        (bus ? (car.dwell > 0 ? ' · Посадка' : next ? ' · До остановки ' + distance + ' м' : '') : '');
      return { name, bus, distance, speed, status, dwell: car.dwell, passengers: car.passengers };
    },
  };
}
