"""Relate building rows in streamed OSM cells to the flat panorama records."""

import gzip
import json
import math
import struct
from collections import defaultdict
from pathlib import Path


def record(row, unit):
    osm_id, kind, floors, dm, _, _, _, ring, *holes = row
    pts = list(zip(ring[::2], ring[1::2]))
    dx, dz = max(
        ((x - u, z - v) for (x, z), (u, v) in zip(pts, pts[1:] + pts[:1])),
        key=lambda p: p[0] ** 2 + p[1] ** 2,
    )
    yaw = math.atan2(dz, dx) % math.pi
    c, s = math.cos(yaw), math.sin(yaw)
    a = [x * c + z * s for x, z in pts]
    b = [z * c - x * s for x, z in pts]
    u, v = (max(a) + min(a)) / 20, (max(b) + min(b)) / 20
    x, z = round((u * c - v * s) / unit), round((u * s + v * c) / unit)
    w, d = (
        max(2, round((max(a) - min(a)) / 10)),
        max(2, round((max(b) - min(b)) / 10)),
    )
    h = dm / 10 or floors * 3.3
    if not h:
        h = (
            8
            if w * d < 200 or kind in ("house", "garage", "shed")
            else 11 + osm_id % 11
        )
    if holes:
        d = max(2, round(d * 0.75))
    if max(w, d) < 10 and h < 9:
        return b""
    return struct.pack(
        "<hhBBBB",
        x,
        z,
        min(255, w),
        min(255, d),
        min(255, max(2, round(h))),
        round(yaw * 255 / math.pi),
    )


def build(root):
    idx = json.loads((root / "index.json").read_bytes())
    groups = defaultdict(list)
    for key in idx["cells"]:
        i, j = map(int, key.split("_"))
        groups[i // 4, j // 4].append(key)
    skyline = gzip.decompress((root / "skyline.bin").read_bytes())[
        : idx["baseCount"] * 8
    ]
    visited = bytearray(idx["baseCount"])
    count = 0
    bits = bytearray()
    offsets = {}
    seen = 0
    for (gx, gz), keys in groups.items():
        with gzip.open(root / f"g{gx}_{gz}.bin") as source:
            cells = json.load(source)
        for key in keys:
            # coast.py adds water cells and reorders keys. Match the entire
            # contiguous sequence, never rely on dictionary traversal order.
            records = bytearray()
            offsets[key] = [0, len(bits)]
            mark = 0
            rows = [row for row in cells[key]["b"] if row[1] != "tower_section"]
            for j, row in enumerate(rows):
                data = record(row, idx["unit"])
                if data:
                    records.extend(data)
                    mark |= 1 << (j % 8)
                    count += 1
                if j % 8 == 7 or j == len(rows) - 1:
                    bits.append(mark)
                    mark = 0
            seen += len(rows)
            if records:
                pos = skyline.find(records)
                while pos >= 0 and (pos % 8 or visited[pos // 8]):
                    pos = skyline.find(records, pos + 1)
                assert pos >= 0, key
                start = pos // 8
                end = start + len(records) // 8
                assert not any(visited[start:end]), key
                visited[start:end] = bytes([1]) * (end - start)
                offsets[key][0] = start
    assert all(visited)
    assert count == idx["baseCount"], (count, idx["baseCount"])
    assert seen == idx["counts"]["buildings"]
    head = json.dumps(offsets, separators=(",", ":")).encode()
    raw = struct.pack("<I", len(head)) + head + bits
    dest = root / "coverage.bin"
    dest.write_bytes(gzip.compress(raw, mtime=0))
    print(len(offsets), seen, count, dest.stat().st_size)


if __name__ == "__main__":
    build(Path(__file__).resolve().parents[2] / "viewer/data/atlas/newyork")
