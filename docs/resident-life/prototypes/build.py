"""Pack the illustrated prototypes with nine city centres from viewer/data."""
import pathlib as pl, json, base64
P = pl.Path
here = P(__file__).resolve().parent
root = here.parents[2] / 'viewer'
icons = (root / 'app/ui/icons.js').read_text(encoding='utf-8').replace('export const', 'const')
land = (root / 'land.js').read_text(encoding='utf-8').replace('export const', 'const')

def data(p):
    return json.loads(p.read_text(encoding='utf-8'))
cities = []
for c, n in zip(data(root / 'data/cities.json')['cities'], [124, 44, 63, 70, 34, 58, 50, 32, 25]):
    p = (root / c['index']).parent
    idx = data(p / 'index.json')
    tiles = [data(p / (str(t['c']) + '_' + str(t['r']) + '.json')) for t in idx['tiles'] if abs(t['bounds'][0]) < 3500 and t['bounds'][0] < 1000 and (t['bounds'][1] > -1100) and (t['bounds'][2] < 950) and (t['bounds'][3] > -950)]
    bds = []
    rs = []
    for t in tiles:
        for b in t['b']:
            if abs(b[10]) > 9000 or abs(b[11]) > 8100:
                continue
            x = z = 0
            pts = []
            for dx, dz in zip(b[10::2], b[11::2]):
                x += dx
                z += dz
                pts.append([round(x / 10), round(z / 10)])
            if len(pts) < 3 or abs(sum((a[0] * b1[1] - a[1] * b1[0] for a, b1 in zip(pts, pts[1:] + pts[:1])))) < 110:
                continue
            bds.append([round(min(90, b[0] / 10 or b[1] * 0.31 or 9 + abs(x) % 17)), pts])
        for r in t['h']:
            if r[0] not in ['primary', 'secondary', 'tertiary', 'residential', 'pedestrian', 'unclassified', 'trunk', 'motorway']:
                continue
            x = z = 0
            pts = []
            for dx, dz in zip(r[9::2], r[10::2]):
                x += dx
                z += dz
                pts.append([round(x / 10), round(z / 10)])
            if any((abs(x) < 920 and abs(z) < 850 for x, z in pts)):
                rs.append([9 if r[0] in ['residential', 'pedestrian'] else 18, pts])
    print(c['name'], len(bds), len(rs))
    cities.append(dict(name=c['name'], n=n, co=c['centre'], roads=rs, blocks=bds))
assert sum((x['n'] for x in cities)) == 500
sheet = base64.b64encode((here / 'src' / 'sheet.png').read_bytes()).decode()
for variant in ['scene', 'feed']:
    src = (here / 'src' / (variant + '.html')).read_text(encoding='utf-8')
    src = src.replace('/*CORE*/', icons + '\n' + land).replace('/*CITIES*/', json.dumps(cities, ensure_ascii=False, separators=(',', ':')))
    src = src.replace('__SHEET__', sheet)
    (here / (variant + '.html')).write_text(src, encoding='utf-8')
