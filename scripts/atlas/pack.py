"""Build a streaming city from OSM export (WGS84) and Skadi elevations."""

import gzip
import json
import math
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import shapely as sh
from avenues import bake
from pavement import bake as bake_pavement
from PIL import Image, ImageDraw
from proxies import add_proxy, save_overview
from scipy.ndimage import gaussian_filter, map_coordinates
from shore import pack as pack_shore

source = Path(sys.argv[1])
city_id = sys.argv[2]
out = Path(__file__).resolve().parents[2] / "viewer/data/atlas" / city_id
out.mkdir(exist_ok=True, parents=True)
SIZE = 640
district_level = {
    "warsaw": 9,
    "berlin": 9,
    "lviv": 7,
    "london": 8,
    "tbilisi": 9,
    "prague": 10,
    "istanbul": 6,
    "newyork": 6,
}
boundaries = {
    "warsaw": 336074,
    "berlin": 62422,
    "lviv": 2032280,
    "london": 175342,
    "tbilisi": 1996871,
    "prague": 435514,
}
ny = {
    369519: "Куинс",
    962876: "Статен-Айленд",
    369518: "Бруклин",
    2552450: "Бронкс",
    8398124: "Манхэттен",
}
rows = {}
for line in (source / (city_id + ".geo")).open():
    f = json.loads(line)
    t = f["properties"]
    if t["@type"] != "relation":
        continue
    rows[t["@id"]] = (t, sh.geometry.shape(f["geometry"]))
if city_id == "newyork":
    ids = list(ny)
elif city_id == "istanbul":
    ids = [
        i
        for i, (t, g) in rows.items()
        if t.get("admin_level") == "6" and not 1210000 < i < 1220000 and i != 1771126
    ]
else:
    boundary = rows[boundaries[city_id]][1]
    ids = [
        i
        for i, (t, g) in rows.items()
        if (
            t.get("admin_level") == str(district_level[city_id])
            or (city_id == "london" and i == 51800)
        )
        and boundary.covers(g.representative_point())
    ]
boundary = (
    sh.union_all([rows[i][1] for i in ids]) if city_id not in boundaries else boundary
)
west, south, east, north = boundary.bounds
LAT, LON = (south + north) / 2, (west + east) / 2
KX, KZ = round(math.cos(math.radians(LAT)) * 111320), 111190
HALF = (
    math.ceil((max(KX * (east - west), KZ * (north - south)) * 0.5 + 900) / SIZE) * SIZE
)
UNIT = math.ceil(HALF / 32760)
STEP = 40 if HALF < 35000 else 80


def project(g):
    return sh.transform(g, lambda xy: (xy - [LON, LAT]) * [KX, -KZ])


city = project(boundary)
extent = city.buffer(180)
sh.prepare(extent)
print(city_id, LAT, LON, HALF, len(ids), round(city.area / 1e6), flush=True)


def coords(seq, step=1):
    return [round(t * step) for p in seq for t in p]


def polygons(g):
    return [
        coords(p.exterior.coords)
        for p in sh.get_parts(g.simplify(24))
        if p.geom_type == "Polygon"
    ]


districts = []
for i in ids:
    t, g = rows[i]
    g = project(g).intersection(city)
    if g.area < 1e5:
        continue
    name = ny.get(i, t.get("name:ru", t.get("name:en", t["name"]))).replace(
        "London Borough of ", ""
    )
    x, z = g.representative_point().coords[0]
    districts.append([i, name, polygons(g), round(x), round(z)])
districts.sort(key=lambda d: d[1])
# A small classification grid accelerates the per-building city test.
res = 4096
factor = res / (HALF * 2)


def pixels(seq):
    return [((x + HALF) * factor, (z + HALF) * factor) for x, z in seq]


mask = Image.new("L", (res, res))
for p in sh.get_parts(extent):
    ImageDraw.Draw(mask).polygon(pixels(p.exterior.coords), 1)


def inside(x, z):
    return (
        -HALF < x < HALF
        and -HALF < z < HALF
        and mask.getpixel((int((x + HALF) * factor), int((z + HALF) * factor)))
    )


tiles = defaultdict(lambda: {"b": [], "a": [], "r": [], "t": []})
counts = Counter()
streets, addresses = {}, {}
landuse, roads, coasts = [], [], []


