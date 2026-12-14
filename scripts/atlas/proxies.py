"""Share the exact same skyline and minimap packing across all data passes."""

import math
import struct

from PIL import Image, ImageOps


def add_proxy(building, roof, pix, packed, unit):
    osm_id, kind, floors, dm, _, _, _, ring, *holes = building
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
    roof.polygon(pix(ring), min(255, round(h * 3)))
    if holes:
        for hole in holes[0]:
            roof.polygon(pix(hole), 0)
        d = max(2, round(d * 0.75))
    if max(w, d) < 10 and h < 9:
        return
    packed.extend(
        struct.pack(
            "<hhBBBB",
            x,
            z,
            min(255, w),
            min(255, d),
            min(255, max(2, round(h))),
            round(yaw * 255 / math.pi),
        )
    )


def save_overview(out, cover, roofs, streets_map):
    mini = ImageOps.colorize(
        cover, black="#9c9383", mid="#416a42", white="#337886", midpoint=122
    )
    mini.paste("#6a645e", mask=roofs.point(lambda x: min(255, x * 6)))
    mini.paste("#f5eacd", mask=streets_map.point(lambda x: min(255, x * 2)))
    mini.resize((2048, 2048), Image.Resampling.LANCZOS).quantize(96).save(
        out / "overview.png"
    )
