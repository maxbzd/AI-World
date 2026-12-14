"""Context across the Hudson. This layer is only used by the panorama."""

import gzip
import json
import math
import re
import struct
from pathlib import Path

from PIL import Image, ImageDraw


def hudson(out, source):
    idx = json.loads((out / "index.json").read_bytes())
    lat, lon = idx["origin"]
    span = idx["half"] * 2
    kx, kz = idx["k"]
    size = 4096 / span
    layers = Image.open(out / "panorama.png").split()
    cover, roof, road = [ImageDraw.Draw(g) for g in layers]
    data = bytearray(gzip.decompress((out / "skyline.bin").read_bytes()))[
        : idx.get("contextStart", idx["proxies"]) * 8
    ]
    idx["contextStart"] = len(data) // 8

    def to_xy(pts):
        return [((x - lon) * kx, (lat - y) * kz) for x, y in pts]

    def pixels(seq):
        return [(round(2048 + x * size), round(2048 + y * size)) for x, y in seq]

    for line in gzip.open(source / "nj.seq.gz"):
        row = json.loads(line)
        t = row["properties"]
        geom = row["geometry"]
        if (
            geom["type"] == "LineString"
            and not t.get("tunnel")
            and t.get("highway")
            in ("residential", "motorway", "trunk", "primary", "secondary", "tertiary")
        ):
            road.line(
                pixels(to_xy(geom["coordinates"])),
                110 if t["highway"] == "residential" else 190,
                1,
            )
        if geom["type"] != "MultiPolygon":
            continue
        for p in geom["coordinates"]:
            pts = to_xy(p[0][:-1])
            if len(pts) < 3:
                continue
            if "building" not in t:
                if t.get("natural") == "water" or t.get("waterway") == "riverbank":
                    cover.polygon(pixels(pts), 255)
                elif t.get("leisure") == "park":
                    cover.polygon(pixels(pts), 102)
                continue
            dx, dz = max(
                ((x - u, z - v) for (x, z), (u, v) in zip(pts, pts[1:] + pts[:1])),
                key=lambda p: p[0] ** 2 + p[1] ** 2,
            )
            yaw = math.atan2(dz, dx) % math.pi
            c, s = math.cos(yaw), math.sin(yaw)
            a = [x * c + z * s for x, z in pts]
            b = [z * c - x * s for x, z in pts]
            u, v = (max(a) + min(a)) / 2, (max(b) + min(b)) / 2
            x, z = round(u * c - v * s), round(u * s + v * c)
            w, d = round(max(a) - min(a)), round(max(b) - min(b))
            raw = re.match(r"^[\d.]+", t.get("height", ""))
            h = (
                round(float(raw[0]))
                if raw
                else round(float(t["building:levels"]) * 3.2)
                if t.get("building:levels", "").isdigit()
                else 9 + t["@id"] % 10
            )
            roof.polygon(pixels(pts), min(255, h * 3))
            if w * d < 200 and h < 20 or min(w, d) < 2:
                continue
            data.extend(
                struct.pack(
                    "<hhBBBB",
                    x,
                    z,
                    min(255, w),
                    min(255, d),
                    min(255, h),
                    round(yaw * 255 / math.pi),
                )
            )
    idx["proxies"] = len(data) // 8
    Image.merge("RGB", layers).save(out / "panorama.png")
    (out / "skyline.bin").write_bytes(gzip.compress(data, compresslevel=5, mtime=0))
    (out / "index.json").write_text(
        json.dumps(idx, ensure_ascii=False, separators=(",", ":"))
    )
    print("context", idx["proxies"] - idx["contextStart"])


if __name__ == "__main__":
    import sys

    hudson(Path("viewer/data/atlas/newyork"), Path(sys.argv[1]))
