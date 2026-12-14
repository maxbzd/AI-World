"""Bake metre-scale paving and planting coverage in map coordinates, independent of lighting."""

import csv
import gzip
import itertools
import json
import math
import random
import struct
import sys
from collections import defaultdict
from pathlib import Path

import cairocffi as cairo
import numpy as np
from avenues import CENTRES

# The waterfront has a tighter camera than the rest of the atlas.
CENTERS = {**CENTRES, "newyork": (-1630, -1170)}
FILL = {
    "residential": 151,
    "industrial": 142,
    "parking": 112,
    "park": 165,
    "wood": 133,
    "sand": 203,
    "sport": 164,
    "plaza": 183,
}
GREEN = {"park": 224, "wood": 255, "sport": 104}
PATHS = {"path", "footway", "steps", "cycleway", "pedestrian"}
FAST = {"trunk", "motorway"}


def local_cells(root, cx, cz, half):
    kyiv = root.name == "kyiv2019"
    pitch = 640 if kyiv else 2560
    for f in sorted(root.glob("*_*.bin" if kyiv else "g*_*.bin")):
        x, z = map(int, f.stem.removeprefix("g").split("_"))
        if (
            max(abs((x + 0.5) * pitch - cx), abs((z + 0.5) * pitch - cz))
            > half + pitch / 2 + 100
        ):
            continue
        with gzip.open(f) as src:
            group = json.load(src)
        for key, cell in [(f.stem, group)] if kyiv else group.items():
            i, j = map(int, key.split("_"))
            if max(abs(i * 640 + 320 - cx), abs(j * 640 + 320 - cz)) < half + 430:
                yield cell


def points(coords):
    return [(u / 10, v / 10) for u, v in zip(coords[::2], coords[1::2])]


def path(ctx, pts):
    ctx.move_to(*pts[0])
    for p in pts[1:]:
        ctx.line_to(*p)


def stroke(ctx, pts, width, value):
    ctx.set_source_rgba(1, 1, 1, value / 255)
    ctx.set_line_width(width)
    path(ctx, pts)
    ctx.stroke()


def downtown_sites(out, source):
    idx = json.loads((out / "index.json").read_bytes())
    lat, lon = idx["origin"]
    kx, kz = idx["k"]
    with (source / "census.csv").open() as f:
        for row in csv.DictReader(f):
            yield (
                round((float(row["longitude"]) - lon) * kx),
                round((lat - float(row["latitude"])) * kz),
                int(row["tree_dbh"]),
            )


def parking(ctx, areas):
    # Orient stalls along the longest surveyed edge, clipping at the lot
    # boundary. Repeatable painted cars stay out of the scene graph.
    rng = random.Random(59)
    for rings in areas["parking"]:
        if not rings:
            continue
        outer = rings[0]
        (x, z), (u, v) = max(
            zip(outer, outer[1:] + outer[:1]), key=lambda e: math.dist(*e)
        )
        if math.hypot(x - u, z - v) < 18:
            continue
        ctx.save()
        for pts in rings:
            path(ctx, pts)
            ctx.close_path()
        ctx.clip()
        ctx.translate(x, z)
        ctx.rotate(math.atan2(v - z, u - x))
        l, b, r, t = ctx.clip_extents()
        for j in range(round(b + 3), round(t), 17):
            stroke(ctx, [(l, j), (r, j)], 0.4, 206)
            for i in range(round(l), round(r), 3):
                if not ctx.in_clip(i + 1.5, j):
                    continue
                stroke(ctx, [(i, j - 5), (i, j + 5)], 0.26, 174)
                for sign in (-1, 1):
                    if rng.random() < 0.57:
                        ctx.set_source_rgba(
                            1, 1, 1, rng.choice((49, 61, 138, 186, 223)) / 255
                        )
                        ctx.rectangle(i + 0.53, j + sign * 0.56, 1.95, 4.12 * sign)
                        ctx.fill()
        ctx.restore()


