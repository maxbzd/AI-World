#!/usr/bin/env python3
"""Derive wage / price / rent levels (Kyiv 2019 = 1.0) from the Muse research tables.
Usage: python3 -I scripts/derive_levels.py <dir with the unzipped research archives> [--json out.json]
Reads: prices (tier-1), wages_all_v2.csv (tier-1), tier-2 blockA/*.csv, fx from data/world/migration.toml."""
import csv, glob, json, math, re, statistics as st, sys, tomllib, os
root = sys.argv[1]
out = sys.argv[sys.argv.index('--json') + 1] if '--json' in sys.argv else None
here = os.path.dirname(os.path.abspath(__file__))
mig = tomllib.load(open(os.path.join(here, '..', 'data/world/migration.toml'), 'rb'))
fx = {f['currency']: f['uah_per_unit'] for f in mig['fx'] if f['year'] == 2019}; fx['UAH'] = 1.0
cur = {c['id']: c['currency'] for c in mig['country']}
city_cur = {c['id']: cur[c['country']] for c in mig['city']}
def gm(xs): return math.exp(sum(math.log(x) for x in xs) / len(xs))
def fnum(s):
    try: return float(str(s).replace(',', ''))
    except: return None
def find(pat):
    return sorted(glob.glob(os.path.join(root, pat)))
# ---------- wages, tier-1 -----------
W = {}
for r in csv.DictReader(open(find('ai-world-wages-v2*/wages_all_v2.csv')[0], encoding='utf-8')):
    if r['level'] != 'mid' or r['status'] != 'found': continue
    g, g19, n = fnum(r['gross_median']), fnum(r['value_2019_gross_median']), fnum(r['net_median'])
    if not (g and g19 and n): continue
    c = r['city'].lower().replace(' ', '_')
    W.setdefault(c, {})[r['occupation_id']] = n * g19 / g * fx[r['currency']]
res = {}
kw = W['kyiv']
for c, d in W.items():
    if c == 'kyiv': continue
    rat = [d[o] / kw[o] for o in d if o in kw]
    res[c] = {'wage_n': len(rat), 'wage_level': round(st.median(rat), 2) if len(rat) >= 20 else None}
# ---------- wages, tier-2 (mapped to the same professions, gross as published) -----------
MAP = {'doctor': 'general_practitioner', 'nurse': 'nurse', 'teacher': 'secondary_school_teacher', 'programmer': 'software_developer',
       'engineer_civil': 'civil_engineer', 'accountant': 'accountant', 'driver_truck': 'truck_driver', 'cook_chef': 'cook_chef',
       'police_officer': 'police_officer', 'firefighter': 'firefighter', 'lawyer': 'lawyer', 'waiter': 'waiter', 'cleaner': 'cleaner',
       'electrician': 'electrician', 'plumber': 'plumber', 'pharmacist': 'pharmacist', 'architect': 'architect', 'journalist': 'journalist',
       'designer_graphic': 'graphic_designer', 'cashier': 'cashier', 'courier': 'courier', 'security_guard': 'security_guard',
       'social_worker': 'social_worker', 'professor_lecturer': 'university_lecturer'}
# Kyiv gross for the same professions (mid, 2019 value) to compare gross with gross
kg = {}
for r in csv.DictReader(open(find('ai-world-wages-v2*/wages_all_v2.csv')[0], encoding='utf-8')):
    if r['city'] == 'Kyiv' and r['level'] == 'mid' and r['status'] == 'found' and fnum(r['value_2019_gross_median']):
        kg[r['occupation_id']] = fnum(r['value_2019_gross_median'])
T2 = {}
for f in find('ai-world-tier2*/blockA/*.csv'):
    rows = list(csv.DictReader(open(f, encoding='utf-8')))
    c = os.path.basename(f)[:-4]
    cu = city_cur.get(c)
    ws = {}; pr = {}; rent = {}
    for r in rows:
        v = fnum(r['value'])
        if v is None or r['status'] not in ('confirmed', 'derived', 'estimate'): continue
        i = r['indicator_id']; cc = r['currency'] or cu
        if cc not in fx: continue
        if i.startswith('wage_') and i.endswith('_monthly'):
            k = i[5:-8]
            if k in MAP and MAP[k] in kg: ws[k] = v * fx[cc] / kg[MAP[k]]
        elif i.startswith('price_'): pr[i] = v * fx[cc]
        elif i.startswith('rent_1bedroom'): rent[i] = v * fx[cc]
    T2[c] = (ws, pr, rent)
    res.setdefault(c, {}).update({'wage_n': len(ws), 'wage_level_gross': round(st.median(ws.values()), 2) if len(ws) >= 8 else None})
