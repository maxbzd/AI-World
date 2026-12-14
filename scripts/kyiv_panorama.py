"""Bake terrain masks and street lights from the same cells as the street renderer."""
import gzip
import json
import math
import struct
from pathlib import Path

from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[1] / 'viewer/data/kyiv2019'
index = json.loads((root / 'index.json').read_bytes())
side = 4096
scale = side / (2 * index['half'])
ground = Image.new('L', (side, side), 72)
roofs = Image.new('L', ground.size)
streets = Image.new('L', ground.size)
land, roof, road = map(ImageDraw.Draw, (ground, roofs, streets))
colors = dict(water=255, wood=123, park=102, sport=87, residential=45, industrial=15,
              parking=22, plaza=30, sand=3)
levels = dict(motorway=245, trunk=245, primary=231, secondary=205, tertiary=175,
              unclassified=135, residential=110, living_street=90, service=52,
              rail=40, pedestrian=70, tram=42)
lights = bytearray()
roads = []
skyline = gzip.decompress((root / 'skyline.bin').read_bytes())
pos = 0


def pixels(ring):
    return [round(v * scale / 10 + side / 2 - .5) for v in ring]


for cell in index['cells']:
    with gzip.open(root / (cell + '.bin')) as f:
        data = json.load(f)
    for kind, ring, *holes in data['a']:
        land.polygon(pixels(ring), colors[kind])
        for hole in holes:
            land.polygon(pixels(hole), 104 if kind == 'water' else 66)
    for building in data['b']:
        h = skyline[pos + 6]
        pos += 8
        roof.polygon(pixels(building[7]), min(255, h * 3))
        for hole in building[8:]:
            for ring in hole:
                roof.polygon(pixels(ring), 0)
    for kind, width, bridge, _, ring, *_ in data['r']:
        strength = levels.get(kind, 0)
        if bridge:
            strength = max(150, strength)
        if strength:
            roads.append((strength, width, bridge, ring))

assert pos == len(skyline)
for strength, width, bridge, ring in sorted(roads, key=lambda row: row[0]):
    road.line(pixels(ring), 255 if bridge else strength, max(1, round(width * scale * .13)))
    if strength < 85:
        continue
    # Walk at a constant spacing, even around bends. Fragments end at cell edges.
    spacing = 38 if bridge else 52 if strength >= 170 else 93
    offset = spacing / 2
    for x, y, u, v in zip(ring[::2], ring[1::2], ring[2::2], ring[3::2]):
        length = math.hypot(x-u, y-v) / 10
        while offset < length:
            t = offset / length
            lights.extend(struct.pack('<hhB', round((x+t*(u-x))/10), round((y+t*(v-y))/10),
                                      255 if bridge else strength))
            offset += spacing
        offset -= length

Image.merge('RGB', (ground, roofs, streets)).save(root / 'panorama.png')
(root / 'lights.bin').write_bytes(gzip.compress(lights, mtime=0))
print('street lights', len(lights)//5)
