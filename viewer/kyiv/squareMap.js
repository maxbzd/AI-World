import { isKyiv } from './cities.js';
// Local metres. The column is the origin and +Z points along the square towards the gate.
export const angle = -2.26,
  level = 66;
const c = Math.cos(angle),
  s = Math.sin(angle);
export function world(u, v) {
  return [-325.3 + c * u + s * v, -5282.9 - s * u + c * v];
}
function local(x, z) {
  x += 325.3;
  z += 5282.9;
  return [c * x - s * z, s * x + c * z];
}
export function byClock(x, z) {
  if (!isKyiv) return false;
  const [u, v] = local(x, z);
  return Math.hypot(u + 80, v + 22) < 12;
}
export function khreshchatyk(x, z) {
  if (!isKyiv) return false;
  const [u, v] = local(x, z);
  return Math.abs(u) < 100 && Math.abs(v - 112 - u * 0.029) < 14;
}
export function onSquare(x, z) {
  if (!isKyiv) return false;
  const [u, v] = local(x, z);
  return (v > -93 && v < 97 && Math.abs(u) < 57) || (v > 126 && v < 283 && u > -31 && u < 43);
}
// The 40 m DEM contains roof heights. Restore the flat plaza and the slope behind Globus.
export function squareHeight(x, z, original) {
  if (x < -735 || x > 5 || z < -5660 || z > -4970) return original;
  const [u, v] = local(x, z);
  const blend = Math.min(
    1,
    Math.max(0, (143 - Math.abs(u)) / 53),
    Math.max(0, (v + 235) / 42),
    Math.max(0, (385 - v) / 93),
  );
  if (!blend) return original;
  const rise = Math.min(21, Math.max(0, (-v - 48) * 0.24));
  const hill = Math.max(0, Math.min(1, (-u - 54) / 40)) * Math.max(0, Math.min(1, (45 - v) / 58)) * 11;
  const target = level + Math.max(hill, rise);
  return original + (target - original) * blend;
}
export function squarePaint(g, winter) {
  g.save();
  g.translate(-325.3, -5282.9);
  g.rotate(-angle);
  g.setLineDash([]);
  g.lineCap = 'butt';
  const rect = (x, z, w, d, col) => {
    g.fillStyle = col;
    g.fillRect(x, z, w, d);
  };
  rect(-54, -44, 104, 141, winter ? '#dae1e6' : '#b09c8d');
  rect(-32, 126, 77, 158, winter ? '#dae1e6' : '#b9a392');
  rect(-43, -97, 85, 53, winter ? '#d2dee2' : '#739048');
  rect(-101, -52, 46, 71, winter ? '#f4f8ff' : '#759747');
  rect(-55, -85, 11, 177, '#90867c');
  for (let z = -80; z < 91; z += 2) rect(-54, z, 9, 0.21, '#786f68');
  g.rotate(0.029);
  rect(-109, 99, 218, 27, '#494a50');
  for (let i = -3; i <= 3; i++)
    if (i) for (let k = -109; k < 109; k += 6) rect(k, 112.6 + i * 3.14, 3.6, 0.19, '#d5d0c0');
  for (let i of [-1, 1]) {
    rect(-109, 112.54 + i * 0.22, 218, 0.16, '#e9dec5');
    rect(-109, 112.54 + i * 13, 218, 0.4, '#d3c3a4');
  }
  // Keep the turning lane into the street by the Trade Unions Building open.
  rect(-39.4, 113, 12, 20, '#494a50');
  g.restore();
}
