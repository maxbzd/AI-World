"""Build centreline traffic, raised decks and planted spaces from NYC map tiles."""

import gzip
import json
import math
import random
from collections import defaultdict
from pathlib import Path
import numpy as np
import shapely as sh
from pavement import local_cells, points, CENTERS


def pack(root):
    x, z = CENTERS["newyork"]
    extent = sh.box(x - 1970, z - 1970, x + 1970, z + 1970)
    routes = defaultdict(list)
    paths = []
    lots = []
    barriers = []
    streets = []
    rng = random.Random(1187)
    for cell in local_cells(root, x, z, 2048):
        for k, w, b, name, coords, oneway in cell["r"]:
            g = sh.LineString(points(coords))
            if not g.intersects(extent) or g.length < 0.8:
                continue
            if k in ("path", "pedestrian", "footway", "cycleway"):
                if not b and g.length > 68:
                    paths.append(g)
                continue
            if k in ("service", "steps", "rail", "tram", "light_rail"):
                continue
            streets.append(g)
            if name in (
                "Brooklyn Bridge",
                "Manhattan Bridge",
                "Manhattan Bridge lower level",
                "Williamsburg Bridge",
            ):
                continue
            if b and name not in ("FDR Drive", "Brooklyn-Queens Expressway"):
                continue
            fast = k in ("motorway", "trunk")
            if name and (
                fast or k in ("primary", "secondary", "tertiary", "residential")
            ):
                routes[name, fast, bool(oneway), bool(b)].append((g, max(6.5, w * 0.1)))
        for row in cell["b"]:
            if len(row[7]) >= 6 and row[1] != "tower_section":
                barriers.append(sh.Polygon(points(row[7])).buffer(0))
        for k, ring, *holes in cell["a"]:
            if k in ("plaza", "sport", "park", "residential") and len(ring) >= 6:
                g = sh.Polygon(
                    points(ring), [points(q) for q in holes if len(q) >= 6]
                ).buffer(0)
                if g.area > 360:
                    lots.append((k, g))

    def path_data(g):
        return (
            np.rint(sh.get_coordinates(g.simplify(0.48)) * 10)
            .astype("int32")
            .ravel()
            .tolist()
        )

    output = []
    for (_, fast, one, raised), parts in routes.items():
        merged = sh.line_merge(sh.MultiLineString([g for g, _ in parts]), directed=True)
        width = round(np.median([w for _, w in parts]), 1)
        for line in sh.get_parts(merged.intersection(extent)):
            if line.geom_type != "LineString" or line.length < (80 if raised else 235):
                continue
            if not fast and line.length < 460 and rng.random() > 0.39:
                continue
            output.append([int(fast), int(one), int(raised), width, path_data(line)])
    # Use only inscribed shapes, in open ground between streets and footprints.
    tree = sh.STRtree(barriers)
    network = sh.STRtree(streets + paths)
    spaces = []
    for k, g in lots:
        if g.area > 100000 or not extent.contains(g):
            continue
        if k == "residential" and g.area < 1300:
            continue
        masks = [tree.geometries[i] for i in tree.query(g)]
        masks.extend(network.geometries[i].buffer(5) for i in network.query(g))
        inside = g.buffer(-3).difference(sh.union_all(masks, grid_size=0.25))
        for part in sh.get_parts(inside):
            if part.area < 225:
                continue
            center = part.representative_point()
            radius = min(25, center.distance(part.boundary))
            if radius < 7:
                continue
            a, b, *_ = part.minimum_rotated_rectangle.exterior.coords
            spaces.append(
                [
                    k,
                    round(center.x, 1),
                    round(center.y, 1),
                    round(radius, 1),
                    round(math.atan2(a[1] - b[1], b[0] - a[0]), 3),
                ]
            )
    rng.shuffle(paths)
    walks = [path_data(g) for g in paths if extent.contains(g)][:170]
    data = dict(routes=output, walks=walks, spaces=spaces)
    (root / "life.bin").write_bytes(
        gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
    )
    print(len(output), len(walks), len(spaces), sum(r[2] for r in output))


if __name__ == "__main__":
    pack(Path(__file__).resolve().parents[2] / "viewer/data/atlas/newyork")
