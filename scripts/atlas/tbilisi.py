"""Supplement an unmodified 2019 Tbilisi atlas with non-overlapping OSM ways.

Pass the 2025-01-01 Geofabrik Georgia extract on stdin. Only exterior
outlines of closed ways are considered, no address or business changes.
"""

import gzip
import json
import math
import re
import sys
from pathlib import Path

import osmium
import shapely as sh
from PIL import Image, ImageDraw
from proxies import add_proxy, save_overview


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def ring(seq):
    return list(zip(seq[::2], seq[1::2]))


def exclude(cell):
    for row in cell["b"]:
        yield sh.Polygon(ring(row[7]))
    for kind, points, *holes in cell["a"]:
        if (
            kind in ("water", "sport", "plaza", "wood", "park", "parking", "sand")
            and len(points) >= 6
        ):
            yield sh.Polygon(ring(points), [ring(h) for h in holes if len(h) >= 6])
    for kind, width, bridge, name, points, *flags in cell["r"]:
        if len(points) >= 4:
            yield sh.LineString(ring(points)).buffer(max(5, width * 0.5), quad_segs=2)


def number(text, maximum):
    match = re.match(r"^(\d+(?:[.,]\d+)?)", text or "")
    return min(maximum, float(match[1].replace(",", "."))) if match else 0


class Ways(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.rows = []

    def way(self, w):
        kind = w.tags.get("building")
        if (
            not kind
            or kind
            in (
                "no",
                "roof",
                "construction",
                "ruins",
                "shed",
                "garage",
                "garages",
                "carport",
            )
            or not w.is_closed()
        ):
            return
        if not w.nodes[0].location.valid() or not (
            44.56 < w.nodes[0].lon < 45.05 and 41.54 < w.nodes[0].lat < 41.89
        ):
            return
        if not all(n.location.valid() for n in w.nodes):
            return
        self.rows.append(
            [
                2 * w.id,
                kind,
                w.tags.get("building:levels"),
                w.tags.get("height"),
                w.tags.get("roof:shape", ""),
                [(n.lon, n.lat) for n in w.nodes][:-1],
            ]
        )


def supplement(root, rows):
    idx = json.loads((root / "index.json").read_bytes())
    if idx.get("infill") or idx["counts"]["buildings"] != 18287:
        raise ValueError("Start from the base 2019 Tbilisi atlas")
    groups = {
        p: json.loads(gzip.decompress(p.read_bytes()))
        for p in sorted(root.glob("g*.bin"))
    }
    cells = {key: cell for chunk in groups.values() for key, cell in chunk.items()}
    ids = {b[0] for c in cells.values() for b in c["b"]}
    blocked = sh.STRtree(
        [g if g.is_valid else g.buffer(0) for c in cells.values() for g in exclude(c)]
    )
    border = sh.union_all(
        [
            sh.Polygon([(10 * x, 10 * z) for x, z in ring(path)])
            for path in idx["border"]
        ]
    )
    sh.prepare(border)
    lat, lon = idx["origin"]
    kx, kz = idx["k"]
    size = 10 * idx["size"]
    candidates = []
    for osm, kind, levels, height, shape, coords in rows:
        if osm in ids or len(coords) < 3:
            continue
        poly = sh.Polygon(
            [
                (round((x - lon) * kx * 10), round((lat - y) * kz * 10))
                for x, y in coords
            ]
        )
        if (
            not poly.is_valid
            or not 2600 < poly.area < 1900000
            or not border.contains(poly)
        ):
            continue
        # Treat point contacts and party walls separately from overlaps.
        if any(
            not poly.touches(blocked.geometries[i])
            for i in blocked.query(poly, predicate="intersects")
        ):
            continue
        i, j = math.floor(poly.centroid.x / size), math.floor(poly.centroid.y / size)
        key = f"{i}_{j}"
        if key not in cells:
            continue
        floor = round(number(levels, 70))
        dm = round(10 * number(height, 250))
        points = [round(t) for xy in poly.exterior.coords[:-1] for t in xy]
        candidates.append((poly, key, [osm, kind, floor, dm, "", shape, "", points]))
    candidates.sort(key=lambda a: (-a[0].area, a[2][0]))
    adjacent = sh.STRtree([r[0] for r in candidates])
    taken = set()
    packed = bytearray(gzip.decompress((root / "skyline.bin").read_bytes()))
    cover, roofs, streets = Image.open(root / "panorama.png").split()
    painter = ImageDraw.Draw(roofs)
    factor = cover.width / (idx["half"] * 20)

    def pixels(points):
        return [round(v * factor + cover.width / 2 - 0.5) for v in points]

    for n, (poly, key, row) in enumerate(candidates):
        if any(
            i in taken and not poly.touches(candidates[i][0])
            for i in adjacent.query(poly, predicate="intersects")
        ):
            continue
        taken.add(n)
        cells[key]["b"].append(row)
        idx["counts"]["knownHeights"] += int(bool(row[2] or row[3]))
        add_proxy(row, painter, pixels, packed, idx["unit"])
    if not taken:
        raise ValueError("No suitable outlines")
    idx["infill"] = {"date": "2025-01-01", "buildings": len(taken)}
    idx["counts"]["buildings"] += len(taken)
    idx["proxies"] = len(packed) // 8
    for path, chunk in groups.items():
        raw = encode(chunk)
        if raw != gzip.decompress(path.read_bytes()):
            path.write_bytes(gzip.compress(raw, compresslevel=5, mtime=0))
    (root / "skyline.bin").write_bytes(gzip.compress(packed, compresslevel=5, mtime=0))
    Image.merge("RGB", (cover, roofs, streets)).save(root / "panorama.png")
    save_overview(root, cover, roofs, streets)
    (root / "index.json").write_bytes(encode(idx))
    print(idx["infill"], idx["counts"], idx["proxies"])


if __name__ == "__main__":
    data = sys.stdin.buffer.read()
    ways = Ways()
    ways.apply_buffer(data, "pbf", locations=True)
    supplement(
        Path(__file__).resolve().parents[2] / "viewer/data/atlas/tbilisi", ways.rows
    )
