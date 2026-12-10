#!/usr/bin/env python3
"""Fetch a large slice of central Kyiv from OpenStreetMap (Overpass) in tiles and pack it
into compact JSON tiles for viewer/real.js.

README (reproducible, exact queries)
====================================
Area:  lat 50.428 .. 50.464, lon 30.490 .. 30.592   (~7.2 x 4.0 km, Dnipro + Trukhaniv island + left bank)
Grid:  4 columns x 3 rows of tiles + two extra strips r=3 (lat 50.464..50.4715, Kontraktova) and r=4 (50.4215..50.428, Motherland monument).
Mirror: https://maps.mail.ru/osm/tools/overpass/api/interpreter  (POST form field `data`)

Per tile two queries are sent (S,W,N,E = tile bbox), raw answers cached in
  /tmp/claude-0/s/521126245532/scratchpad/osm-cache/<tile>-{bld,rest}.json

  [bld]  [out:json][timeout:90];
         way["building"](S,W,N,E); out geom tags;

  [rest] [out:json][timeout:120];
         ( way["highway"](S,W,N,E);
           way["railway"~"^(tram|rail|subway|light_rail|funicular)$"](S,W,N,E);
           way["man_made"~"^(pier|bridge)$"](S,W,N,E);
           way["natural"~"^(water|wood|scrub|grassland|wetland|beach|sand|coastline)$"](S,W,N,E);
           way["waterway"~"^(riverbank|river|canal|dock)$"](S,W,N,E);
           way["landuse"](S,W,N,E);
           way["leisure"~"^(park|garden|pitch|playground|stadium|sports_centre|common|nature_reserve|swimming_pool|marina)$"](S,W,N,E);
           way["amenity"~"^(parking|grave_yard)$"](S,W,N,E);
           relation["natural"~"^(water|wood|wetland|beach)$"](S,W,N,E);
           relation["waterway"="riverbank"](S,W,N,E);
           relation["landuse"~"^(forest|grass|recreation_ground|cemetery|meadow)$"](S,W,N,E);
           relation["leisure"~"^(park|garden)$"](S,W,N,E);
         ); out geom(S,W,N,E) tags;
         node["natural"="tree"](S,W,N,E); out skel;
         nwr["name"]["shop"](S,W,N,E); nwr["name"]["amenity"](S,W,N,E); nwr["name"]["tourism"](S,W,N,E);
         nwr["name"]["historic"](S,W,N,E); nwr["name"]["man_made"~"^(tower|chimney|lighthouse|monument)$"](S,W,N,E);
         nwr["name"]["place"="square"](S,W,N,E); nwr["name"]["leisure"~"^(park|stadium)$"](S,W,N,E);
         (...all unioned...) out center tags;

Then `pack` merges the tiles into viewer/data/city/<col>_<row>.json (compact: quantised int
coords in decimetres relative to the local origin, tags reduced to what the renderer uses)
plus viewer/data/city/index.json.

Usage:  python3 scripts/fetch_osm_tiles.py fetch      # download (cached, polite, retrying)
        python3 scripts/fetch_osm_tiles.py pack       # build viewer/data/city/*
"""
import json, math, os, sys, time, urllib.request, urllib.parse, threading
from concurrent.futures import ThreadPoolExecutor

MIRROR = 'https://maps.mail.ru/osm/tools/overpass/api/interpreter'
S0, N0, W0, E0 = 50.428, 50.464, 30.490, 30.592
COLS, ROWS = 4, 3
CACHE = '/tmp/claude-0/s/521126245532/scratchpad/osm-cache'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'viewer', 'data', 'city')
LAT0, LON0 = 50.446, 30.541          # local origin of the packed data (metres east/south)
KX = 111320 * math.cos(math.radians(LAT0)); KZ = 110950.0


EXTRA = [(3, 50.464, 50.4715), (4, 50.4215, 50.428)]  # north (Kontraktova sq.) and south (Motherland monument) strips, same columns


def tiles():
    for r, sl, nl in EXTRA:
        for c in range(COLS):
            w = W0 + (E0 - W0) * c / COLS; e = W0 + (E0 - W0) * (c + 1) / COLS
            yield c, r, (sl, w, nl, e)
    for r in range(ROWS):
        for c in range(COLS):
            w = W0 + (E0 - W0) * c / COLS; e = W0 + (E0 - W0) * (c + 1) / COLS
            n = N0 - (N0 - S0) * r / ROWS; s = N0 - (N0 - S0) * (r + 1) / ROWS
            yield c, r, (s, w, n, e)


