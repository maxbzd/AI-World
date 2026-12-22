#!/usr/bin/env python3
"""Checks a city data folder (data/world/cities/<id>/) against the schema in docs/CITY-DATA-SCHEMA.md.

Usage: python3 -I scripts/validate_city.py data/world/cities/warsaw [--strict] [--urls]
Exit code 1 if there are errors (warnings do not fail unless --strict).
--urls  also checks that every source_url answers (needs network; slow).
"""
import csv, sys, tomllib, pathlib, re, urllib.request, collections

ROOT = pathlib.Path(__file__).resolve().parent.parent
errs, warns = [], []
def E(m): errs.append(m)
def W(m): warns.append(m)

def num(x):
    try: return float(str(x).replace(' ', '').replace(',', '')) if str(x).strip() != '' else None
    except ValueError: return 'bad'

def rows(p):
    with open(p, newline='', encoding='utf-8') as f: return list(csv.DictReader(f))

def url_ok(u):
    return bool(re.match(r'^https?://[^\s]+\.[^\s]+$', u or ''))

def check_common(name, r, i, need_src=True):
    where = f'{name}:{i}'
    y = num(r.get('year'))
    if y in (None, 'bad') or not (2015 <= y <= 2024): E(f'{where} year missing/odd: {r.get("year")!r}')
    c = num(r.get('confidence'))
    if c in (None, 'bad') or not (0 <= c <= 1): E(f'{where} confidence must be 0..1: {r.get("confidence")!r}')
    elif c < 0.4: W(f'{where} low confidence {c}')
    if need_src and not url_ok(r.get('source_url')): E(f'{where} source_url missing or not an http(s) URL')