# ---------- prices -----------
# (id, tradable?, regex on name, unit regex)  -> tier-2 id used for tier-2 cities
REF = [
 ('price_milk_1l', 1, r'\bmilk\b(?!.*(baby|powder|chocolate|latte|oat|soy|cappuccino|condensed))', r'^(1 ?l|1 ?litre|1 ?liter|l|1000 ?(ml|g)|liter|litre|1l)$'),
 ('price_eggs_12', 1, r'\beggs?\b', r'^(10 ?pcs?|12 ?pcs?|dozen|10 pc|12 pc|1 pack 10 pcs|12|10)$'),
 ('price_rice_1kg', 1, r'^(white )?rice\b', r'^(1 ?kg|kg)$'),
 ('price_chicken_fillets_1kg', 1, r'chicken (fillet|breast)', r'^(1 ?kg|kg)$'),
 ('price_apples_1kg', 1, r'\bapples?\b', r'^(1 ?kg|kg)$'),
 ('price_potatoes_1kg', 1, r'\bpotato', r'^(1 ?kg|kg)$'),
 ('price_gasoline_1l', 1, r'(gasoline|petrol|fuel)', r'^(1 ?l|litre|liter|l)$'),
 ('price_smartphone_midrange', 1, r'(smartphone|mobile phone)', r'^(each|pcs?|unit|piece|1)$'),
 ('price_jeans', 1, r'jeans', r'.*'),
 ('price_running_shoes', 1, r'(running|sport|nike|adidas).*shoe|shoe.*(running|sport)', r'.*'),
 ('price_cappuccino', 0, r'cappuccino', r'.*'),
 ('price_haircut_men', 0, r'(haircut|men.?s hair)', r'.*'),
 ('price_cinema_ticket', 0, r'cinema', r'.*'),
 ('price_taxi_1km', 0, r'taxi.*(km|per)', r'.*'),
 ('price_transport_oneway', 0, r'(one.?way|single).*(ticket|fare)|(ticket|fare).*(one.?way|single)|local transport', r'.*'),
 ('price_fitness_monthly', 0, r'(fitness|gym)', r'.*'),
 ('price_doctor_private_visit', 0, r'(doctor|gp|general practitioner).*(visit|consult)|(visit|consult).*(doctor|gp)', r'.*'),
 ('price_internet_broadband_monthly', 0, r'(internet|broadband)', r'.*'),
 ('price_meal_inexpensive_restaurant', 0, r'(inexpensive|cheap).*(restaurant|meal)|meal.*inexpensive|lunch', r'.*'),
]
def t1_prices():
    P = {}
    for f in find('ai-world-prices*/data/*.csv'):
        c = os.path.basename(f)[:-4]
        cu = city_cur.get(c)
        d = {}
        for r in csv.DictReader(open(f, encoding='utf-8')):
            if r['status'] != 'found' or r['currency'] not in fx: continue
            v = fnum(r['value_2019'])
            if not v or v <= 0: continue
            name = r['item_name'].lower(); unit = (r['unit'] or '').strip().lower()
            for pid, tr, np_, nu in REF:
                if re.search(np_, name) and re.search(nu, unit):
                    if pid == 'price_eggs_12' and re.search(r'10', unit): v2 = v * 1.2
                    else: v2 = v
                    d.setdefault(pid, []).append(v2 * fx[r['currency']])
        P[c] = {k: st.median(v) for k, v in d.items()}
    return P
P1 = t1_prices()
kp = P1['kyiv']
def tier(pr, kp):
    rat = {k: pr[k] / kp[k] for k in pr if k in kp}
    return rat
TR = {r[0]: r[1] for r in REF}
for c, pr in list(P1.items()) + [(c, T2[c][1]) for c in T2]:
    if c == 'kyiv': continue
    rat = tier(pr, kp)
    tr = [v for k, v in rat.items() if TR.get(k) == 1]; nt = [v for k, v in rat.items() if TR.get(k) == 0]
    res.setdefault(c, {}).update({'price_n_tradable': len(tr), 'price_n_services': len(nt),
        'tradable_price_level': round(st.median(tr), 2) if len(tr) >= 3 else None,
        'price_level': round(st.median(nt), 2) if len(nt) >= 3 else None})
# ---------- rent (tier-2 only here; tier-1 handled in research files) -----------
for c, (ws, pr, rent) in T2.items():
    if rent:
        v = [rent[k] for k in ('rent_1bedroom_centre_monthly', 'rent_1bedroom_outside_centre_monthly') if k in rent]
        if v: res[c]['rent_1br_uah'] = round(sum(v) / len(v))
res['kyiv'] = {'wage_n': len(kw), 'note': 'base'}
json.dump(res, open(out, 'w'), indent=1, ensure_ascii=False) if out else None
for c in sorted(res): print(c, res[c])
