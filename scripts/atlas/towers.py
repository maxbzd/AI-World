"""Retain mapped tower sections above their podiums in both levels of detail."""

import gzip
import json
import math
import re
import struct
import sys
from collections import defaultdict
from pathlib import Path


def towers(out, source):
    idx = json.loads((out / "index.json").read_bytes())
    lat, lon = idx["origin"]
    kx, kz = idx["k"]
    groups = defaultdict(list)
    skyline = bytearray(gzip.decompress((out / "skyline.bin").read_bytes()))[
        : idx.get("baseCount", idx["proxies"]) * 8
    ]
    idx["baseCount"] = len(skyline) // 8
    high = {}
    for line in (source / "ny.geo").open():
        feature = json.loads(line)
        t = feature["properties"]
        geom = feature["geometry"]
        match = re.match(r"^(\d+(?:\.\d+)?)", t.get("height", ""))
        if geom["type"] != "MultiPolygon" or not match or t.get("building"):
            continue
        h = round(float(match[1]))
        if not 46 <= h <= 600:
            continue
        for poly in geom["coordinates"]:
            pts = [((x - lon) * kx, (lat - y) * kz) for x, y in poly[0][:-1]]
            if len(pts) < 3:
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
            # The two custom towers already have their own sections and spires.
            if (
                math.hypot(x + 508, z + 5743) < 60
                or math.hypot(x + 2832, z + 1803) < 48
            ):
                continue
            if min(w, d) < 2 or max(w, d) > 200:
                continue
            key = f"{x // 640}_{z // 640}"
            if key not in idx["cells"]:
                continue
            groups[x // 2560, z // 2560].append(
                (
                    key,
                    [
                        2 * t["@id"] + int(t["@type"] == "relation"),
                        "tower_section",
                        0,
                        h * 10,
                        "",
                        "flat",
                        "",
                        [round(i * 10) for p in pts for i in p],
                    ],
                )
            )
            if h > 255:
                high[len(skyline) // 8] = h
            skyline.extend(
                struct.pack(
                    "<hhBBBB", x, z, w, d, min(255, h), round(yaw * 255 / math.pi)
                )
            )
    for (i, j), rows in groups.items():
        f = out / f"g{i}_{j}.bin"
        data = json.load(gzip.open(f))
        for g in data.values():
            g["b"] = [b for b in g["b"] if b[1] != "tower_section"]
        for key, row in rows:
            data[key]["b"].append(row)
        f.write_bytes(
            gzip.compress(
                json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
                compresslevel=5,
                mtime=0,
            )
        )
    idx["high"] = high
    idx["proxies"] = len(skyline) // 8
    (out / "skyline.bin").write_bytes(gzip.compress(skyline, compresslevel=5, mtime=0))
    (out / "index.json").write_text(
        json.dumps(idx, ensure_ascii=False, separators=(",", ":"))
    )
    print("sections", idx["proxies"] - idx["baseCount"], "high", len(high))


if __name__ == "__main__":
    towers(Path("viewer/data/atlas/newyork"), Path(sys.argv[1]))