def q_bld(b):
    bb = '%.5f,%.5f,%.5f,%.5f' % b
    return '[out:json][timeout:90];\nway["building"](%s);\nout geom tags;' % bb


def q_rest(b):
    bb = '(%.5f,%.5f,%.5f,%.5f)' % b
    bbo = '%.5f,%.5f,%.5f,%.5f' % b
    return f'''[out:json][timeout:120];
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
 nwr["name"]["shop"]{bb};
 nwr["name"]["amenity"]{bb};
 nwr["name"]["tourism"]{bb};
 nwr["name"]["historic"]{bb};
 nwr["name"]["man_made"~"^(tower|chimney|lighthouse|monument)$"]{bb};
 nwr["name"]["place"="square"]{bb};
 nwr["name"]["leisure"~"^(park|stadium)$"]{bb};
);
out center tags;'''


def post(query, tries=6):
    data = urllib.parse.urlencode({'data': query}).encode()
    for k in range(tries):
        try:
            req = urllib.request.Request(MIRROR, data=data, headers={'User-Agent': 'aiworld-viewer-osm-fetch/1.0'})
            with urllib.request.urlopen(req, timeout=180) as r:
                txt = r.read().decode('utf-8')
            if txt.lstrip().startswith('{'):
                j = json.loads(txt)
                if 'remark' in j and not j.get('elements'):
                    raise RuntimeError(j['remark'])
                return txt
            raise RuntimeError('non-json answer: ' + txt[:120])
        except Exception as ex:
            wait = 8 * (k + 1)
            print('  retry', k + 1, ex, 'sleep', wait, flush=True)
            time.sleep(wait)
    raise SystemExit('giving up')


lock = threading.Lock()


