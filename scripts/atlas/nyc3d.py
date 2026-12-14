"""Convert NYC Open Data CityGML LOD2 to compact panorama building replacements."""

import gzip
import json
import math
import re
import struct
import sys
from pathlib import Path
from zipfile import ZipFile

import mapbox_earcut as earcut
import numpy as np
import shapely as sh
from pyproj import Transformer

# Both delivery areas use US survey feet, including elevation.
TO_LONLAT = Transformer.from_crs(2263, 4326, always_xy=True)
FT = 1200 / 3937
OUT = Path(__file__).resolve().parents[2] / "viewer/data/atlas/newyork"
POS = re.compile(rb"<gml:posList>([^<]+)</gml:posList>")
POLY = re.compile(rb"<gml:Polygon>(.*?)</gml:Polygon>", re.DOTALL)


def buildings(stream):
    tail = b""
    while chunk := stream.read(1 << 20):
        *rows, tail = (tail + chunk).split(b"</bldg:Building>")
        yield from rows


def transform(a, idx):
    lat, lon = idx["origin"]
    kx, kz = idx["k"]
    u, v = TO_LONLAT.transform(a[:, 0], a[:, 1])
    return np.column_stack(((u - lon) * kx, a[:, 2] * FT, (lat - v) * kz))


def select(archive, idx):
    with ZipFile(archive) as z:
        for area in (12, 19):
            with z.open(f"DA_WISE_GMLs/DA{area}_3D_Buildings_Merged.gml") as f:
                for row in buildings(f):
                    first = POS.search(row)
                    if first is None or b"<bldg:GroundSurface" not in row:
                        continue
                    p = np.fromstring(first[1], sep=" ", count=3)
                    x, _y, z0 = transform(p.reshape(1, 3), idx)[0]
                    waterfront = (
                        math.hypot(x + 2250, z0 + 1400) < 1450
                        or math.hypot(x + 880, z0 + 170) < 920
                    )
                    if not waterfront and not (-3350 < x < 1600 and -7200 < z0 < -950):
                        continue
                    pts = np.fromstring(b" ".join(POS.findall(row)), sep=" ").reshape(
                        -1, 3
                    )
                    h = np.ptp(pts[:, 2]) * FT
                    if h < (11 if waterfront else 95):
                        continue
                    yield row


def faces(poly, points):
    # An arbitrary wall may be perpendicular to either horizontal axis.
    # Drop the dominant normal component before triangulation, preserving holes.
    outer = points[poly[0]]
    if len(outer) < 3:
        return []
    normal = np.sum(
        outer * np.roll(outer[:, [1, 2, 0]], -1, axis=0)
        - outer[:, [1, 2, 0]] * np.roll(outer, -1, axis=0),
        axis=0,
    )
    k = int(np.argmax(abs(normal)))
    if abs(normal[k]) < 1:
        return []
    ids = np.concatenate(poly)
    plane = points[ids][:, [k, (k + 1) % 3]]
    tris = earcut.triangulate_float64(
        plane, np.cumsum([len(r) for r in poly], dtype=np.uint32)
    ).reshape(-1, 3)
    return ids[tris if normal[k] > 0 else tris[:, ::-1]].tolist()


def convert(row, idx):
    # All source rings are closed. Keep a single vertex per shared corner.
    allpos = POS.findall(row)
    coords = np.fromstring(b" ".join(allpos), sep=" ").reshape(-1, 3)
    points = transform(coords, idx)
    polygons = []
    off = 0
    for surface in re.finditer(
        rb"<bldg:(Ground|Roof|Wall)Surface\b(.*?)</bldg:\1Surface>", row, re.DOTALL
    ):
        for poly in POLY.findall(surface[2]):
            rings = []
            for ring in POS.findall(poly):
                length = len(ring.split()) // 3
                rings.append(np.arange(off, off + length - 1))
                off += length
            if rings:
                polygons.append((surface[1], rings))
    if off != len(points) or not polygons:
        return
    ground = [
        points[rings[0]][:, [0, 2]] for tag, rings in polygons if tag == b"Ground"
    ]
    if not ground:
        return
    footprint = sh.union_all([sh.Polygon(g).buffer(0) for g in ground])
    if footprint.area < 40:
        return
    x, z = map(round, footprint.centroid.coords[0])
    if math.hypot(x + 2832, z + 1803) < 51 or math.hypot(x + 508, z + 5743) < 64:
        return
    base = points[:, 1].min()
    points = np.rint((points - [x, base, z]) * 10).astype(np.int32)
    h = points[:, 1].max()
    if h > 5000 or np.abs(points).max() > 32767:
        return
    points[points[:, 1] < 8, 1] = -45
    tris = []
    for tag, rings in polygons:
        if tag != b"Ground":
            tris.extend(faces(rings, points))
    if not tris:
        return
    unique, ids = np.unique(
        points[np.asarray(tris).ravel()], axis=0, return_inverse=True
    )
    if max(len(unique), len(tris)) > 32767:
        return
    return (
        footprint,
        x,
        z,
        h,
        struct.pack("<hhHHH", x, z, h, len(unique), len(tris))
        + unique.astype("<i2").tobytes()
        + ids.astype("<u2").tobytes(),
    )


def pack(rows, idx):
    boxes = np.frombuffer(
        gzip.decompress((OUT / "skyline.bin").read_bytes()),
        dtype=[
            ("x", "<i2"),
            ("z", "<i2"),
            ("w", "u1"),
            ("d", "u1"),
            ("h", "u1"),
            ("a", "u1"),
        ],
    )
    ids = np.flatnonzero(
        (boxes["x"] > -4000)
        & (boxes["x"] < 2000)
        & (boxes["z"] > -7800)
        & (boxes["z"] < 1800)
    )
    centers = sh.points(boxes["x"][ids], boxes["z"][ids])
    index = sh.STRtree(centers)
    groups = {}
    seen = set()
    for row in rows:
        model = convert(row, idx)
        if model is None:
            continue
        footprint, x, z, h, data = model
        # Match a mapped centre, including setback sections, without replacing
        # later high rises with the older, smaller building on the same lot.
        hits = []
        for j in index.query(footprint, predicate="dwithin", distance=2.0):
            i = int(ids[j])
            a = boxes[i]
            height = idx["high"].get(str(i), int(a["h"]))
            if (
                height > max(45, h * 0.14 + 10)
                or int(a["w"]) * int(a["d"]) > footprint.area * 5
            ):
                continue
            hits.append(i)
        if not hits:
            continue
        key = (x // 1250, z // 1250)
        replaced, models = groups.setdefault(key, (set(), []))
        replaced.update(set(hits) - seen)
        seen.update(hits)
        models.append(data)
    raw = bytearray(struct.pack("<4sI", b"NYC1", len(groups)))
    count = 0
    for (x, z), (replaced, models) in sorted(groups.items()):
        raw.extend(struct.pack("<hhII", x, z, len(replaced), len(models)))
        raw.extend(np.array(sorted(replaced), dtype="<u4").tobytes())
        raw.extend(b"".join(models))
        count += len(models)
    dest = OUT / "buildings3d.bin"
    dest.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))
    print(
        count,
        "models",
        len(seen),
        "replacements",
        len(groups),
        "sectors",
        len(raw),
        "bytes",
        dest.stat().st_size,
        "compressed",
    )


if __name__ == "__main__":
    idx = json.loads((OUT / "index.json").read_bytes())
    pack(select(sys.argv[1], idx), idx)
