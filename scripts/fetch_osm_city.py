#!/usr/bin/env python3
"""Fetch a city slice from OpenStreetMap (Overpass) and pack it into compact JSON tiles for viewer/real.js.

Usage
=====
  python3 scripts/fetch_osm_city.py <city-id> [fetch|pack|all]   # city-id is a key of scripts/cities.json
  python3 scripts/fetch_osm_city.py index                          # rebuild viewer/data/cities.json from packed cities

  fetch  download raw Overpass answers into the cache (polite: pauses between requests, retries with
         backoff, mirror fall-over, tiles that time out are split into four and re-requested)
  pack   build viewer/data/city/<id>/{index.json,water.json,<c>_<r>.json} and refresh viewer/data/cities.json
  all    fetch + pack (default)

Cache: $AIW_OSM_CACHE or /tmp/claude-0/s/521126245532/scratchpad/osm-cache2/<id>/ (raw answers, safe to delete).
Mirrors (first that works): https://maps.mail.ru/osm/tools/overpass/api/interpreter,
  https://overpass-api.de/api/interpreter, https://overpass.kumi.systems/api/interpreter

Exact queries (S,W,N,E = bbox of a tile; POST form field `data`)
================================================================
Area: centre +- extent_km/2 (scripts/cities.json), split into ~1.15 km tiles (cols x rows, named <c>_<r>).
Per tile, two queries, raw answers cached as <c>_<r>-bld.json and <c>_<r>-rest.json:

  [bld]  [out:json][timeout:180]; ( way["building"](S,W,N,E); way["building:part"](S,W,N,E); ); out geom tags;

  [rest] [out:json][timeout:180];
         ( way["highway"](bbox);
           way["railway"~"^(tram|rail|subway|light_rail|funicular)$"](bbox);
           way["man_made"~"^(pier|bridge)$"](bbox);
           way["natural"~"^(water|wood|scrub|grassland|wetland|beach|sand|coastline)$"](bbox);
           way["waterway"~"^(riverbank|river|canal|dock)$"](bbox);
           way["landuse"](bbox);
           way["leisure"~"^(park|garden|pitch|playground|stadium|sports_centre|common|nature_reserve|swimming_pool|marina)$"](bbox);
           way["amenity"~"^(parking|grave_yard)$"](bbox);
           relation["natural"~"^(water|wood|wetland|beach)$"](bbox);  relation["waterway"="riverbank"](bbox);
           relation["landuse"~"^(forest|grass|recreation_ground|cemetery|meadow)$"](bbox);
           relation["leisure"~"^(park|garden)$"](bbox);
         ); out geom(bbox) tags;
         node["natural"="tree"](bbox); out skel;
         ( nwr["name"]["tourism"](bbox); nwr["name"]["historic"](bbox);
           nwr["name"]["man_made"~"^(tower|chimney|lighthouse|monument)$"](bbox);
           nwr["name"]["place"="square"](bbox); nwr["name"]["leisure"~"^(park|stadium)$"](bbox); ); out center tags;

Once per city (cache water-rel.json, coast.json), bbox = water_bbox or the area grown by 8 %:
  [water] [out:json][timeout:180]; ( relation["natural"~"^(water|bay|strait)$"](wb); relation["waterway"="riverbank"](wb); ); out geom;
  [coast] [out:json][timeout:180]; way["natural"="coastline"](wb); out geom;
  Coastlines (land on the left, sea on the right) are clipped to the bbox and closed along its border into sea
  polygons (rivers like the Hudson or the Bosphorus are mapped that way, not as water areas).

Packed tile format (decimetres relative to the city origin, x east / z south, delta-encoded) is unchanged from the
original Kyiv scene; see pack() and viewer/real-city.js (decode / buildBuildings / buildRoads).
`building:part` ways are packed as buildings and an outline mostly covered by parts is dropped (towers keep real heights).
Per-city size budget (~5 MB): if exceeded, pack() re-runs with progressively thinner detail (footpaths, tiny buildings
and trees far from the centre are dropped).
"""
import json, math, os, re, sys, time, threading, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
OUT_ROOT = os.path.join(ROOT, 'viewer', 'data', 'city')
INDEX_PATH = os.path.join(ROOT, 'viewer', 'data', 'cities.json')
CACHE_ROOT = os.environ.get('AIW_OSM_CACHE', '/tmp/claude-0/s/521126245532/scratchpad/osm-cache2')
MIRRORS = ['https://maps.mail.ru/osm/tools/overpass/api/interpreter',
           'https://overpass-api.de/api/interpreter',
           'https://overpass.kumi.systems/api/interpreter']
TILE_KM = 1.15
BUDGET = int(float(os.environ.get('AIW_BUDGET', 5.2e6)))   # bytes of tiles per city (~5 MiB)
CITIES = {k: v for k, v in json.load(open(os.path.join(HERE, 'cities.json'), encoding='utf-8')).items() if not k.startswith('_')}