def fetch_one(job):
    name, query = job
    path = os.path.join(CACHE, name + '.json')
    if os.path.exists(path) and os.path.getsize(path) > 100:
        return name, 'cached'
    t = time.time()
    txt = post(query)
    with open(path, 'w') as f:
        f.write(txt)
    time.sleep(3)  # politeness gap per worker
    return name, '%.1fs %d KB' % (time.time() - t, len(txt) // 1024)


def fetch():
    os.makedirs(CACHE, exist_ok=True)
    jobs = []
    for c, r, b in tiles():
        jobs.append(('%d_%d-bld' % (c, r), q_bld(b)))
        jobs.append(('%d_%d-rest' % (c, r), q_rest(b)))
    jobs.append(('water-rel', '[out:json][timeout:120];\n(relation["natural"="water"](50.4215,30.490,50.4715,30.592);relation["waterway"="riverbank"](50.4215,30.490,50.4715,30.592););\nout geom;'))
    with ThreadPoolExecutor(3) as ex:
        for name, msg in ex.map(fetch_one, jobs):
            print(name, msg, flush=True)


# ---------------------------------------------------------------- packing
def proj(lat, lon):
    return (lon - LON0) * KX, (lat - LAT0) * -KZ


def q(v):  # metres -> decimetres int
    return int(round(v * 10))


def ring_pts(geom):
    return [proj(g['lat'], g['lon']) for g in geom if g]


def runs(geom):
    """split an Overpass `out geom(bbox)` geometry (nodes outside the bbox are null) into contiguous runs"""
    out, cur = [], []
    for g in geom:
        if g: cur.append(proj(g['lat'], g['lon']))
        elif cur: out.append(cur); cur = []
    if cur: out.append(cur)
    return out


def simplify(pts, tol=0.6):
    if len(pts) < 4:
        return pts
    out = [pts[0]]
    for p in pts[1:-1]:
        l = out[-1]
        if (p[0] - l[0]) ** 2 + (p[1] - l[1]) ** 2 > tol * tol:
            out.append(p)
    out.append(pts[-1])
    return out


def flat(pts):
    r = []
    for x, z in pts:
        r += [q(x), q(z)]
    return r


def delta(pts):
    """flat int list of decimetres, delta-encoded (smaller JSON)"""
    r = []; px = pz = 0
    for x, z in pts:
        ix, iz = q(x), q(z)
        r += [ix - px, iz - pz]; px, pz = ix, iz
    return r


def stitch(segs, eps=0.2):
    """join open polylines (lists of (x,z)) into rings where endpoints match; return (closed rings, open chains)"""
    segs = [list(s) for s in segs if len(s) > 1]
    rings, opens = [], []
    key = lambda p: (round(p[0] / eps), round(p[1] / eps))
    while segs:
        cur = segs.pop()
        changed = True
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


def pack():
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if f.endswith('.json'): os.remove(os.path.join(OUT, f))
    seen = set()
    tot = 0
    index = {'origin': [LAT0, LON0], 'tiles': []}
    # ---- water relations (the Dnipro multipolygon etc.), unclipped, stitched into rings
    wj = json.load(open(os.path.join(CACHE, 'water-rel.json')))
    wat = []
    for el in wj['elements']:
        if el['type'] != 'relation': continue
        outs = [ring_pts(m['geometry']) for m in el['members'] if m['type'] == 'way' and m['role'] == 'outer' and m.get('geometry')]
        ins = [ring_pts(m['geometry']) for m in el['members'] if m['type'] == 'way' and m['role'] == 'inner' and m.get('geometry')]
        for role, segs in ((0, outs), (1, ins)):
            rings, opens = stitch(segs)
            for rg in rings + opens:
                rg = simplify(rg, 2.5)
                if len(rg) >= 3: wat.append([role, el['tags'].get('name', '')[:20]] + delta(rg))
    json.dump(wat, open(os.path.join(OUT, 'water.json'), 'w'), separators=(',', ':'))
    print('water rings', len(wat), os.path.getsize(os.path.join(OUT, 'water.json')) // 1024, 'KB')
    # global containers for the area layer (water/green are packed per tile too, rings stitched per tile)
    for c, r, b in tiles():
        s, w, n, e = b
        bx0, bz1 = proj(s, w); bx1, bz0 = proj(n, e)  # x0,z_south(max), x1, z_north(min)
        bounds = [min(bx0, bx1), max(bx0, bx1), min(bz0, bz1), max(bz0, bz1)]
        tile = {'c': c, 'r': r, 'bounds': [round(v) for v in bounds], 'b': [], 'h': [], 'a': [], 't': [], 'p': []}
        # buildings: [h*10, levels, kindcode, colour code, deltaPts...] ; kind strings kept compact
        try:
            bj = json.load(open(os.path.join(CACHE, '%d_%d-bld.json' % (c, r))))
        except Exception:
            bj = {'elements': []}
        for el in bj['elements']:
            if el['type'] != 'way' or 'geometry' not in el: continue
            if ('w', el['id']) in seen: continue
            seen.add(('w', el['id']))
            t = el.get('tags', {})
            pts = simplify(ring_pts(el['geometry']), 0.35)
            if len(pts) > 1 and pts[0] == pts[-1]: pts = pts[:-1]
            if len(pts) < 3: continue
            hh = t.get('height', '').replace(',', '.').replace('m', '').strip()
            try: hv = float(hh)
            except: hv = 0
            try: lv = float(t.get('building:levels', '0').replace(',', '.'))
            except: lv = 0
            ml = t.get('building:material', '') + t.get('building:colour', '')
            try: mh = float(t.get('min_height', '0'))
            except: mh = 0
            bt = t.get('building', 'yes')
            amen = t.get('amenity') or t.get('shop') or t.get('tourism') or ''
            sy = 0
            try: sy = int(str(t.get('start_date', '0'))[:4])
            except: sy = 0
            roof = t.get('roof:shape', '')
            tile['b'].append([int(hv * 10), int(lv * 10), bt, amen, sy, roof, t.get('name', '')[:40], int(mh * 10) if mh else 0, t.get('building:colour', ''), t.get('roof:colour', '')] + delta(pts))
        try:
            rj = json.load(open(os.path.join(CACHE, '%d_%d-rest.json' % (c, r))))
        except Exception:
            rj = {'elements': []}
        waterpieces = []   # (segs of way geometries) for relations
        for el in rj['elements']:
            t = el.get('tags', {})
            if el['type'] == 'node' and not t:
                tile['t'].append(q(proj(el['lat'], el['lon'])[0])); tile['t'].append(q(proj(el['lat'], el['lon'])[1])); continue
            key = (el['type'][0], el['id'])
            clipped = el['type'] == 'way' and 'geometry' in el and any(g is None for g in el['geometry'])
            if key in seen and el['type'] != 'node' and not clipped and not t.get('name'): continue
            if el['type'] != 'node' and not clipped: seen.add(key)
            if t.get('natural') == 'tree': continue
            hw = t.get('highway'); rw = t.get('railway')
            if el['type'] == 'way' and 'geometry' in el and (hw or rw):
                if hw in ('proposed', 'construction', 'elevator', 'corridor', 'bus_stop', 'platform', 'street_lamp', 'crossing') : continue
                try: lay = int(t.get('layer', '0'))
                except: lay = 0
                br = 1 if t.get('bridge') not in (None, 'no') else 0
                tn = 1 if (t.get('tunnel') not in (None, 'no')) else 0
                try: lanes = int(t.get('lanes', '0'))
                except: lanes = 0
                try: wd = float(t.get('width', '0').replace(',', '.').split()[0])
                except: wd = 0
                for run in runs(el['geometry']):
                    pts = simplify(run, 0.8)
                    if len(pts) < 2: continue
                    tile['h'].append([hw or ('rw:' + rw), lay, br, tn, lanes, int(wd * 10), t.get('name', '')[:36], 1 if t.get('oneway') == 'yes' else 0, t.get('surface', '')[:8]] + delta(pts))
                continue
            # areas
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
                pts = simplify(ring_pts(el['geometry']), 1.0)   # clipped ways: nulls dropped -> closed by a chord
                if len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 0.3 and abs(pts[0][1] - pts[-1][1]) < 0.3: pts = pts[:-1]
                if len(pts) < 3: continue
                tile['a'].append([kind, 0] + delta(pts))
            elif el['type'] == 'relation' and kind and kind != 'water' and el.get('members'):
                # outer/inner rings from members (geometry clipped to the tile)
                outs = [ring_pts(m['geometry']) for m in el.get('members', []) if m.get('type') == 'way' and m.get('role') == 'outer' and m.get('geometry')]
                ins = [ring_pts(m['geometry']) for m in el.get('members', []) if m.get('type') == 'way' and m.get('role') == 'inner' and m.get('geometry')]
                for role, segs in ((0, outs), (1, ins)):
                    rings, opens = stitch(segs)
                    for rg in rings:
                        rg = simplify(rg, 1.0)[:-1]
                        if len(rg) >= 3: tile['a'].append([kind, role] + delta(rg))
                    for oc in opens:  # open chain clipped by the tile edge: kept as role 2/3 for client-side closing
                        oc = simplify(oc, 1.0)
                        if len(oc) >= 2: tile['a'].append([kind, 2 + role] + delta(oc))
            # POIs
            if t.get('name') and el['type'] in ('node', 'way', 'relation'):
                if el['type'] == 'node': lat, lon = el['lat'], el['lon']
                else:
                    c0 = el.get('center') or ({'lat': (el['bounds']['minlat'] + el['bounds']['maxlat']) / 2, 'lon': (el['bounds']['minlon'] + el['bounds']['maxlon']) / 2} if 'bounds' in el else None)
                    if not c0: continue
                    lat, lon = c0['lat'], c0['lon']
                cls = t.get('shop') and 'shop:' + t['shop'] or t.get('amenity') and 'am:' + t['amenity'] or t.get('tourism') and 'to:' + t['tourism'] or t.get('historic') and 'hi:' + t['historic'] or t.get('man_made') and 'mm:' + t['man_made'] or t.get('place') and 'pl:' + t['place'] or t.get('leisure') and 'le:' + t['leisure'] or ''
                if not cls: continue
                x, z = proj(lat, lon)
                tile['p'].append([q(x), q(z), cls, t.get('name', '')[:48], t.get('name:en', '')[:48], t.get('religion', '')[:4], t.get('denomination', '')[:6]])
        # trees: delta-encode
        tt = tile['t']; tile['t'] = [] ; px = pz = 0
        for i in range(0, len(tt), 2):
            tile['t'] += [tt[i] - px, tt[i + 1] - pz]; px, pz = tt[i], tt[i + 1]
        path = os.path.join(OUT, '%d_%d.json' % (c, r))
        with open(path, 'w') as f: json.dump(tile, f, ensure_ascii=False, separators=(',', ':'))
        sz = os.path.getsize(path); tot += sz
        index['tiles'].append({'c': c, 'r': r, 'bounds': tile['bounds'], 'n': [len(tile['b']), len(tile['h']), len(tile['a']), len(tile['t']) // 2, len(tile['p'])], 'bytes': sz})
        print(c, r, 'bld', len(tile['b']), 'hw', len(tile['h']), 'area', len(tile['a']), 'trees', len(tile['t']) // 2, 'poi', len(tile['p']), sz // 1024, 'KB')
    index['cols'], index['rows'] = COLS, ROWS
    index['k'] = [KX, KZ]
    json.dump(index, open(os.path.join(OUT, 'index.json'), 'w'), separators=(',', ':'))
    print('total', tot // 1024, 'KB')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'fetch'
    {'fetch': fetch, 'pack': pack}[cmd]()