def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    strict = '--strict' in sys.argv
    urls = '--urls' in sys.argv
    if not args: print(__doc__); return 2
    d = pathlib.Path(args[0])
    cat = tomllib.load(open(ROOT / 'data/world/kyiv-2019/catalog.toml', 'rb'))
    keys = {it['category'] for it in cat['item']}
    units = {}
    for it in cat['item']: units.setdefault(it['category'], it['unit'])
    profs = {p['id'] for p in tomllib.load(open(ROOT / 'data/world/kyiv-2019/professions.toml', 'rb'))['profession']}
    archs = {a['id'] for a in tomllib.load(open(ROOT / 'data/world/kyiv-2019/business.toml', 'rb'))['archetype']}
    stats = {}
    all_urls = set()

    # ---- city_core.toml
    p = d / 'city_core.toml'
    core = {}
    if not p.exists(): E('city_core.toml missing')
    else:
        try: core = tomllib.load(open(p, 'rb'))
        except Exception as e: E(f'city_core.toml does not parse: {e}')
    cid = core.get('city', {}).get('id', '')
    if core:
        if cid != d.name: E(f'city.id {cid!r} must equal the folder name {d.name!r}')
        for sec, req in {
            'city': ['name', 'country', 'currency', 'languages', 'timezone', 'population_city'],
            'fx': ['per_usd', 'per_eur'],
            'labor': ['median_gross_monthly', 'minimum_wage_monthly', 'unemployment_rate_pct'],
            'tax': ['income_brackets', 'vat_standard_pct'],
            'housing': ['mortgage_rate_pct', 'mortgage_term_years', 'mortgage_max_ltv_pct', 'buy_transaction_costs_pct'],
            'transport': ['fuel_price_per_litre_95', 'public_transport_monthly_pass'],
        }.items():
            s = core.get(sec)
            if s is None: E(f'[{sec}] missing'); continue
            for k in req:
                v = s.get(k)
                if v in (None, '', 0, 0.0, []): E(f'[{sec}].{k} is empty (leave out only if truly unknown; then say so in a note)')
        t = core.get('tax', {})
        last = -1
        for b in t.get('income_brackets', []):
            if not (isinstance(b, list) and len(b) == 2): E(f'tax.income_brackets entry {b!r} must be [upper, rate]'); continue
            if b[0] and b[0] <= last: E('tax.income_brackets must be ascending by upper bound (0 = last, unlimited)')
            if not 0 <= b[1] <= 60: E(f'tax rate {b[1]} out of range')
            last = b[0] or last
        h = core.get('housing', {})
        if not 0 <= h.get('mortgage_rate_pct', 0) <= 30: E('mortgage_rate_pct out of range 0..30')
        if not 0 < h.get('mortgage_max_ltv_pct', 80) <= 100: E('mortgage_max_ltv_pct out of range')
        if not 1 <= h.get('mortgage_term_years', 20) <= 50: E('mortgage_term_years out of range')
        l = core.get('labor', {})
        if l.get('median_gross_monthly') and l.get('minimum_wage_monthly') and l['minimum_wage_monthly'] > l['median_gross_monthly']: E('minimum wage above median wage')
        if l.get('median_net_monthly') and l.get('median_gross_monthly') and l['median_net_monthly'] > l['median_gross_monthly']: E('net wage above gross')
        for sec in ('tax', 'housing', 'transport', 'labor'):
            c = core.get(sec, {}).get('confidence')
            if c is None: W(f'[{sec}] has no confidence')
            u = core.get(sec, {}).get('source_url')
            if u: all_urls.add(u)
            elif sec != 'labor' or True: W(f'[{sec}] has no source_url')
    median = (core.get('labor', {}) or {}).get('median_gross_monthly') or 0

    # ---- basket.csv
    p = d / 'basket.csv'
    if not p.exists(): E('basket.csv missing')
    else:
        rs = rows(p); seen = set(); core_n = 0; filled_core = 0
        for i, r in enumerate(rs, 2):
            k = r['key']
            if k not in keys: E(f'basket.csv:{i} unknown key {k!r}'); continue
            if k in seen: E(f'basket.csv:{i} duplicate key {k!r}')
            seen.add(k)
            if r.get('unit') != units[k]: E(f'basket.csv:{i} {k}: unit changed {r.get("unit")!r} != {units[k]!r}')
            if r.get('priority') == 'core': core_n += 1
            v = num(r['price_local'])
            if v is None:
                continue  # unknown is allowed
            if v == 'bad' or v <= 0: E(f'basket.csv:{i} {k}: price_local must be a positive number'); continue
            if r.get('priority') == 'core': filled_core += 1
            check_common('basket.csv', r, i)
            if r.get('source_url'): all_urls.add(r['source_url'])
            lo, hi = num(r['low_local']), num(r['high_local'])
            if lo not in (None, 'bad') and lo > v: E(f'basket.csv:{i} {k}: low > price')
            if hi not in (None, 'bad') and hi < v: E(f'basket.csv:{i} {k}: high < price')
            if median and v / median > 400 and not k.startswith(('apartment', 'car_', 'mba', 'masters')) : W(f'basket.csv:{i} {k}: {v} is {v/median:.0f}x the monthly median wage, check')
        stats['basket_core'] = f'{filled_core}/{core_n}'
        stats['basket_filled'] = f'{sum(1 for r in rs if num(r["price_local"]) not in (None, "bad"))}/{len(rs)}'
        if core_n and filled_core / core_n < 0.8: W(f'only {filled_core}/{core_n} core basket prices filled')

    # ---- wages.csv
    p = d / 'wages.csv'
    if not p.exists(): E('wages.csv missing')
    else:
        rs = rows(p); filled = 0
        for i, r in enumerate(rs, 2):
            if r['profession'] not in profs: E(f'wages.csv:{i} unknown profession {r["profession"]!r}'); continue
            m = num(r['gross_monthly_median_local'])
            if m is None: continue
            if m == 'bad' or m <= 0: E(f'wages.csv:{i} median must be positive'); continue
            filled += 1; check_common('wages.csv', r, i)
            if r.get('source_url'): all_urls.add(r['source_url'])
            a, b = num(r['p25_local']), num(r['p75_local'])
            if a not in (None, 'bad') and a > m: E(f'wages.csv:{i} p25 > median')
            if b not in (None, 'bad') and b < m: E(f'wages.csv:{i} p75 < median')
            mw = core.get('labor', {}).get('minimum_wage_monthly')
            if mw and m < mw * 0.8 and r['profession'] not in ('student',): W(f'wages.csv:{i} {r["profession"]} below minimum wage')
            if median and m / median > 12: W(f'wages.csv:{i} {r["profession"]} is {m/median:.1f}x median, check')
        stats['wages'] = f'{filled}/{len(rs)}'

    # ---- districts.csv
    p = d / 'districts.csv'
    if not p.exists(): E('districts.csv missing')
    else:
        rs = rows(p)
        if len(rs) < 5: E('districts.csv needs at least 5 districts')
        tot = 0; ids = set()
        for i, r in enumerate(rs, 2):
            if not re.match(r'^[a-z0-9_]+$', r['id']): E(f'districts.csv:{i} id must be lowercase latin/underscore')
            if r['id'] in ids: E(f'districts.csv:{i} duplicate id')
            ids.add(r['id'])
            for k in ('rent_1br_month_local', 'buy_price_per_m2_local'):
                v = num(r[k])
                if v == 'bad' or (v is not None and v <= 0): E(f'districts.csv:{i} {k} must be positive when given')
                elif v is None: W(f'districts.csv:{i} {k} empty (no source; the app uses the city average)')
            for k in ('safety_1_5', 'transit_1_5', 'green_1_5'):
                v = num(r[k])
                if v == 'bad' or (v is not None and not 1 <= v <= 5): E(f'districts.csv:{i} {k} must be 1..5 when given')
                elif v is None: W(f'districts.csv:{i} {k} empty (no source; the app uses the city average)')
            s = num(r['share_of_city_pct']); tot += s if s not in (None, 'bad') else 0
            check_common('districts.csv', r, i)
            if r.get('source_url'): all_urls.add(r['source_url'])
        if rs and not 90 <= tot <= 110: E(f'districts share_of_city_pct sums to {tot:.1f}, must be ~100')
        stats['districts'] = len(rs)

    # ---- vehicles.csv
    p = d / 'vehicles.csv'
    if not p.exists(): E('vehicles.csv missing')
    else:
        rs = rows(p)
        if len(rs) < 12: E('vehicles.csv needs at least 12 rows (classes x new/3y/8y)')
        conds = collections.Counter(); classes = set()
        for i, r in enumerate(rs, 2):
            if r['condition'] not in ('new', 'used_3y', 'used_8y', 'used_15y'): E(f'vehicles.csv:{i} condition must be new|used_3y|used_8y|used_15y')
            conds[r['condition']] += 1; classes.add(r['class'])
            pl = num(r['price_local'])
            if pl is None and not r['price_local'].strip(): W(f'vehicles.csv:{i} price_local empty (no verified price; the row is skipped)')
            elif pl in (None, 'bad') or pl <= 0: E(f'vehicles.csv:{i} price_local must be positive')
            f = num(r['fuel_l_per_100'])
            if f in (None, 'bad') or not 2 <= f <= 25: E(f'vehicles.csv:{i} fuel_l_per_100 out of range 2..25 (electric: put 0 and say so in note)') if f != 0 else None
            check_common('vehicles.csv', r, i)
            if r.get('source_url'): all_urls.add(r['source_url'])
        by = collections.defaultdict(dict)
        for r in rs:
            try: by[(r['class'], r['model_example'])][r['condition']] = float(r['price_local'])
            except (ValueError, TypeError): pass
        for k, v in by.items():
            if 'new' in v and 'used_3y' in v and v['used_3y'] > v['new']: E(f'vehicles.csv {k}: used_3y dearer than new')
            if 'used_3y' in v and 'used_8y' in v and v['used_8y'] > v['used_3y']: E(f'vehicles.csv {k}: used_8y dearer than used_3y')
        stats['vehicles'] = f'{len(rs)} rows, classes: {", ".join(sorted(classes))}'

    # ---- employers.csv / businesses.csv (optional but expected)
    for nm in ('employers.csv', 'businesses.csv'):
        p = d / nm
        if not p.exists(): W(f'{nm} missing'); continue
        rs = rows(p)
        for i, r in enumerate(rs, 2):
            if nm == 'businesses.csv' and r['archetype'] not in archs: E(f'{nm}:{i} unknown archetype {r["archetype"]!r} (allowed: {sorted(archs)})')
            check_common(nm, r, i)
            if r.get('source_url'): all_urls.add(r['source_url'])
        stats[nm] = len(rs)

    # ---- names.toml
    p = d / 'names.toml'
    if not p.exists(): E('names.toml missing')
    else:
        try:
            n = tomllib.load(open(p, 'rb'))
            for k, need in (('female', 40), ('male', 40), ('surname', 50)):
                a = n.get(k, [])
                if len(a) < need: E(f'names.toml {k}: {len(a)} < {need}')
                if len(set(a)) != len(a): W(f'names.toml {k}: duplicates')
        except Exception as e: E(f'names.toml does not parse: {e}')

    if urls:
        bad = 0
        for u in sorted(all_urls):
            try:
                req = urllib.request.Request(u, method='HEAD', headers={'User-Agent': 'aiworld-validate'})
                urllib.request.urlopen(req, timeout=12)
            except Exception as e:
                code = getattr(e, 'code', None)
                if code in (403, 405, 429): continue  # site refuses automated checks, not proof it is dead
                bad += 1; W(f'url does not answer: {u} ({e})')
        stats['urls_checked'] = f'{len(all_urls)} ({bad} dead)'

    print(f'city folder: {d}')
    for k, v in stats.items(): print(f'  {k}: {v}')
    for w in warns: print('WARN ', w)
    for e in errs: print('ERROR', e)
    print(f'{len(errs)} errors, {len(warns)} warnings')
    return 1 if errs or (strict and warns) else 0

if __name__ == '__main__':
    sys.exit(main())