def key(x, z):
    return (math.floor(x / SIZE), math.floor(z / SIZE))


def fragments(g):
    x, z, u, v = [math.floor(i / SIZE) for i in g.bounds]
    for i in range(max(-HALF // SIZE, x), min(HALF // SIZE, u + 1)):
        for j in range(max(-HALF // SIZE, z), min(HALF // SIZE, v + 1)):
            if not sh.intersects_xy(
                extent, i * SIZE + 320, j * SIZE + 320
            ) and not extent.intersects(
                sh.box(i * SIZE, j * SIZE, i * SIZE + SIZE, j * SIZE + SIZE)
            ):
                continue
            part = sh.clip_by_rect(
                g, i * SIZE, j * SIZE, (i + 1) * SIZE, (j + 1) * SIZE
            )
            for p in sh.get_parts(part):
                if p.geom_type == g.geom_type and not p.is_empty:
                    yield tiles[i, j], p


def number(t, name, limit):
    m = re.match(r"^(\d+(?:[.,]\d+)?)", t.get(name, ""))
    return min(limit, float(m[1].replace(",", "."))) if m else 0


def land(t):
    n, u, l = t.get("natural"), t.get("landuse"), t.get("leisure")
    if n == "water" or t.get("waterway") == "riverbank" or u in ("reservoir", "basin"):
        return "water"
    if n in ("wood", "scrub") or u == "forest":
        return "wood"
    if (
        l in ("garden", "park", "nature_reserve", "common")
        or u in ("recreation_ground", "meadow", "grass", "cemetery", "village_green")
        or n == "grassland"
    ):
        return "park"
    if u in ("industrial", "commercial", "railway", "retail"):
        return "industrial"
    if u == "residential":
        return "residential"
    if t.get("amenity") == "parking":
        return "parking"
    if n in ("sand", "beach"):
        return "sand"
    if l in ("pitch", "sports_centre", "playground"):
        return "sport"
    if t.get("highway") == "pedestrian" or t.get("place") == "square":
        return "plaza"


widths = {
    "motorway": 11,
    "trunk": 11,
    "primary": 11,
    "secondary": 9,
    "tertiary": 8,
    "residential": 6,
    "unclassified": 6,
    "service": 3.6,
    "living_street": 4.5,
    "footway": 1.8,
    "path": 1.2,
    "steps": 2,
    "cycleway": 2,
    "pedestrian": 6,
    "tram": 2.8,
    "rail": 3,
    "light_rail": 3,
}


# Coordinates are kept in decimetres, with one copy of each building.
def path(a):
    return [
        v
        for x, y in a
        for v in (round((x - LON) * KX * 10), round((LAT - y) * KZ * 10))
    ]


def add_building(t, rings):
    points = path(rings[0][:-1])
    n = len(points) // 2
    if n < 3:
        return
    x, z = sum(points[::2]) / (10 * n), sum(points[1::2]) / (10 * n)
    if not inside(x, z):
        return
    levels = round(number(t, "building:levels", 150))
    dm = round(number(t, "height", 700) * 10)
    kind = t["building"]
    row = [
        2 * t["@id"] + int(t["@type"] == "relation"),
        kind,
        levels,
        dm,
        t.get("building:colour", "")[:12],
        t.get("roof:shape", ""),
        t.get("name", "")[:74],
        points,
    ]
    if len(rings) > 1:
        row.append([path(r[:-1]) for r in rings[1:] if len(r) > 3])
    tiles[key(x, z)]["b"].append(row)
    counts["buildings"] += 1
    if levels or dm:
        counts["knownHeights"] += 1
    street = t.get("addr:street")
    if street and "addr:housenumber" in t:
        addresses[street + " " + t["addr:housenumber"]] = [round(x), round(z)]


def read_lines(filename):
    with gzip.open(filename) as stream:
        yield from stream


for line in read_lines(source / (city_id + ".seq.gz")):
    obj = json.loads(line)
    t = obj["properties"]
    geom = obj["geometry"]
    cs = geom["coordinates"]
    if geom["type"] == "MultiPolygon":
        if "building" in t:
            if (
                t["building"] not in ("no", "roof")
                and t.get("location") != "underground"
            ):
                for rings in cs:
                    add_building(t, rings)
            continue
        kind = land(t)
        if not kind:
            continue
        for rings in cs:
            p = project(sh.Polygon(rings[0], rings[1:]))
            if p.area > 4 and extent.intersects(p):
                landuse.append((kind, p.simplify(0.9)))
    elif geom["type"] == "LineString":
        if t.get("natural") == "coastline":
            coasts.append(cs)
        typ = t.get("highway") or t.get("railway", "")
        if typ.endswith("_link"):
            typ = "unclassified"
        if (
            typ not in widths
            or t.get("tunnel") in ("yes", "building_passage")
            or t.get("area") == "yes"
        ):
            continue
        a = path(cs)
        if len(a) < 4:
            continue
        lanes = round(number(t, "lanes", 10))
        width = number(t, "width", 36) or (
            max(4, lanes * 3.2) if lanes else widths[typ]
        )
        name = t.get("name", "")[:90]
        bridge = int(t.get("bridge", "no") != "no")
        x, z = a[0] / 10, a[1] / 10
        i, j = key(x, z)
        meta = [
            typ,
            round(width * 10),
            bridge,
            name,
            a,
            t.get("oneway", "") in ("yes", "1", "true"),
        ]
        if all(v // 6400 == i for v in a[::2]) and all(v // 6400 == j for v in a[1::2]):
            if not inside(x, z):
                continue
            tiles[i, j]["r"].append(meta)
        else:
            g = sh.LineString(list(zip(a[::2], a[1::2])))
            g = sh.transform(g, lambda p: p / 10).simplify(0.27)
            if not extent.intersects(g):
                continue
            for cell, part in fragments(g):
                cell["r"].append(meta[:4] + [coords(part.coords, 10), meta[-1]])
        counts["ways"] += 1
        if name and inside(x, z) and len(a) > streets.get(name, [0])[0]:
            streets[name] = [len(a), round(x), round(z)]
print("parsed", city_id, counts, flush=True)
for kind, p in sorted(landuse, key=lambda pair: (pair[0] == "water", -pair[1].area)):
    if p.area < 2:
        continue
    for cell, part in fragments(p):
        cell["a"].append(
            [kind, coords(part.exterior.coords[:-1], 10)]
            + [coords(r.coords[:-1], 10) for r in part.interiors]
        )
del landuse
# Quantise relief relative to the local range, independent of elevation above sea level.
axis = np.arange(-HALF, HALF + 1, STEP)
lat = LAT - axis / KZ
lon = LON + axis / KX
terrain = np.zeros((len(axis), len(axis)))
for j in range(math.floor(south), math.floor(north) + 1):
    for i in range(math.floor(west), math.floor(east) + 1):
        tile = source / f"N{j:02}{'E' if i >= 0 else 'W'}{abs(i):03}.gz"
        if not tile.exists():
            print("no DEM", tile)
            continue
        raw = np.frombuffer(gzip.decompress(tile.read_bytes()), dtype=">i2").reshape(
            3601, 3601
        )
        yy = (lat >= j) & (lat < j + 1)
        xx = (lon >= i) & (lon < i + 1)
        a, b = np.meshgrid(
            (j + 1 - lat[yy]) * 3600, (lon[xx] - i) * 3600, indexing="ij"
        )
        terrain[np.ix_(yy, xx)] = map_coordinates(raw, [a, b], order=1)
# Extend the nearest edge sample into the unplayed margins of the square.
for a in (terrain, terrain.T):
    valid = np.flatnonzero(a.max(axis=1) > 0)
    if len(valid):
        a[: valid[0]] = a[valid[0]]
        a[valid[-1] + 1 :] = a[valid[-1]]
terrain = gaussian_filter(np.maximum(terrain, 0), 1.17)
low = terrain.min()
scale = max(0.5, (terrain.max() - low) / 255)
(out / "relief.bin").write_bytes(
    ((terrain - low) / scale).round().clip(0, 255).astype("u1").tobytes()
)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def save(name, raw):
    (out / name).write_bytes(gzip.compress(raw, compresslevel=5, mtime=0))


# One file per group of 4×4 cells. Compact overview features are drawn once.
cover = Image.new("L", (res, res), 72)
roofs = Image.new("L", cover.size)
streets_map = Image.new("L", cover.size)
land, roof, road = map(ImageDraw.Draw, (cover, roofs, streets_map))
colors = {
    "water": 255,
    "wood": 123,
    "park": 102,
    "sport": 87,
    "residential": 45,
    "industrial": 15,
    "parking": 22,
    "plaza": 30,
    "sand": 3,
}
levels = {
    "motorway": 245,
    "trunk": 245,
    "primary": 231,
    "secondary": 205,
    "tertiary": 175,
    "unclassified": 135,
    "residential": 110,
    "living_street": 90,
    "service": 52,
    "rail": 40,
    "pedestrian": 70,
    "tram": 42,
}


def pix(ring):
    return [round(v * factor / 10 + res / 2 - 0.5) for v in ring]


packed = bytearray()
lights = bytearray()
groups = defaultdict(list)
cells = []
for i, j in sorted(tiles):
    groups[i // 4, j // 4].append((i, j))
    cells.append(f"{i}_{j}")
for (gx, gz), keys in groups.items():
    chunk = {}
    for i, j in keys:
        cell = tiles.pop((i, j))
        chunk[f"{i}_{j}"] = cell
        for kind, ring, *holes in cell["a"]:
            if len(ring) < 6:
                continue
            land.polygon(pix(ring), colors[kind])
            for hole in holes:
                if len(hole) >= 6:
                    land.polygon(pix(hole), 104 if kind == "water" else 66)
        for building in cell["b"]:
            add_proxy(building, roof, pix, packed, UNIT)
        for kind, width, bridge, _, ring, *_ in cell["r"]:
            strength = levels.get(kind, 0)
            if bridge:
                strength = max(150, strength)
            if strength:
                roads.append((strength, width, bridge, ring))
    save(f"g{gx}_{gz}.bin", encode(chunk))
save("skyline.bin", packed)
for strength, width, bridge, ring in sorted(roads, key=lambda row: row[0]):
    road.line(
        pix(ring), 255 if bridge else strength, max(1, round(width * factor * 0.13))
    )
    if strength < 85:
        continue
    # Walk at a constant spacing, even around bends. Fragments end at cell edges.
    spacing = 38 if bridge else 52 if strength >= 170 else 93
    offset = spacing / 2
    for x, y, u, v in zip(ring[::2], ring[1::2], ring[2::2], ring[3::2]):
        length = math.hypot(x - u, y - v) / 10
        while offset < length:
            t = offset / length
            lights.extend(
                struct.pack(
                    "<hhB",
                    round((x + t * (u - x)) / 10 / UNIT),
                    round((y + t * (v - y)) / 10 / UNIT),
                    255 if bridge else strength,
                )
            )
            offset += spacing
        offset -= length

Image.merge("RGB", (cover, roofs, streets_map)).save(out / "panorama.png")
(out / "lights.bin").write_bytes(gzip.compress(lights, mtime=0))
print("street lights", len(lights) // 5)
save_overview(out, cover, roofs, streets_map)
save(
    "places.bin",
    encode(
        [[n, x, z] for n, (_, x, z) in sorted(streets.items())]
        + [[n, *p] for n, p in sorted(addresses.items())]
    ),
)
index = {
    "size": SIZE,
    "half": HALF,
    "k": [KX, KZ],
    "origin": [LAT, LON],
    "date": "2019-01-01",
    "unit": UNIT,
    "step": STEP,
    "scale": scale,
    "cells": cells,
    "counts": counts,
    "area": round(city.area / 1e6, 2),
    "addresses": len(addresses),
    "streets": len(streets),
    "districts": districts,
    "border": polygons(city),
    "proxies": len(packed) // 8,
}
(out / "index.json").write_bytes(encode(index))
print(
    city_id,
    "ready",
    len(cells),
    len(packed) // 8,
    len(addresses),
    len(streets),
    flush=True,
)

if coasts and city_id in ("newyork", "istanbul"):
    from coast import coast

    coast(out, city_id, coasts)
if city_id == "newyork":
    from towers import towers

    towers(out, source)
    from hudson import hudson

    hudson(out, source)

bake(out, city_id)
pack_shore(out, city_id, source)
bake_pavement(out, city_id, source)
