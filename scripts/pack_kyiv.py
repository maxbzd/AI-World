"""Build the offline 2019 Kyiv layer. See docs/KYIV.md for sources and commands."""
from pathlib import Path
from collections import defaultdict, Counter
import gzip
import json
import math
import re
import sys

import numpy as np
import osmium as osm
import shapely as sh
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, map_coordinates

PBF, HGT, OUT = map(Path, sys.argv[1:])
OUT.mkdir(exist_ok=True, parents=True)
SIZE, N = 640, 72
HALF = N * SIZE // 2
KX, KZ = 70990, 111190
LON, LAT = 30.53, 50.402
factory = osm.geom.WKBFactory()


def project(points):
    return (points - [LON, LAT]) * [KX, -KZ]


def geometry(obj):
    return sh.transform(sh.from_wkb(factory.create_multipolygon(obj)), project)


def read_areas():
    return osm.FileProcessor(PBF).with_areas().with_filter(osm.filter.EntityFilter(osm.osm.AREA))


districts = {}
city = None
for area in read_areas():
    if area.tags.get("boundary") != "administrative":
        continue
    if area.orig_id() == 421866:
        city = geometry(area)
    if area.tags.get("koatuu", "").startswith("803") and area.tags.get("admin_level") == "7":
        districts[area.orig_id()] = (area.tags["name"], geometry(area))
assert city is not None and len(districts) == 10 and sh.box(-HALF, -HALF, HALF, HALF).contains(city)
# Keep a narrow border so the edge of the city isn't a wall of cut buildings.
extent = city.buffer(350)
sh.prepare(extent)
print("OSM boundary, km²", city.area / 1e6, flush=True)

tiles = defaultdict(lambda: dict(b=[], r=[], a=[], t=[]))
counts = Counter()
addresses = {}
streets = {}
overview = Image.new("RGB", (4608, 4608), "#b1b887")
pen = ImageDraw.Draw(overview)
colors = dict(wood="#547949", park="#7fa45a", sand="#ead29d", water="#367e90",
              industrial="#9f9d94", residential="#bab5a4", sport="#649974", plaza="#cdc3b0", parking="#a49f97")


def key(x, z):
    return f"{math.floor(x / SIZE)}_{math.floor(z / SIZE)}"


def coords(seq, step=1):
    return [round(t * step) for p in seq for t in p]


def pixels(seq):
    return [((x + HALF) / 10, (z + HALF) / 10) for x, z in seq]