# ------------------------------------------------------------------ geometry of a city
class Geo:
    def __init__(self, cid):
        c = CITIES[cid]; self.id = cid; self.cfg = c
        self.lat0, self.lon0 = c.get('origin', c['centre'])
        self.kx = 111320 * math.cos(math.radians(self.lat0))
        ph = math.radians(self.lat0)
        self.kz = c.get('kz') or (111132.95 - 559.82 * math.cos(2 * ph) + 1.175 * math.cos(4 * ph))
        clat, clon = c['centre']
        if 'bbox' in c:
            self.S, self.W, self.N, self.E = c['bbox']
        else:
            w, h = c.get('extent_km', [4.5, 3.0])
            dlat = h * 1000 / 2 / self.kz; dlon = w * 1000 / 2 / (111320 * math.cos(math.radians(clat)))
            self.S, self.N, self.W, self.E = clat - dlat, clat + dlat, clon - dlon, clon + dlon
        wkm = (self.E - self.W) * self.kx / 1000; hkm = (self.N - self.S) * self.kz / 1000
        self.wkm, self.hkm = wkm, hkm
        self.cols = c.get('cols') or max(1, round(wkm / TILE_KM)); self.rows = c.get('rows') or max(1, round(hkm / TILE_KM))
        self.cache = os.path.join(CACHE_ROOT, cid)
        self.out = os.path.join(OUT_ROOT, cid)

    def proj(self, lat, lon):
        return (lon - self.lon0) * self.kx, (lat - self.lat0) * -self.kz

    def unproj(self, x, z):
        return self.lat0 - z / self.kz, self.lon0 + x / self.kx

    def tiles(self):
        c = self.cfg
        for r, sl, nl in c.get('strips', []):
            for ci in range(self.cols):
                w = self.W + (self.E - self.W) * ci / self.cols; e = self.W + (self.E - self.W) * (ci + 1) / self.cols
                yield ci, r, (sl, w, nl, e)
        for r in range(self.rows):
            for ci in range(self.cols):
                w = self.W + (self.E - self.W) * ci / self.cols; e = self.W + (self.E - self.W) * (ci + 1) / self.cols
                n = self.N - (self.N - self.S) * r / self.rows; s = self.N - (self.N - self.S) * (r + 1) / self.rows
                yield ci, r, (s, w, n, e)

    def water_bbox(self):
        if 'water_bbox' in self.cfg: return tuple(self.cfg['water_bbox'])
        dy = (self.N - self.S) * .08; dx = (self.E - self.W) * .08
        return (self.S - dy, self.W - dx, self.N + dy, self.E + dx)


# ------------------------------------------------------------------ queries
def q_bld(b):
    bb = '(%.5f,%.5f,%.5f,%.5f)' % b
    return '[out:json][timeout:180];\n(\n way["building"]%s;\n way["building:part"]%s;\n);\nout geom tags;' % (bb, bb)


def q_rest(b):
    bb = '(%.5f,%.5f,%.5f,%.5f)' % b
    bbo = '%.5f,%.5f,%.5f,%.5f' % b
    return f'''[out:json][timeout:180];
(
 way["highway"]{bb};
 way["railway"~"^(tram|rail|subway|light_rail|funicular)$"]{bb};
 way["man_made"~"^(pier|bridge)$"]{bb};
 way["natural"~"^(water|wood|scrub|grassland|wetland|beach|sand|coastline)$"]{bb};
 way["waterway"~"^(riverbank|river|canal|dock)$"]{bb};
 way["landuse"]{bb};
 way["leisure"~"^(park|garden|pitch|playground|stadium|sports_centre|common|nature_reserve|swimming_pool|marina)$"]{bb};
 way["amenity"~"^(parking|grave_yard)$"]{bb};
 relation["natural"~"^(water|wood|wetland|beach)$"]{bb};
 relation["waterway"="riverbank"]{bb};
 relation["landuse"~"^(forest|grass|recreation_ground|cemetery|meadow)$"]{bb};
 relation["leisure"~"^(park|garden)$"]{bb};
);
out geom({bbo}) tags;
node["natural"="tree"]{bb};
out skel;
(
 nwr["name"]["tourism"]{bb};
 nwr["name"]["historic"]{bb};
 nwr["name"]["man_made"~"^(tower|chimney|lighthouse|monument)$"]{bb};
 nwr["name"]["place"="square"]{bb};
 nwr["name"]["leisure"~"^(park|stadium)$"]{bb};
);
out center tags;'''


def q_water(wb):
    bb = '(%.5f,%.5f,%.5f,%.5f)' % wb
    return f'[out:json][timeout:180];\n(\n relation["natural"~"^(water|bay|strait)$"]{bb};\n relation["waterway"="riverbank"]{bb};\n);\nout geom;'


def q_coast(wb):
    bb = '(%.5f,%.5f,%.5f,%.5f)' % wb
    return f'[out:json][timeout:180];\nway["natural"="coastline"]{bb};\nout geom;'


