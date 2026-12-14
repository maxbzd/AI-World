"""Validate every compressed cell and the address and terrain indices offline."""
import json
import gzip
import struct
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "viewer/data/kyiv2019"
index = json.loads((root / 'index.json').read_bytes())
assert len(index['districts']) == 10
assert len(index['cells']) == len(set(index['cells']))
assert len((root / 'relief.bin').read_bytes()) == (index['half']//20+1)**2
assert (root / 'overview.png').read_bytes()[:8] == b'\x89PNG\r\n\x1a\n'


# The overview material consumes three independent 8-bit channels, not sRGB.
png = (root / 'panorama.png').read_bytes()
assert png[:8] == b'\x89PNG\r\n\x1a\n'
assert struct.unpack('>IIBB', png[16:26]) == (4096, 4096, 8, 2)
lights = gzip.decompress((root / 'lights.bin').read_bytes())
assert len(lights) > 0 and len(lights) % 5 == 0
for x, z, intensity in struct.iter_unpack('<hhB', lights):
    assert abs(x) <= index['half'] and abs(z) <= index['half'] and intensity > 0


def read(name):
    with gzip.open(root / (name + '.bin')) as f:
        return json.load(f)


assert len(read('places')) == index['addresses'] + index['streets']
assert {p.stem for p in root.glob('*_*.bin')} == set(index['cells'])
size = index['size']*10
n = trees = paths = 0
for key in index['cells']:
    data = read(key)
    i,j = map(int,key.split('_'))
    assert len(data['t']) % 2 == 0
    trees += len(data['t'])//2
    for row in data['b']:
        assert len(row[7]) >= 6 and len(row[7]) % 2 == 0, (key,row[0])
        n += 1
    for row in data['r']:
        assert len(row[4]) >= 4 and len(row[4]) % 2 == 0 and row[1] > 0, (key,row[:4])
        paths += 1
    for ring in [r[4] for r in data['r']] + [p for a in data['a'] for p in a[1:]]:
        assert len(ring)%2==0 and len(ring)>=4
        assert all(i*size<=x<=(i+1)*size for x in ring[::2]), key
        assert all(j*size<=z<=(j+1)*size for z in ring[1::2]), key
assert n==index['counts']['buildings'] and trees==index['counts']['trees']
skyline = gzip.decompress((root/'skyline.bin').read_bytes())
assert len(skyline) == n * 8
for x, z, w, d, h, yaw in struct.iter_unpack('<hhBBBB', skyline):
    assert abs(x) < index['half'] and abs(z) < index['half']
    assert min(w, d, h) >= 2
print(f"OK: {len(index['cells'])} cells, {n} footprints, {paths} path fragments, {trees} trees")
