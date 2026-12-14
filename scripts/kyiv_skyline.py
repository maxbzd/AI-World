"""Build the far LOD directly from the shipped 2019 city cells (stdlib only)."""
import gzip
import json
import math
from pathlib import Path
import struct

root = Path(__file__).resolve().parents[1] / 'viewer/data/kyiv2019'
index = json.loads((root / 'index.json').read_bytes())
packed = bytearray()
for cell in index['cells']:
    with gzip.open(root / (cell + '.bin')) as f:
        buildings = json.load(f)['b']
    for osm_id, kind, levels, dm, _, _, _, ring, *holes in buildings:
        points = list(zip(ring[::2], ring[1::2]))
        edges = [(x-u, y-v) for (x, y), (u, v) in zip(points, points[1:] + points[:1])]
        dx, dy = max(edges, key=lambda p: p[0]**2 + p[1]**2)
        yaw = math.atan2(dy, dx) % math.pi
        c, s = math.cos(yaw), math.sin(yaw)
        a = [x*c + y*s for x, y in points]
        b = [y*c - x*s for x, y in points]
        u, v = (max(a)+min(a))/20, (max(b)+min(b))/20
        x, z = round(u*c-v*s), round(u*s+v*c)
        w, d = max(2, round((max(a)-min(a))/10)), max(2, round((max(b)-min(b))/10))
        # A single oriented block per footprint, with reduced mass for courtyard buildings.
        h = dm / 10 or levels * 3.3
        if not h:
            if kind in ('industrial', 'warehouse', 'commercial', 'hangar'):
                h = 9
            elif w*d < 160 or kind in ('house', 'garage', 'shed'):
                h = 5
            else:
                h = 12 + osm_id % 13
        if holes:
            d = max(2, round(d * .75))
        packed.extend(struct.pack('<hhBBBB', x, z, min(255, w), min(255, d),
                                  min(255, max(2, round(h))), round(yaw*255/math.pi)))
assert len(packed) == index['counts']['buildings'] * 8
(root/'skyline.bin').write_bytes(gzip.compress(packed, mtime=0))