# ------------------------------------------------------------------ polite network layer
_net = threading.Lock(); _last = [0.0]; _mirror = [0]
MIN_GAP = 1.6


class Heavy(Exception):
    pass


def post(query, tries=6):
    data = urllib.parse.urlencode({'data': query}).encode()
    last = None
    for k in range(tries):
        with _net:                         # global request spacing
            wait = _last[0] + MIN_GAP - time.time()
            if wait > 0: time.sleep(wait)
            _last[0] = time.time()
        url = MIRRORS[_mirror[0] % len(MIRRORS)]
        try:
            req = urllib.request.Request(url, data=data, headers={'User-Agent': 'aiworld-viewer-osm-fetch/2.0 (hobby project)'})
            with urllib.request.urlopen(req, timeout=300) as r:
                txt = r.read().decode('utf-8')
            if txt.lstrip().startswith('{'):
                j = json.loads(txt)
                if 'remark' in j and not j.get('elements'):
                    raise Heavy(j['remark'])
                return txt
            raise RuntimeError('non-json answer: ' + txt[:160].replace('\n', ' '))
        except Heavy as ex:
            last = ex
            print('  heavy/timeout:', str(ex)[:100], flush=True)
            if k >= 1: raise
            time.sleep(10)
        except Exception as ex:
            last = ex
            print('  retry', k + 1, url.split('/')[2], str(ex)[:100], flush=True)
            if k >= 3: _mirror[0] += 1       # stay on the primary mirror for the first failures, then fall over to the others
            time.sleep(min(8 * (k + 1), 40))
    raise Heavy('giving up: %s' % last)


def fetch_cached(cache, name, query):
    path = os.path.join(cache, name + '.json')
    if os.path.exists(path) and os.path.getsize(path) > 60: return 'cached'
    t = time.time(); txt = post(query)
    with open(path, 'w') as f: f.write(txt)
    return '%.0fs %d KB' % (time.time() - t, len(txt) // 1024)


def split4(b):
    s, w, n, e = b; ms, mw = (s + n) / 2, (w + e) / 2
    return [(ms, w, n, mw), (ms, mw, n, e), (s, w, ms, mw), (s, mw, ms, e)]  # NW, NE, SW, SE


def fetch_piece(cache, name, b, kind, depth=0):
    try:
        qf = q_bld if kind == 'bld' else q_rest
        msg = fetch_cached(cache, '%s-%s' % (name, kind), qf(b))
        print(' ', name, kind, msg, flush=True)
    except Heavy as ex:
        if depth >= 2: raise SystemExit('tile %s too heavy even split: %s' % (name, ex))
        print('  splitting', name, kind, flush=True)
        for i, sb in enumerate(split4(b)):
            fetch_piece(cache, '%s.%d' % (name, i), sb, kind, depth + 1)


def fetch(cid):
    g = Geo(cid); os.makedirs(g.cache, exist_ok=True)
    print('city', cid, 'bbox', [round(v, 5) for v in (g.S, g.W, g.N, g.E)], 'grid', g.cols, 'x', g.rows, '= %.1f x %.1f km' % (g.wkm, g.hkm), flush=True)
    wb = g.water_bbox()
    for name, q in (('water-rel', q_water(wb)), ('coast', q_coast(wb))):
        try: print(' ', name, fetch_cached(g.cache, name, q), flush=True)
        except Heavy as ex: print('  ', name, 'FAILED', ex, flush=True)
    jobs = [(('%d_%d' % (c, r)), b) for c, r, b in g.tiles()]
    def one(job):
        name, b = job
        for kind in ('bld', 'rest'): fetch_piece(g.cache, name, b, kind)
    with ThreadPoolExecutor(2) as ex: list(ex.map(one, jobs))
    print('fetch done', cid, flush=True)


# ------------------------------------------------------------------ packing helpers
def q10(v): return int(round(v * 10))


def simplify(pts, tol=0.6):
    if len(pts) < 4: return pts
    out = [pts[0]]
    for p in pts[1:-1]:
        l = out[-1]
        if (p[0] - l[0]) ** 2 + (p[1] - l[1]) ** 2 > tol * tol: out.append(p)
    out.append(pts[-1])
    return out


def delta(pts):
    r = []; px = pz = 0
    for x, z in pts:
        ix, iz = q10(x), q10(z); r += [ix - px, iz - pz]; px, pz = ix, iz
    return r


def stitch(segs, eps=0.2):
    segs = [list(s) for s in segs if len(s) > 1]
    rings, opens = [], []
    key = lambda p: (round(p[0] / eps), round(p[1] / eps))
    while segs:
        cur = segs.pop(); changed = True
        while changed and key(cur[0]) != key(cur[-1]):
            changed = False
            for i, s in enumerate(segs):
                if key(s[0]) == key(cur[-1]): cur += s[1:]
                elif key(s[-1]) == key(cur[-1]): cur += s[::-1][1:]
                elif key(s[-1]) == key(cur[0]): cur = s[:-1] + cur
                elif key(s[0]) == key(cur[0]): cur = s[::-1][:-1] + cur
                else: continue
                segs.pop(i); changed = True; break
        (rings if key(cur[0]) == key(cur[-1]) and len(cur) > 3 else opens).append(cur)
    return rings, opens


def num(s):
    """OSM numeric tag -> float metres (handles '12', '12.5 m', '40 ft', "40'", '12;14'); 0 if unusable"""
    if not s: return 0.0
    m = re.match(r'\s*(-?\d+(?:[.,]\d+)?)\s*(m|ft|feet|\')?', str(s).split(';')[0])
    if not m: return 0.0
    v = float(m.group(1).replace(',', '.'))
    if m.group(2) in ('ft', 'feet', "'"): v *= 0.3048
    return v if v > 0 else 0.0


def area2(pts):
    a = 0
    for i in range(len(pts)):
        p, q = pts[i], pts[(i + 1) % len(pts)]; a += p[0] * q[1] - q[0] * p[1]
    return a / 2


def inpoly(x, z, ring):
    c = False; j = len(ring) - 1
    for i in range(len(ring)):
        a, b = ring[i], ring[j]
        if (a[1] > z) != (b[1] > z) and x < (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1]) + a[0]: c = not c
        j = i
    return c


