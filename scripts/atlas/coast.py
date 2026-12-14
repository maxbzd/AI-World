"""Extend the sea across gaps between districts without adding neighbouring streets."""

import gzip
import json
from collections import defaultdict

import shapely as sh
from PIL import Image, ImageDraw


def coast(out, city_id, coasts):
    if city_id == "istanbul":
        clip = sh.box(27.91, 40.78, 29.99, 41.605)
        point = (28.94, 40.96)
    else:
        clip = sh.box(-74.267, 40.465, -73.69, 40.922)
        point = (-74.04, 40.66)
        # This extract excludes most of New Jersey. Join gaps on the Jersey side.
        open_lines = sorted(
            [
                l
                for l in sh.line_merge(sh.MultiLineString(coasts), directed=True).geoms
                if not l.is_closed and l.bounds[0] < -74.04
            ],
            key=lambda l: l.bounds[0],
        )
        for a, b in zip(open_lines, open_lines[1:]):
            coasts.append([a.coords[-1], b.coords[0]])
    coast = sh.intersection(sh.MultiLineString(coasts), clip)
    shapes = list(sh.get_parts(sh.polygonize([sh.union_all([clip.boundary, coast])])))
    sea = next(g for g in shapes if g.contains(sh.Point(point)))
    print("sea", city_id, round(sea.area, 3), len(sea.interiors), flush=True)

    idx = json.loads((out / "index.json").read_bytes())
    lat, lon = idx["origin"]
    kx, kz = idx["k"]
    half = idx["half"]
    sea = sh.transform(sea, lambda p: (p - [lon, lat]) * [kx, -kz]).simplify(1)
    atlas = Image.open(out / "panorama.png").convert("RGB")
    m = Image.new("1", atlas.size)
    pen = ImageDraw.Draw(m)

    def pixels(ring):
        return [
            ((x + half) * 2048 / half, (z + half) * 2048 / half) for x, z in ring.coords
        ]

    pen.polygon(pixels(sea.exterior), 1)
    for hole in sea.interiors:
        pen.polygon(pixels(hole), 0)
    a, b, c = atlas.split()
    a.paste(255, mask=m)
    atlas = Image.merge("RGB", (a, b, c))
    atlas.save(out / "panorama.png")
    overview = Image.open(out / "overview.png").convert("RGB")
    overview.paste("#337886", mask=m.resize(overview.size))
    overview.quantize(96).save(out / "overview.png")
    # Stream water to street cameras near the city. Include islands and bridges.
    border = sh.union_all(
        [sh.Polygon(list(zip(p[::2], p[1::2]))) for p in idx["border"] if len(p) > 6]
    )
    clip = border.buffer(3500).intersection(sea)
    sh.prepare(clip)
    groups = defaultdict(list)

    def dm(ring):
        return [round(v * 10) for pt in ring.coords[:-1] for v in pt]

    for i in range(-half // 640, half // 640):
        for j in range(-half // 640, half // 640):
            x, z = i * 640, j * 640
            if not clip.intersects(sh.box(x, z, x + 640, z + 640)):
                continue
            part = sh.clip_by_rect(sea, x, z, x + 640, z + 640)
            for p in sh.get_parts(part):
                if p.geom_type == "Polygon" and p.area > 1:
                    groups[i // 4, j // 4].append(
                        (
                            f"{i}_{j}",
                            ["water", dm(p.exterior)] + [dm(r) for r in p.interiors],
                        )
                    )
    keys = set(idx["cells"])
    for (i, j), parts in groups.items():
        f = out / f"g{i}_{j}.bin"
        data = json.load(gzip.open(f)) if f.exists() else {}
        for name, row in parts:
            keys.add(name)
            data.setdefault(name, dict(b=[], r=[], t=[], a=[]))["a"].append(row)
        f.write_bytes(
            gzip.compress(
                json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
                compresslevel=5,
                mtime=0,
            )
        )
    idx["cells"] = sorted(keys)
    (out / "index.json").write_text(
        json.dumps(idx, ensure_ascii=False, separators=(",", ":"))
    )
