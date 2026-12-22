"""Bake one antialiased 4 m road mask from the existing 640 m cells."""

import gzip
import json
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw

CENTRES = {
    "newyork": (-1000, -4100),
    "kyiv": (0, -4600),
    "prague": (-3200, -3100),
    "warsaw": (-3200, 0),
    "london": (-1100, -1800),
    "berlin": (-1800, -1500),
    "istanbul": (1000, 19000),
    "lviv": (0, 0),
    "tbilisi": (0, 3900),
}
WEIGHTS = {
    "residential": 104,
    "living_street": 80,
    "tertiary": 152,
    "secondary": 179,
    "primary": 206,
    "trunk": 221,
    "motorway": 240,
    "unclassified": 115,
}


def bake(out, city):
    x, z = CENTRES[city]
    n = 4096 if city == "newyork" else 3072
    roads = []
    kyiv = city == "kyiv"
    pitch = 640 if kyiv else 2560
    for f in sorted(out.glob("*_*.bin" if kyiv else "g*_*.bin")):
        i, j = map(int, f.stem.removeprefix("g").split("_"))
        if (
            max(abs((i + 0.5) * pitch - x), abs((j + 0.5) * pitch - z))
            > n * 2 + pitch / 2
        ):
            continue
        with gzip.open(f) as fp:
            cells = json.load(fp)
        for cell in [cells] if kyiv else cells.values():
            for kind, width, bridge, _, path, *rest in cell["r"]:
                if kind not in WEIGHTS:
                    continue
                strength = 255 if bridge else WEIGHTS[kind]
                # Coordinates are stored in decimetres. Draw at 2 m then integrate.
                points = [
                    (round((a * 0.1 - x) * 0.5 + n), round((b * 0.1 - z) * 0.5 + n))
                    for a, b in zip(path[::2], path[1::2])
                ]
                roads.append((strength, max(2, round(width * 0.05)), points))
    mask = Image.new("L", (2 * n, 2 * n))
    brush = ImageDraw.Draw(mask)
    for strength, width, points in sorted(roads, key=lambda r: r[0]):
        brush.line(points, strength, width, joint="curve")
    data = mask.resize((n, n), Image.Resampling.BOX).tobytes()
    raw = struct.pack("<iiI", x, z, n) + data
    (out / "avenues.bin").write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))
    print(city, len(roads), (out / "avenues.bin").stat().st_size, flush=True)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2] / "viewer/data"
    for name in sys.argv[1:] or CENTRES:
        bake(root / "kyiv2019" if name == "kyiv" else root / "atlas" / name, name)