# ------------------------------------------------------------------ coastline -> sea polygons
def coast_polygons(coast, wb):
    """coast: Overpass answer; wb=(S,W,N,E). Returns (sea rings, island rings) as lists of (lat, lon)."""
    S, W, N, E = wb
    ways = [[(g['lat'], g['lon']) for g in el['geometry']] for el in coast.get('elements', []) if el['type'] == 'way' and el.get('geometry')]
    if not ways: return [], [], []
    # join along direction (end of one == start of next)
    starts = {}
    for i, w in enumerate(ways): starts.setdefault(w[0], []).append(i)
    used = set(); chains = []
    for i, w in enumerate(ways):
        if i in used: continue
        # walk back to the true beginning of the chain
        first = i; seen = {i}
        while True:
            prev = [j for j, v in enumerate(ways) if v[-1] == ways[first][0] and j not in seen and j not in used]
            if not prev: break
            first = prev[0]; seen.add(first)
        cur = list(ways[first]); used.add(first); nxt = first
        while cur[0] != cur[-1]:
            cand = [j for j in starts.get(cur[-1], []) if j not in used]
            if not cand: break
            nxt = cand[0]; used.add(nxt); cur += ways[nxt][1:]
        chains.append(cur)
        for j in seen: used.add(j)
    W_, H_ = E - W, N - S; P = 2 * (W_ + H_)

    def clipseg(a, b):  # Liang-Barsky in (lon=x, lat=y)
        x0, y0, x1, y1 = a[1], a[0], b[1], b[0]; dx, dy = x1 - x0, y1 - y0; t0, t1 = 0.0, 1.0
        for p, q in ((-dx, x0 - W), (dx, E - x0), (-dy, y0 - S), (dy, N - y0)):
            if p == 0:
                if q < 0: return None
            else:
                r = q / p
                if p < 0:
                    if r > t1: return None
                    t0 = max(t0, r)
                else:
                    if r < t0: return None
                    t1 = min(t1, r)
        return t0, t1

    def at(a, b, t): return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

    def inside(p): return S <= p[0] <= N and W <= p[1] <= E

    runs, islands, lakes = [], [], []
    for ch in chains:
        closed = ch[0] == ch[-1]
        if closed and all(inside(p) for p in ch):
            (islands if area2([(p[1], p[0]) for p in ch[:-1]]) > 0 else lakes).append(ch[:-1]); continue
        if closed:  # rotate so that we start outside
            k = next((i for i, p in enumerate(ch) if not inside(p)), None)
            if k is not None: ch = ch[k:-1] + ch[:k + 1]
        cur = None
        for a, b in zip(ch, ch[1:]):
            r = clipseg(a, b)
            if r is None:
                if cur: runs.append(cur); cur = None
                continue
            t0, t1 = r; pa = at(a, b, t0) if t0 > 0 else a; pb = at(a, b, t1) if t1 < 1 else b
            if t0 > 0 and cur: runs.append(cur); cur = None
            if cur is None: cur = [pa]
            cur.append(pb)
            if t1 < 1: runs.append(cur); cur = None
        if cur: runs.append(cur)
    runs = [r for r in runs if len(r) >= 2]

    def sp(p):  # clockwise perimeter parameter from the top-left corner
        lat, lon = p; e = 1e-9 * max(1, abs(lat) + abs(lon))
        if abs(lat - N) < e + 1e-7: return lon - W
        if abs(lon - E) < e + 1e-7: return W_ + (N - lat)
        if abs(lat - S) < e + 1e-7: return W_ + H_ + (E - lon)
        return 2 * W_ + H_ + (lat - S)
    corners = [(N, W, 0.0), (N, E, W_), (S, E, W_ + H_), (S, W, 2 * W_ + H_)]
    seas = []
    if runs:
        info = [(sp(r[0]), sp(r[-1])) for r in runs]; done = set()
        for i0 in range(len(runs)):
            if i0 in done: continue
            poly = []; i = i0; guard = 0
            while i not in done and guard < 200:
                guard += 1; done.add(i); poly += runs[i]
                se = info[i][1]
                # next start clockwise from the end
                best, bd = None, 1e18
                for j in range(len(runs)):
                    d = (info[j][0] - se) % P
                    if d < bd: bd, best = d, j
                # corners between se and the next start
                for cl, cn, cs in sorted(corners, key=lambda c: (c[2] - se) % P):
                    if 0 < (cs - se) % P < bd: poly.append((cl, cn))
                i = best
                if i == i0: break
            if len(poly) >= 3: seas.append(poly)
    return seas, islands, lakes


