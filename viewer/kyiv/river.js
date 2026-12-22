// Shared alignment for the bridge meshes, traffic lanes, train and promenade.
export const crossings = [
  [-1411, -991, -0.809, 486, 84, 0xb59b7d],
  [-910, -1132, -1.176, 448, 102, 0x668ca5],
];
export function bridgeLane(bridge, offset, height, lower = 0) {
  const [x, z, a, span, peak] = bridge,
    c = Math.cos(a),
    s = Math.sin(a),
    end = span * 1.04;
  function pt(u, y) {
    return [x + c * u + s * offset, y, z - s * u + c * offset];
  }
  function toe(side) {
    const d = peak === 84 ? (side === 1 ? 282 : 300) : 380;
    const v = side * (end + d);
    return pt(v, Math.min(39.22, height(x + c * v, z - s * v)) + 0.13 - (lower > 1 ? lower : 0));
  }
  return [toe(-1), pt(-end, 42.35 - lower), pt(end, 42.35 - lower), toe(1)];
}