def fragments(g):
    x, z, u, v = [math.floor(i / SIZE) for i in g.bounds]
    if x == u and z == v:
        yield tiles[f"{x}_{z}"], g
        return
    for i in range(max(-N // 2, x), min(N // 2 - 1, u) + 1):
        for j in range(max(-N // 2, z), min(N // 2 - 1, v) + 1):
            part = sh.clip_by_rect(g, i * SIZE, j * SIZE, (i + 1) * SIZE, (j + 1) * SIZE)
            for p in sh.get_parts(part):
                if p.geom_type == g.geom_type and not p.is_empty:
                    yield tiles[f"{i}_{j}"], p


def number(t, name, limit):
    m = re.match(r"^(\d+(?:[.,]\d+)?)", t.get(name, ""))
    return min(limit, float(m[1].replace(",", "."))) if m else 0


def land(t):
    n, u, l = t.get('natural'), t.get('landuse'), t.get('leisure')
    if n == 'water' or t.get('waterway') == 'riverbank' or u in ('reservoir', 'basin'):
        return 'water'
    if n in ('wood', 'scrub') or u == 'forest':
        return 'wood'
    if l in ('garden', 'park', 'nature_reserve', 'common') or u in ('recreation_ground','meadow','grass','cemetery','village_green') or n == 'grassland':
        return 'park'
    if u in ('industrial','commercial','railway','retail'):
        return 'industrial'
    if u == 'residential':
        return 'residential'
    if t.get('amenity') == 'parking':
        return 'parking'
    if n in ('sand', 'beach'):
        return 'sand'
    if l in ('pitch','sports_centre','playground'):
        return 'sport'
    if t.get('highway') == 'pedestrian' or t.get('place') == 'square':
        return 'plaza'


landuse, roofs = [], []
for a in read_areas():
    t = a.tags
    kind = t.get('building')
    cover = land(t)
    if not kind and not cover:
        continue
    if kind in ('no', 'roof') or t.get('location') == 'underground':
        continue
    try:
        parts = geometry(a).geoms
    except RuntimeError as error:
        if "invalid area" not in str(error):
            raise
        counts["invalidAreas"] += 1
        continue
    for g in parts:
        if not extent.intersects(g) or g.area < 7:
            continue
        if not kind:
            landuse.append((cover, g.simplify(1)))
            continue
        p = g.centroid
        if not extent.contains(p):
            continue
        x, z = p.x, p.y
        street, num = t.get('addr:street'), t.get('addr:housenumber')
        if street and num:
            addresses[f"{street} {num}"] = [round(x),round(z)]
        levels = round(number(t, 'building:levels', 65))
        height = round(number(t, 'height', 350)*10)
        g = g.simplify(.18)
        row = [a.id, kind, levels, height, t.get('building:colour','')[:15],
               t.get('roof:shape',''), t.get('name','')[:80], coords(g.exterior.coords[:-1],10)]
        if g.interiors:
            row.append([coords(h.coords[:-1],10) for h in g.interiors])
        tiles[key(x,z)]['b'].append(row)
        counts['buildings'] += 1
        if levels or height:
            counts['knownHeights'] += 1
        if g.area >= 80:
            roofs.append(pixels(g.exterior.coords))

print(counts, flush=True)
for typ, g in sorted(landuse, key=lambda item:(item[0]=='water', -item[1].area)):
    if g.area < 2:
        continue
    pen.polygon(pixels(g.exterior.coords), colors[typ])
    for h in g.interiors:
        pen.polygon(pixels(h.coords), '#849f61')
    for cell, part in fragments(g):
        cell['a'].append([typ, coords(part.exterior.coords[:-1], 10)] +
                         [coords(h.coords[:-1], 10) for h in part.interiors])
for polygon in roofs:
    pen.polygon(polygon, '#89796e')

widths = dict(motorway=11, trunk=11, primary=11, secondary=9, tertiary=8, residential=6,
              unclassified=6, service=3.6, living_street=4.5, footway=1.8, path=1.2,
              steps=2, cycleway=2, pedestrian=6, tram=2.8, rail=3, light_rail=3)
for obj in osm.FileProcessor(PBF).with_locations():
    tags = obj.tags
    if obj.is_node():
        if tags.get('natural') == 'tree':
            x, z = project(np.array([obj.location.lon, obj.location.lat]))
            if sh.contains_xy(extent,x,z):
                tiles[key(x,z)]['t'].extend([round(x), round(z)])
                counts['trees'] += 1
        continue
    if not obj.is_way():
        continue
    typ = tags.get('highway') or tags.get('railway','')
    if typ.endswith('_link'):
        typ = 'unclassified'
    if typ not in widths or tags.get('tunnel') in ('yes','building_passage') or tags.get('area') == 'yes':
        continue
    if len(obj.nodes)<2 or not all(n.location.valid() for n in obj.nodes):
        continue
    g = sh.transform(sh.from_wkb(factory.create_linestring(obj)), project)
    if not extent.intersects(g):
        continue
    g = g.simplify(.25)
    lanes = round(number(tags, 'lanes', 10))
    w = number(tags, 'width', 36) or (max(4, lanes * 3.2) if lanes else widths[typ])
    name = tags.get('name', '')[:90]
    if name and (name not in streets or streets[name][0] < g.length):
        p = g.interpolate(.5, normalized=True)
        streets[name] = (g.length, round(p.x), round(p.y))
    bridge = int(tags.get('bridge', 'no') != 'no')
    if w >= 4:
        pen.line(pixels(g.coords), '#f7e8c8' if w >= 8 else '#dcd7c5', max(1,round(w/6)))
    counts['ways'] += 1
    for cell, part in fragments(g):
        cell['r'].append([typ, round(w*10), bridge, name, coords(part.coords,10),
                          tags.get('oneway','') in ('yes','1','true')])

def save(name, data):
    raw = json.dumps(data, separators=(',',':'),ensure_ascii=False).encode()
    if name.endswith('.bin'):
        raw = gzip.compress(raw, compresslevel=6, mtime=0)
    (OUT/name).write_bytes(raw)


overview.save(OUT/'overview.png', optimize=True)
for name, cell in sorted(tiles.items()):
    save(name+'.bin', cell)
save('places.bin', [[n,x,z] for n,(_,x,z) in sorted(streets.items())] +
     [[n,*pt] for n,pt in sorted(addresses.items())])
# Smoothed AWS Terrain Tiles Skadi heights on the same nodes as the terrain mesh.
hgt = np.frombuffer(gzip.decompress(HGT.read_bytes()),dtype='>i2').reshape((3601,3601)).astype(float)
hgt[hgt < 0] = 92
axis = np.arange(-HALF,HALF+1,40)
zs, xs = np.meshgrid((51-LAT+axis/KZ)*3600,(LON-30+axis/KX)*3600,indexing='ij')
height = map_coordinates(gaussian_filter(hgt, 1.15), [zs,xs], order=1)
(OUT/'relief.bin').write_bytes(height.round().clip(0,255).astype('u1').tobytes())
save('index.json',dict(size=SIZE, half=HALF, k=[KX,KZ], origin=[LAT,LON], date='2019-01-01',
    cells=sorted(tiles), counts=counts, area=round(city.area/1e6,2), addresses=len(addresses), streets=len(streets),
    districts=[[i,n,[coords(g.exterior.coords) for g in sh.get_parts(area.simplify(28))]]
               for i,(n,area) in sorted(districts.items())]))
print(counts, len(tiles),len(streets),len(addresses),flush=True)