# ------------------------------------------------------------------ the packer
THIN_ROAD_DROP = {1: {'footway', 'path', 'steps', 'track', 'cycleway'}, 2: {'footway', 'path', 'steps', 'track', 'cycleway', 'bridleway'}, 3: {'footway', 'path', 'steps', 'track', 'cycleway', 'bridleway', 'service'}}


def load_pieces(g, c, r, kind):
    out = []
    pat = re.compile(r'^%d_%d(\.\d)*-%s\.json$' % (c, r, kind))
    if not os.path.isdir(g.cache): return out
    for f in sorted(os.listdir(g.cache)):
        if pat.match(f):
            try: out.append(json.load(open(os.path.join(g.cache, f))))
            except Exception as ex: print('  bad cache file', f, ex)
    return out


def pack(cid, thin=0):
    g = Geo(cid); proj = g.proj
    os.makedirs(g.out, exist_ok=True)
    for f in os.listdir(g.out):
        if f.endswith('.json'): os.remove(os.path.join(g.out, f))
    ring_pts = lambda geom: [proj(p['lat'], p['lon']) for p in geom if p]
    def runs(geom):
        out, cur = [], []
        for p in geom:
            if p: cur.append(proj(p['lat'], p['lon']))
            elif cur: out.append(cur); cur = []
        if cur: out.append(cur)
        return out
    far = lambda x, z, d: x * x + z * z > d * d
    # ---- water: relations (unclipped) + sea polygons from the coastline
    wat = []
    wp = os.path.join(g.cache, 'water-rel.json')
    if os.path.exists(wp):
        for el in json.load(open(wp))['elements']:
            if el['type'] != 'relation': continue
            outs = [ring_pts(m['geometry']) for m in el.get('members', []) if m['type'] == 'way' and m['role'] == 'outer' and m.get('geometry')]
            ins = [ring_pts(m['geometry']) for m in el.get('members', []) if m['type'] == 'way' and m['role'] == 'inner' and m.get('geometry')]
            for role, segs in ((0, outs), (1, ins)):
                rings, opens = stitch(segs)
                for rg in rings + opens:
                    rg = simplify(rg, 2.5)
                    if len(rg) >= 3: wat.append([role, el.get('tags', {}).get('name', '')[:20]] + delta(rg))
    cp = os.path.join(g.cache, 'coast.json'); nsea = 0
    if os.path.exists(cp):
        seas, islands, lakes = coast_polygons(json.load(open(cp)), g.water_bbox())
        for poly in seas:
            rg = simplify([proj(a, b) for a, b in poly], 2.5)
            if len(rg) >= 3: wat.append([0, 'sea'] + delta(rg)); nsea += 1
        for poly in lakes:
            rg = simplify([proj(a, b) for a, b in poly], 2.5)
            if len(rg) >= 3: wat.append([0, 'sea'] + delta(rg))
        for poly in islands:
            rg = simplify([proj(a, b) for a, b in poly], 1.5)
            if len(rg) >= 3: wat.append([1, 'island'] + delta(rg))
    wpath = os.path.join(g.out, 'water.json')
    json.dump(wat, open(wpath, 'w'), separators=(',', ':'))
    tot = os.path.getsize(wpath)
    print(cid, 'water rings', len(wat), '(sea polygons %d)' % nsea, tot // 1024, 'KB', flush=True)

    # ---- pass 1: read everything, tile by tile
    seen = set(); tilelist = []; ntree = [0]
    for c, r, b in g.tiles():
        s, w, n, e = b
        bx0, bz1 = proj(s, w); bx1, bz0 = proj(n, e)
        tile = {'c': c, 'r': r, 'bounds': [round(v) for v in [min(bx0, bx1), max(bx0, bx1), min(bz0, bz1), max(bz0, bz1)]], 'b': [], 'h': [], 'a': [], 't': [], 'p': []}
        parts = []
        bjs = load_pieces(g, c, r, 'bld')
        for bj in bjs:
            for el in bj['elements']:
                if el['type'] != 'way' or 'geometry' not in el: continue
                if ('w', el['id']) in seen: continue
                seen.add(('w', el['id']))
                t = el.get('tags', {})
                is_part = 'building:part' in t and 'building' not in t
                pts = ring_pts(el['geometry'])
                if len(pts) > 1 and pts[0] == pts[-1]: pts = pts[:-1]
                if len(pts) < 3: continue
                ar = abs(area2(pts))
                if thin >= 1 and ar < (14 if thin == 1 else 20) and not t.get('name'): continue
                if thin >= 3 and far(*pts[0], 1500) and ar < 40: continue
                pts = simplify(pts, 0.35 if thin < 2 else 0.6)
                if len(pts) < 3: continue
                hv = num(t.get('height') or t.get('building:height'))
                lv = num(t.get('building:levels'))
                mh = num(t.get('min_height'))
                if not mh and t.get('building:min_level'): mh = num(t.get('building:min_level')) * 3.0
                bt = t.get('building', 'yes') if not is_part else (t.get('building:part') if t.get('building:part') not in ('yes', None) else 'yes')
                amen = t.get('amenity') or t.get('shop') or t.get('tourism') or ''
                try: sy = int(str(t.get('start_date', '0'))[:4])
                except Exception: sy = 0
                nm = '' if (thin >= 2 and far(*pts[0], 1200)) else t.get('name', '')[:40]
                rec = [int(hv * 10), int(lv * 10), bt, amen, sy, t.get('roof:shape', ''), nm, int(mh * 10) if mh else 0, t.get('building:colour', ''), t.get('roof:colour', '')] + delta(pts)
                if is_part: parts.append((pts, ar, rec))
                else: tile['b'].append((pts, ar, rec))
        tile['_parts'] = parts
        # rest
        rjs = load_pieces(g, c, r, 'rest')
        for rj in rjs:
            for el in rj['elements']:
                t = el.get('tags', {})
                if el['type'] == 'node' and not t:
                    x, z = proj(el['lat'], el['lon']); ntree[0] += 1
                    if thin >= 1 and far(x, z, 1200) and ntree[0] % (2 if thin >= 2 else 3) == 1: continue
                    tile['t'] += [q10(x), q10(z)]; continue
                key = (el['type'][0], el['id'])
                clipped = el['type'] == 'way' and 'geometry' in el and any(p is None for p in el['geometry'])
                if key in seen and el['type'] != 'node' and not clipped and not t.get('name'): continue
                if el['type'] != 'node' and not clipped: seen.add(key)
                if t.get('natural') == 'tree' or t.get('natural') == 'coastline': continue
                hw = t.get('highway'); rw = t.get('railway')
                if el['type'] == 'way' and 'geometry' in el and (hw or rw):
                    if hw in ('proposed', 'construction', 'elevator', 'corridor', 'bus_stop', 'platform', 'street_lamp', 'crossing'): continue
                    if thin and hw in THIN_ROAD_DROP.get(thin, ()):
                        r0 = runs(el['geometry'])
                        if thin >= 2 or (r0 and far(*r0[0][0], 900)): continue
                    try: lay = int(t.get('layer', '0'))
                    except Exception: lay = 0
                    br = 1 if t.get('bridge') not in (None, 'no') else 0
                    tn = 1 if t.get('tunnel') not in (None, 'no') else 0
                    try: lanes = int(t.get('lanes', '0'))
                    except Exception: lanes = 0
                    wd = num(t.get('width'))
                    for run in runs(el['geometry']):
                        pts = simplify(run, 0.8 if thin < 2 else 1.4)
                        if len(pts) < 2: continue
                        tile['h'].append([hw or ('rw:' + rw), lay, br, tn, lanes, int(wd * 10), t.get('name', '')[:36], 1 if t.get('oneway') == 'yes' else 0, t.get('surface', '')[:8]] + delta(pts))
                    continue
                kind = None
                if t.get('natural') == 'water' or t.get('waterway') in ('riverbank', 'river', 'canal', 'dock'): kind = 'water'
                elif t.get('natural') in ('wood',) or t.get('landuse') == 'forest': kind = 'forest'
                elif t.get('natural') in ('scrub', 'grassland', 'wetland', 'beach', 'sand'): kind = t['natural']
                elif t.get('leisure') in ('park', 'garden', 'common', 'nature_reserve') or t.get('landuse') in ('grass', 'meadow', 'recreation_ground', 'village_green'): kind = 'park'
                elif t.get('leisure') in ('pitch', 'stadium', 'sports_centre', 'playground', 'swimming_pool', 'marina'): kind = 'sport' if t.get('leisure') != 'swimming_pool' else 'water'
                elif t.get('landuse') in ('cemetery',) or t.get('amenity') == 'grave_yard': kind = 'cemetery'
                elif t.get('landuse') in ('residential', 'commercial', 'retail', 'industrial', 'railway', 'garages', 'construction', 'brownfield', 'religious', 'allotments', 'farmland', 'education'): kind = 'lu:' + t['landuse']
                elif t.get('amenity') == 'parking': kind = 'parking'
                elif t.get('man_made') in ('pier',): kind = 'pier'
                elif t.get('man_made') == 'bridge': kind = 'bridgearea'
                if el['type'] == 'way' and 'geometry' in el and (kind or t.get('waterway') in ('river', 'canal')):
                    if not kind: continue
                    if kind == 'water' and t.get('natural') != 'water' and t.get('waterway') != 'riverbank': continue
                    pts = simplify(ring_pts(el['geometry']), 1.0 if thin < 3 else 2.0)
                    if len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 0.3 and abs(pts[0][1] - pts[-1][1]) < 0.3: pts = pts[:-1]
                    if len(pts) < 3: continue
                    tile['a'].append([kind, 0] + delta(pts))
                elif el['type'] == 'relation' and kind and kind != 'water' and el.get('members'):
                    outs = [ring_pts(m['geometry']) for m in el.get('members', []) if m.get('type') == 'way' and m.get('role') == 'outer' and m.get('geometry')]
                    ins = [ring_pts(m['geometry']) for m in el.get('members', []) if m.get('type') == 'way' and m.get('role') == 'inner' and m.get('geometry')]
                    for role, segs in ((0, outs), (1, ins)):
                        rings, opens = stitch(segs)
                        for rg in rings:
                            rg = simplify(rg, 1.0)[:-1]
                            if len(rg) >= 3: tile['a'].append([kind, role] + delta(rg))
                        for oc in opens:
                            oc = simplify(oc, 1.0)
                            if len(oc) >= 2: tile['a'].append([kind, 2 + role] + delta(oc))
                if t.get('name') and el['type'] in ('node', 'way', 'relation'):
                    if el['type'] == 'node': lat, lon = el['lat'], el['lon']
                    else:
                        c0 = el.get('center') or ({'lat': (el['bounds']['minlat'] + el['bounds']['maxlat']) / 2, 'lon': (el['bounds']['minlon'] + el['bounds']['maxlon']) / 2} if 'bounds' in el else None)
                        if not c0: continue
                        lat, lon = c0['lat'], c0['lon']
                    cls = t.get('tourism') and 'to:' + t['tourism'] or t.get('historic') and 'hi:' + t['historic'] or t.get('man_made') and 'mm:' + t['man_made'] or t.get('place') and 'pl:' + t['place'] or t.get('leisure') and 'le:' + t['leisure'] or ''
                    if not cls: continue
                    x, z = proj(lat, lon)
                    tile['p'].append([q10(x), q10(z), cls, t.get('name', '')[:48], t.get('name:en', '')[:48], t.get('religion', '')[:4], t.get('denomination', '')[:6]])
        tilelist.append(tile)

    # ---- building:part vs outline: an outline that is mostly covered by parts is dropped
    grid = {}; allparts = []
    for tile in tilelist:
        for pts, ar, rec in tile['_parts']:
            cx = sum(p[0] for p in pts) / len(pts); cz = sum(p[1] for p in pts) / len(pts)
            allparts.append((cx, cz, ar)); grid.setdefault((int(cx // 60), int(cz // 60)), []).append((cx, cz, ar))
    dropped = 0
    for tile in tilelist:
        keep = []
        for pts, ar, rec in tile['b']:
            xs = [p[0] for p in pts]; zs = [p[1] for p in pts]
            cov = 0.0
            for gx in range(int(min(xs) // 60), int(max(xs) // 60) + 1):
                for gz in range(int(min(zs) // 60), int(max(zs) // 60) + 1):
                    for cx, cz, pa in grid.get((gx, gz), ()):
                        if min(xs) <= cx <= max(xs) and min(zs) <= cz <= max(zs) and inpoly(cx, cz, pts): cov += pa
            if ar > 30 and cov >= 0.55 * ar: dropped += 1; continue
            keep.append((pts, ar, rec))
        tile['b'] = keep
    nparts = len(allparts)

    # ---- landmark snapping corpus + output
    corpus = []
    total = tot; index = {'origin': [g.lat0, g.lon0], 'tiles': []}; stats = {'buildings': 0, 'roads': 0, 'trees': 0, 'areas': 0}
    for tile in tilelist:
        c, r = tile['c'], tile['r']
        brecs = [rec for _, _, rec in tile['b']] + [rec for _, _, rec in tile['_parts']]
        for pts, ar, rec in tile['b'] + tile['_parts']:
            if rec[6]:
                cx = sum(p[0] for p in pts) / len(pts); cz = sum(p[1] for p in pts) / len(pts); corpus.append((rec[6], '', cx, cz, ar))
        for p in tile['p']: corpus.append((p[3], p[4], p[0] / 10, p[1] / 10, 0))
        tile['b'] = brecs; del tile['_parts']
        tt = tile['t']; tile['t'] = []; px = pz = 0
        for i in range(0, len(tt), 2):
            tile['t'] += [tt[i] - px, tt[i + 1] - pz]; px, pz = tt[i], tt[i + 1]
        path = os.path.join(g.out, '%d_%d.json' % (c, r))
        with open(path, 'w') as f: json.dump(tile, f, ensure_ascii=False, separators=(',', ':'))
        sz = os.path.getsize(path); total += sz
        for k, n_ in (('buildings', len(tile['b'])), ('roads', len(tile['h'])), ('trees', len(tile['t']) // 2), ('areas', len(tile['a']))): stats[k] += n_
        index['tiles'].append({'c': c, 'r': r, 'bounds': tile['bounds'], 'n': [len(tile['b']), len(tile['h']), len(tile['a']), len(tile['t']) // 2, len(tile['p'])], 'bytes': sz})
        print(' ', c, r, 'bld', len(tile['b']), 'hw', len(tile['h']), 'area', len(tile['a']), 'trees', len(tile['t']) // 2, 'poi', len(tile['p']), sz // 1024, 'KB', flush=True)
    index['cols'], index['rows'] = g.cols, g.rows
    index['k'] = [g.kx, g.kz]
    xs = [t['bounds'][0] for t in index['tiles']] + [t['bounds'][1] for t in index['tiles']]; zs = [t['bounds'][2] for t in index['tiles']] + [t['bounds'][3] for t in index['tiles']]
    index['bounds'] = [min(xs), max(xs), min(zs), max(zs)]
    index['bytes'] = total; index['thin'] = thin; index['stats'] = stats
    print('%s total %d KB (thin=%d) buildings %d (parts %d, outlines dropped %d)' % (cid, total // 1024, thin, stats['buildings'], nparts, dropped), flush=True)
    if total > BUDGET and thin < 3:
        print('over budget (%d KB) -> repack thinner' % (BUDGET // 1024), flush=True)
        return pack(cid, thin + 1)

    # ---- landmarks: snap hints to real OSM features by name
    lms = []
    for h in g.cfg.get('landmarks', []):
        lat, lon = h['ll']; x0, z0 = proj(lat, lon); found = False; best = None
        if h.get('q'):
            rx = re.compile(h['q'], re.I)
            bd = 700 ** 2
            for nm, nme, x, z, ar in corpus:
                if rx.search(nm or '') or rx.search(nme or ''):
                    d = (x - x0) ** 2 + (z - z0) ** 2
                    if d < bd: bd = d; best = (x, z)
        if best: lat, lon = g.unproj(*best); found = True
        o = dict(h); o['ll'] = [round(lat, 6), round(lon, 6)]; o['snap'] = found; o.pop('q', None); lms.append(o)
    print(' landmarks snapped to OSM:', ', '.join('%s%s' % (l['n'], '' if l['snap'] else '(hint)') for l in lms), flush=True)
    index['landmarks'] = lms
    json.dump(index, open(os.path.join(g.out, 'index.json'), 'w'), ensure_ascii=False, separators=(',', ':'))
    write_cities_index()
    return index


def write_cities_index():
    out = []
    for cid, cfg in CITIES.items():
        p = os.path.join(OUT_ROOT, cid, 'index.json')
        if not os.path.exists(p): continue
        ix = json.load(open(p)); g = Geo(cid)
        b = ix['bounds']
        out.append({
            'id': cid, 'name': cfg['name'], 'name_en': cfg.get('name_en', ''), 'country': cfg.get('country', ''),
            'centre': cfg['centre'], 'extent_km': [round((b[1] - b[0]) / 1000, 1), round((b[3] - b[2]) / 1000, 1)],
            'origin': [g.lat0, g.lon0], 'index': 'data/city/%s/index.json' % cid, 'bytes': ix['bytes'],
            'sun_lat': cfg.get('lat_sun', cfg['centre'][0]), 'style': cfg.get('style', 'central'), 'domes': cfg.get('domes', 'copper'),
            'terrain': cfg.get('terrain', 'hills'), 'hills': cfg.get('hills', []), 'lc_box': cfg.get('lc_box'),
            'h_mul': cfg.get('h_mul', 1), 'hmax': cfg.get('hmax', 200), 'skyline': cfg.get('skyline'), 'note': cfg.get('note', ''),
            'presets': cfg.get('presets', []), 'landmarks': ix.get('landmarks', cfg.get('landmarks', [])),
            'landmark_names': [l['n'] for l in cfg.get('landmarks', []) if l.get('big')],
            'stats': ix.get('stats', {}),
        })
    os.makedirs(os.path.dirname(INDEX_PATH), exist_ok=True)
    json.dump({'default': 'kyiv', 'cities': out}, open(INDEX_PATH, 'w'), ensure_ascii=False, indent=1)
    print('cities.json:', [c['id'] for c in out], flush=True)


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a: raise SystemExit(__doc__)
    if a[0] == 'index': write_cities_index(); sys.exit(0)
    cid = a[0]; cmd = a[1] if len(a) > 1 else 'all'
    if cid not in CITIES: raise SystemExit('unknown city %s; known: %s' % (cid, ', '.join(CITIES)))
    if cmd in ('fetch', 'all'): fetch(cid)
    if cmd in ('pack', 'all'): pack(cid)
