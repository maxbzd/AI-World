"""Validate the packed databases without shapely or a WebGL installation."""

import gzip
import json
import struct
from pathlib import Path

atlas = Path(__file__).resolve().parents[2] / "viewer/data/atlas"
cities = {
    c["id"] for c in json.loads((atlas.parent / "cities.json").read_bytes())["cities"]
} - {"kyiv"}


def life(root):
    flow = json.loads(gzip.decompress((root / "life.bin").read_bytes()))

    def check_path(points):
        assert len(points) >= 4 and len(points) % 2 == 0
        assert all(isinstance(v, int) and -37000 < v < 8500 for v in points)
        assert len(set(zip(points[::2], points[1::2]))) >= 2

    assert len(flow["routes"]) > 150 and len(flow["walks"]) > 120
    for fast, one, raised, width, path in flow["routes"]:
        assert all(v in (0, 1) for v in (fast, one, raised)) and 6 <= width <= 60
        check_path(path)
    for path in flow["walks"]:
        check_path(path)
    assert any(row[2] for row in flow["routes"])
    for kind, x, z, radius, yaw in flow["spaces"]:
        assert kind in ("residential", "plaza", "park", "sport")
        assert 7 <= radius <= 25 and abs(yaw) <= 3.142
        assert abs(x + 1630) < 1970 and abs(z + 1170) < 1970
    print(
        "NYC routes, walks, sites",
        *(len(flow[key]) for key in ("routes", "walks", "spaces")),
        flush=True,
    )


def terrain(root):
    surface = gzip.decompress((root / "pavement.bin").read_bytes())
    x, z, side, scale, count = struct.unpack_from("<iiIII", surface)
    assert (side, scale) == ((4096, 1) if root.name == "newyork" else (2048, 2))
    assert len(surface) == 20 + count * 6 + side * side * 2
    assert (count > 0) == (root.name == "newyork")
    for tx, tz, r in struct.iter_unpack("<hhh", surface[20 : 20 + count * 6]):
        assert max(abs(tx - x), abs(tz - z)) < side * scale / 2 and 18 <= r <= 52
    assert (
        min(surface[20 + count * 6 :: 2]) < 100
        and max(surface[21 + count * 6 :: 2]) > 180
    )
    roads = gzip.decompress((root / "avenues.bin").read_bytes())
    _x, _z, n = struct.unpack_from("<iiI", roads)
    assert 0 < n <= 4096 and len(roads) == n * n + 12
    shore = json.loads(gzip.decompress((root / "shore.bin").read_bytes()))
    assert shore["surface"] and len(shore["surface"]) % 6 == 0
    assert len(shore["decks"]) % 6 == 0
    assert all(len(r) >= 6 and len(r) % 2 == 0 for r in shore["banks"] + shore["piers"])
    if root.name == "newyork":
        assert len(shore["piers"]) > 500 and shore["decks"]
        assert shore["trees"] and len(shore["trees"]) % 2 == 0
        assert all(len(r) >= 4 and len(r) % 2 == 0 for r in shore["walks"])


def survey(root, idx):
    raw = gzip.decompress((root / "buildings3d.bin").read_bytes())
    magic, ns = struct.unpack_from("<4sI", raw)
    assert magic == b"NYC1" and 0 < ns < 256
    seen = set()
    pos = 8
    models = 0
    for _ in range(ns):
        x, z, n, m = struct.unpack_from("<hhII", raw, pos)
        pos += 12
        for i in struct.unpack_from(f"<{n}I", raw, pos):
            assert i < idx["contextStart"] and i not in seen
            seen.add(i)
        pos += 4 * n
        for _ in range(m):
            u, v, h, nv, nf = struct.unpack_from("<hhHHH", raw, pos)
            assert (x, z) == (u // 1250, v // 1250) and 0 < h < 32768
            assert 3 <= nv < 32768 and 0 < nf < 32768
            pos += 10 + 6 * nv
            assert max(struct.unpack_from(f"<{nf * 3}H", raw, pos)) < nv
            pos += 6 * nf
        models += m
    assert pos == len(raw) and models > 4000 and len(seen) > 4000
    print("NYC LOD2", models, "models", len(seen), "proxies", ns, "sectors", flush=True)


def coverage(root, idx, rows):
    raw = gzip.decompress((root / "coverage.bin").read_bytes())
    end = 4 + struct.unpack_from("<I", raw)[0]
    offsets = json.loads(raw[4:end])
    mask = raw[end:]
    assert offsets.keys() == rows.keys()
    based = bytearray(idx["baseCount"])
    cursor = 0
    for key, (start, byte) in offsets.items():
        n = rows[key]
        assert cursor == byte
        cursor += (n + 7) // 8
        marks = int.from_bytes(mask[byte:cursor], "little")
        assert marks.bit_length() <= n
        last = start + marks.bit_count()
        assert 0 <= start <= last <= len(based) and not any(based[start:last])
        based[start:last] = b"\x01" * (last - start)
    assert cursor == len(mask) and all(based)
    print("NYC coverage", len(offsets), sum(rows.values()), len(based), flush=True)


terrain(atlas.parent / "kyiv2019")
for city in sorted(cities):
    root = atlas / city
    terrain(root)
    idx = json.loads((root / "index.json").read_bytes())
    assert idx["districts"] and idx["border"]
    assert (root / "relief.bin").stat().st_size == (
        2 * idx["half"] // idx["step"] + 1
    ) ** 2
    assert (
        len(gzip.decompress((root / "skyline.bin").read_bytes())) == 8 * idx["proxies"]
    )
    assert len(gzip.decompress((root / "lights.bin").read_bytes())) % 5 == 0
    assert (
        len(json.loads(gzip.decompress((root / "places.bin").read_bytes())))
        == idx["addresses"] + idx["streets"]
    )
    keys = set()
    rows = {}
    count = sections = 0
    for f in root.glob("g*.bin"):
        group = json.loads(gzip.decompress(f.read_bytes()))
        for key, cell in group.items():
            i, j = map(int, key.split("_"))
            assert f.name == f"g{i // 4}_{j // 4}.bin" and key not in keys
            keys.add(key)
            assert all(k in cell for k in ("b", "a", "r", "t"))
            count += len(cell["b"])
            parts = sum(row[1] == "tower_section" for row in cell["b"])
            sections += parts
            rows[key] = len(cell["b"]) - parts
    assert sorted(keys) == sorted(idx["cells"])
    assert count - sections == idx["counts"]["buildings"]
    if city == "newyork":
        coverage(root, idx, rows)
        survey(root, idx)
        life(root)
        assert idx["contextStart"] - idx["baseCount"] == sections
        assert all(
            0 <= int(k) < idx["proxies"] and v > 255 for k, v in idx["high"].items()
        )
    print(city, count - sections, len(keys), flush=True)