def site_detail(roads, buildings, areas):
    # Islands bounded by ramp and expressway centrelines. Clip all mapped
    # building footprints out before planting the verge.
    import shapely as sh

    boundary = sh.union_all(
        [sh.LineString(p) for k, _, _, p in roads if k in FAST or k == "unclassified"]
    )
    parcels = sh.get_parts(sh.polygonize(sh.get_parts(boundary)))
    lots = sh.STRtree([sh.Polygon(b) for b in buildings])
    for g in parcels:
        if not 420 < g.area < 32000 or len(lots.query(g, predicate="intersects")):
            continue
        for inside in sh.get_parts(g.buffer(-7)):
            if inside.area > 130:
                areas["park"].append([list(inside.exterior.coords)])


def bake(out, city, source):
    cx, cz = CENTERS[city]
    ny = city == "newyork"
    size = 4096 if ny else 2048
    metres = 1 if ny else 2
    half = metres * size // 2
    rng = random.Random(427)
    areas = defaultdict(list)
    roads = []
    buildings = []
    for cell in local_cells(out, cx, cz, half):
        for kind, *rings in cell["a"]:
            if kind in FILL:
                areas[kind].append([points(p) for p in rings if len(p) >= 6])
        for b in cell["b"]:
            if b[1] != "tower_section" and len(b[7]) >= 6:
                buildings.append(points(b[7]))
        for k, w, bridge, _, coords, *_ in cell["r"]:
            if k in ("tram", "light_rail", "rail") or len(coords) < 4:
                continue
            width = max(1.6, w * 0.1)
            if k not in PATHS and k != "service":
                width = max(width, 6.5 if ny else 5)
            roads.append((k, width, bridge, points(coords)))
    roads.sort(key=lambda r: (r[2], r[1]))
    if ny:
        site_detail(roads, buildings, areas)
    surfaces = []
    for greenery in (False, True):
        surface = cairo.ImageSurface(cairo.FORMAT_A8, size, size)
        ctx = cairo.Context(surface)
        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.scale(1 / metres, 1 / metres)
        ctx.translate(half - cx, half - cz)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        ctx.set_source_rgba(1, 1, 1, 0 if greenery else 158 / 255)
        ctx.paint()
        for kind, light in FILL.items():
            ctx.set_source_rgba(
                1, 1, 1, (GREEN.get(kind, 0) if greenery else light) / 255
            )
            for rings in areas[kind]:
                for pts in rings:
                    path(ctx, pts)
                    ctx.close_path()
                ctx.fill()
        if ny and not greenery:
            parking(ctx, areas)
        # Subtle foundation contact and clear space inside mapped footprints.
        ctx.set_source_rgba(1, 1, 1, 0 if greenery else 121 / 255)
        ctx.set_line_width(3)
        for pts in buildings:
            path(ctx, pts)
            ctx.close_path()
            ctx.fill_preserve()
            ctx.stroke()
        if not greenery and ny:
            # Covered section under the Brooklyn Heights approach, OSM
            # ways 122625703, 183103093 and 183103103. Recess the portals.
            trench = [(-1343, -405), (-1307, -435), (-1278, -455)]
            stroke(ctx, trench, 22, 196)
            stroke(ctx, trench, 18, 42)
            stroke(ctx, trench, 1.1, 143)
            stroke(ctx, [(-1326, -422), (-1299, -440)], 24, 165)
        for k, w, bridge, pts in roads:
            if k in PATHS:
                if not bridge:
                    stroke(ctx, pts, w + 0.55, 0 if greenery else 197)
            elif k != "service":
                stroke(ctx, pts, w + (3 if k in FAST else 6.4), 0 if greenery else 190)
        # Paint all curbs before all carriageways, so intersecting streets
        # merge instead of leaving a cross-street curb across the asphalt.
        for extra, light in ((1.45, 224), (0.6, 60), (0, 82)):
            for k, w, _, pts in roads:
                if k in PATHS or (extra and k == "service"):
                    continue
                stroke(
                    ctx,
                    pts,
                    w + extra,
                    0 if greenery else light + (16 if k == "service" else 0),
                )
            if greenery:
                break
        surfaces.append(surface)

    ctx = cairo.Context(surfaces[0])
    ctx.scale(1 / metres, 1 / metres)
    ctx.translate(half - cx, half - cz)

    # Avoid inventing junctions at the edges of a tile.
    ends = defaultdict(list)
    for k, w, bridge, pts in roads:
        if k in PATHS or k == "service":
            continue
        if not bridge:
            ends[pts[0]].append((w, pts[1]))
            ends[pts[-1]].append((w, pts[-2]))
        if w > 7.7:
            ctx.set_dash([4, 6])
            stroke(ctx, pts, 0.43 if k in FAST else 0.32, 217)
            ctx.set_dash([])
        if not ny:
            continue
        for (x, z), (x2, z2) in itertools.pairwise(pts):
            d = math.hypot(x2 - x, z2 - z)
            if d < 12:
                continue
            u, v = (x2 - x) / d, (z2 - z) / d
            for sign in [-1, 1]:
                t = rng.uniform(6, 27)
                while t < d - 6:
                    a, b = x + t * u, z + t * v
                    if not bridge and rng.random() < 0.62:
                        dx, dz = a - v * w * 0.24 * sign, b + u * w * 0.24 * sign
                        stroke(
                            ctx,
                            [
                                (dx - u * 2 + 0.6, dz - v * 2 + 0.65),
                                (dx + u * 2 + 0.6, dz + v * 2 + 0.65),
                            ],
                            2.4,
                            45,
                        )
                        stroke(
                            ctx,
                            [(dx - u * 2, dz - v * 2), (dx + u * 2, dz + v * 2)],
                            1.86,
                            rng.choice([232, 170, 213, 48, 69, 140]),
                        )
                    t += rng.uniform(13, 39)
    for (x, z), rays in ends.items():
        if len(rays) < 3:
            continue
        stop = max(r[0] for r in rays) * 0.5 + 3
        for w, (a, b) in rays:
            d = math.hypot(a - x, b - z)
            if d < stop * 2 + 2:
                continue
            u, v = (a - x) / d, (b - z) / d
            dx, dz = x + stop * u, z + stop * v
            ctx.set_dash([0.7, 0.67])
            stroke(
                ctx,
                [
                    (dx - v * w * 0.43, dz + u * w * 0.43),
                    (dx + v * w * 0.43, dz - u * w * 0.43),
                ],
                2.5,
                220,
            )
            ctx.set_dash([])
    shade, green = [
        np.frombuffer(s.get_data(), np.uint8).reshape(size, size) for s in surfaces
    ]
    trees = []
    if ny:
        used = set()
        for x, z, dbh in downtown_sites(out, source):
            i, j = x - cx + half, z - cz + half
            if not (5 < i < size - 5 and 5 < j < size - 5):
                continue
            if shade[j, i] < 131 or green[j, i] > 126:
                continue
            key = round(x / 5), round(z / 5)
            if key in used:
                continue
            used.add(key)
            radius = round(10 * min(5.2, 1.92 + 0.12 * dbh))
            trees.extend((x, z, radius))
            ctx.set_operator(cairo.OPERATOR_DEST_OUT)
            for factor in (1.26, 0.89, 0.59):
                ctx.set_source_rgba(0, 0, 0, 0.16)
                ctx.arc(x, z, radius * 0.1 * factor, 0, 2 * math.pi)
                ctx.fill()
    if ny:
        # Ambient contact beneath park trees. Match the placements of shore.py.
        shore = json.loads(gzip.decompress((out / "shore.bin").read_bytes()))
        ctx.set_operator(cairo.OPERATOR_DEST_OUT)
        for x, z in zip(shore["trees"][::2], shore["trees"][1::2]):
            for r in (8, 5):
                ctx.set_source_rgba(0, 0, 0, 0.18)
                ctx.arc(x, z, r, 0, 2 * math.pi)
                ctx.fill()
    surfaces[0].flush()
    raw = (
        struct.pack("<iiIII", cx, cz, size, metres, len(trees) // 3)
        + np.asarray(trees, dtype="<i2").tobytes()
        + np.stack((shade, green), axis=-1).tobytes()
    )
    file = out / "pavement.bin"
    file.write_bytes(gzip.compress(raw, compresslevel=4, mtime=0))
    print(city, len(roads), len(trees) // 3, file.stat().st_size, flush=True)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2] / "viewer/data"
    for name in sys.argv[2:] or CENTERS:
        bake(
            root / "kyiv2019" if name == "kyiv" else root / "atlas" / name,
            name,
            Path(sys.argv[1]),
        )
