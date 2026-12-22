"""Merge clipped OSM polygons before tessellation. All packed coordinates are decimetres."""

import gzip
import json
import sys
from pathlib import Path

import numpy as np
import shapely as sh
from avenues import CENTRES


def parts(p):
    for g in sh.get_parts(p):
        if g.geom_type == "Polygon" and g.area > 5:
            yield g
        elif g.geom_type in ("GeometryCollection", "MultiPolygon"):
            yield from parts(g)


def water_cells(folder):
    kyiv = folder.name == "kyiv2019"
    for f in sorted(folder.glob("*_*.bin" if kyiv else "g*_*.bin")):
        with gzip.open(f) as stream:
            cells = json.load(stream)
        for cell in [cells] if kyiv else cells.values():
            for kind, *rings in cell["a"]:
                if kind != "water":
                    continue
                pts = [np.asarray(r).reshape(-1, 2) / 10 for r in rings if len(r) >= 6]
                if not pts:
                    continue
                poly = sh.Polygon(pts[0], pts[1:])
                if not poly.is_valid:
                    poly = sh.make_valid(poly)
                yield from parts(poly)


def piers(source, idx):
    lat, lon = idx["origin"]
    kx, kz = idx["k"]
    seen = set()
    for region in ["newyork", "nj"]:
        for line in (source / (region + "-piers.geo")).open():
            feature = json.loads(line)
            props = feature["properties"]
            if props["@id"] in seen:
                continue
            seen.add(props["@id"])
            geo = sh.geometry.shape(feature["geometry"])
            if geo.geom_type not in ("LineString", "MultiPolygon"):
                continue
            geo = sh.transform(geo, lambda xy: (xy - [lon, lat]) * [kx, -kz])
            if geo.geom_type == "LineString":
                if geo.length < 9:
                    continue
                geo = geo.buffer(2.7, cap_style="flat", join_style="mitre")
            for part in parts(sh.make_valid(geo)):
                if part.area > 55:
                    yield part


def parkland(folder, sea, docks):
    # Park paths and vegetation along the two developed banks of the East River.
    polygons, paths, exclude = [], [], []
    clip = sh.box(-3600, -2750, 0, 670)
    for i in [-2, -1]:
        for j in [-2, -1, 0]:
            with gzip.open(folder / f"g{i}_{j}.bin") as stream:
                cells = json.load(stream)
            for c in cells.values():
                for kind, outer, *holes in c["a"]:
                    if kind not in ("park", "wood", "sport", "plaza") or len(outer) < 6:
                        continue
                    a = sh.Polygon(
                        np.asarray(outer).reshape(-1, 2) / 10,
                        [
                            np.asarray(r).reshape(-1, 2) / 10
                            for r in holes
                            if len(r) > 5
                        ],
                    ).buffer(0)
                    if clip.intersects(a):
                        (polygons if kind in ("park", "wood") else exclude).append(
                            a.intersection(clip)
                        )
                for kind, w, bridge, _, r, *_ in c["r"]:
                    if (
                        kind not in ("path", "footway", "cycleway", "pedestrian")
                        or bridge
                    ):
                        continue
                    line = sh.LineString(np.asarray(r).reshape(-1, 2) / 10)
                    if line.intersects(clip):
                        paths.append(line)
    park = sh.union_all(polygons).difference(sea).difference(sh.union_all(docks))
    walks = sh.intersection(sh.MultiLineString(paths), park).simplify(1.25)
    trees = (
        park.buffer(-4).difference(sh.union_all(exclude)).difference(walks.buffer(3))
    )
    sh.prepare(trees)
    rng = np.random.default_rng(2019)
    x, z = np.mgrid[-3600:0:14, -2750:670:14]
    x = x + rng.uniform(-5, 5, x.shape)
    z = z + rng.uniform(-5, 5, z.shape)
    hits = sh.contains_xy(trees, x, z) & (rng.random(x.shape) < 0.69)
    sites = (
        np.rint(np.stack([x[hits], z[hits]], axis=1)).astype("int32").ravel().tolist()
    )
    return sites, [
        np.rint(sh.get_coordinates(l) * 10).astype("int32").ravel().tolist()
        for l in sh.get_parts(walks)
        if l.length > 4
    ]


def triangles(p):
    tris = sh.get_parts(sh.constrained_delaunay_triangles(p))
    return sh.get_coordinates(tris).reshape(-1, 4, 2)[:, :3, :]


def pack(folder, name, source):
    idx = json.loads((folder / "index.json").read_bytes())
    # Snap sub-metre clipping discrepancies, retaining islands and inner basins.
    polygons = list(water_cells(folder))
    sea = sh.union_all(polygons, grid_size=0.1)
    sea = sh.union_all([p for p in parts(sea) if p.area >= 70]).simplify(0.48)
    docks = (
        sh.union_all(list(piers(source, idx)), grid_size=0.1)
        if name == "newyork"
        else sh.Polygon()
    )
    # Clip only the water surface to a grid for bounded elevation interpolation.
    # Bank rings come from the continuous union, never the artificial tile borders.
    rings = []
    faces = []

    def quant(a):
        return np.rint(a * 10).astype("int32").ravel().tolist()

    for p in parts(sea):
        if p.area > 2400:
            p = sh.orient_polygons(p)
            for ring in [p.exterior, *p.interiors]:
                if ring.length > 85:
                    rings.append(quant(np.asarray(ring.coords)[:-1]))
        if max(p.bounds[2] - p.bounds[0], p.bounds[3] - p.bounds[1]) < 1300:
            faces.append(triangles(p))
            continue
        l, b, r, t = p.bounds
        for i in range(int(l // 1280), int(r // 1280) + 1):
            for j in range(int(b // 1280), int(t // 1280) + 1):
                for c in parts(
                    sh.clip_by_rect(
                        p, i * 1280, j * 1280, (i + 1) * 1280, (j + 1) * 1280
                    )
                ):
                    faces.append(triangles(c if c.is_valid else c.buffer(0)))
    docks = [sh.orient_polygons(p) for p in parts(docks.simplify(0.35))]
    shapes = {
        "surface": quant(np.concatenate(faces)) if faces else [],
        "banks": rings,
        "piers": [quant(np.asarray(p.exterior.coords)[:-1]) for p in docks],
        "decks": quant(np.concatenate([triangles(p) for p in docks])) if docks else [],
    }
    if name == "newyork":
        shapes["trees"], shapes["walks"] = parkland(folder, sea, docks)
    raw = json.dumps(shapes, separators=(",", ":")).encode()
    file = folder / "shore.bin"
    file.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))
    print(
        name,
        round(sea.area / 1e6, 2),
        len(shapes["surface"]) // 6,
        sum(map(len, rings)) // 2,
        len(docks),
        file.stat().st_size,
        flush=True,
    )


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2] / "viewer/data"
    for city in sys.argv[2:] or CENTRES:
        pack(
            root / "kyiv2019" if city == "kyiv" else root / "atlas" / city,
            city,
            Path(sys.argv[1]),
        )
