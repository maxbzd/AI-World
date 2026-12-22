"""Compile comparable observations for the 2019 pack. Run with Python 3.11+, --check in CI."""
import argparse
import csv
import json
import math
import statistics
import tomllib
from collections import defaultdict
from pathlib import Path

WORLD = Path(__file__).resolve().parents[1] / 'data/world'
PACK = WORLD / 'kyiv-2019'
OUT = PACK / 'city_catalog.json'
V2 = 'research/muse-round2/wages/wages_all_v2.csv'
WAGES = 'research/muse-round3/wages-v3/wages_v3_all.csv'
BASKET = 'research/muse-round3/unified/blockA_unified_basket_2019.csv'
WAYBACK = 'research/muse-round4/wayback/prices.csv'
# Only compatible units. Private school per month, a taxi kilometre, utilities
# for an 85 m² apartment etc. cannot be substituted for the pack's products.
ITEMS = {
    'cappuccino_cafe': ('coffee_cafe', {'cup'}),
    'cinema_ticket': ('cinema_ticket', {'ticket'}),
    'gym_monthly': ('gym_membership_month', {'month'}),
    'internet_home_monthly': ('internet_home_month', {'month'}),
    'mobile_plan_monthly': ('mobile_plan_month', {'month'}),
    'public_transport_monthly': ('transit_pass_month', {'month'}),
    'fastfood_combo': ('fast_food_meal', {'combo', 'combo meal'}),
    'cigarettes_pack20': ('cigarettes_pack', {'pack of 20', 'pack20', 'pack 20'}),
    'dentist_filling': ('dentist_filling', {'filling'}),
    'smartphone_midrange': ('smartphone', {'phone', 'device', 'item'}),
    'laptop_midrange': ('laptop', {'laptop', 'device', 'item'}),
}
FOOD = {'milk_1l': {'litre', 'liter', 'l', '1l'}, 'bread_white_500g': {'500 g loaf', '500g', '500 g'},
        'eggs_10': {'10 eggs', '10pcs', '10 pcs'},
        **{i + '_1kg': {'kg', '1kg'} for i in ['apples', 'chicken_fillet', 'rice', 'potatoes', 'tomatoes']}}


def rows(file):
    with (WORLD / file).open(encoding='utf-8-sig', newline='') as stream:
        for line, row in enumerate(csv.DictReader(stream), 2):
            yield row, f'{file}#{line}'


def number(raw):
    try:
        v = float(raw)
        return v if math.isfinite(v) and v > 0 else None
    except (ValueError, TypeError):
        return None


def compile_catalog():
    migration = tomllib.loads((WORLD / 'migration.toml').read_text('utf-8'))
    cities = {c['id']: c for c in migration['city']}
    currency = {c['id']: c['currency'] for c in migration['country']}
    fx = {x['currency']: x['uah_per_unit'] for x in migration['fx'] if x['year'] == 2019}
    fx['UAH'] = 1
    jobs = {j['id'] for j in tomllib.loads((PACK / 'professions.toml').read_text('utf-8'))['profession'] if j['hireable']}
    standard = {i['category']: i['median'] for i in tomllib.loads((PACK / 'catalog.toml').read_text('utf-8'))['item'] if i['tier'] == 'standard'}
    catalog = defaultdict(lambda: {'prices': {}, 'wages': {}, 'districts': {}})
    wages = defaultdict(list)
    food = defaultdict(dict)
    for file in (WAGES, V2, BASKET, WAYBACK):
        for r, ref in rows(file):
            city = r['city'].lower().replace(' ', '_')
            cur = r['currency']
            field = {WAGES: 'value_2019_gross', V2: 'value_2019_gross_median'}.get(file, 'value_2019')
            value = number(r[field])
            score = number(r['confidence'])
            if (city not in cities or cur not in fx or currency[cities[city]['country']] != cur or
                    not value or not score or not 0.5 <= score <= 1 or r['status'] != 'found' or
                    not r['source_url'].startswith(('https://', 'http://'))):
                continue
            uah = value * fx[cur]
            if file == V2:
                job = r['occupation_id']
                if (city != 'kyiv' and job in jobs and r['level'] == 'mid' and score >= .65
                        and r['period'] in ('month', 'monthly')):
                    wages[city, job].append(('proxy', uah, score, ref))
                continue
            if file == WAGES:
                job = r['occupation_id']
                if city != 'kyiv' and job in jobs and r['level'] == 'mid' and r['scope'] in ('city', 'region'):
                    wages[city, job].append((r['scope'], uah, score, ref))
                continue
            if r.get('scope', 'city') != 'city':
                continue
            key = r['item_id']
            unit = r['unit'].strip().lower().removeprefix('1 ')
            if unit in FOOD.get(key, set()):
                food[city][key] = (uah, score, ref)
            if city == 'kyiv' or key not in ITEMS:
                continue
            category, units = ITEMS[key]
            if unit in units and category in standard:
                catalog[city]['prices'][category] = dict(uah=round(uah, 2), confidence=score, sources=[ref])

    for (city, job), observations in wages.items():
        scope = next(s for s in ('city', 'region', 'proxy') if any(r[0] == s for r in observations))
        local = [r for r in observations if r[0] == scope]
        catalog[city]['wages'][job] = dict(scope=scope, uah=round(statistics.median(r[1] for r in local), 2),
            confidence=min(r[2] for r in local), sources=[r[3] for r in local])

    # A relative cost index, never a claim that the listed quantities feed a person for a week.
    for city, items in food.items():
        keys = sorted(items.keys() & food['kyiv'].keys())
        if city != 'kyiv' and len(keys) >= 5:
            ratios = [items[k][0] / food['kyiv'][k][0] for k in keys]
            points = [group[k] for k in keys for group in (items, food['kyiv'])]
            catalog[city]['prices']['groceries_week'] = dict(
                uah=round(standard['groceries_week'] * statistics.median(ratios), 2),
                confidence=min(p[1] for p in points), sources=[p[2] for p in points])

    for city in ('berlin', 'warsaw'):
        counts = catalog[city]['districts']
        for r, _ in rows(f'cities/{city}/districts.csv'):
            if r['year'] != '2019' or r['id'] in counts or not number(r['population']):
                raise ValueError(f'Invalid district in {city}')
            counts[r['id']] = int(r['population'])
        if set(counts) != set(cities[city]['districts']):
            raise ValueError(f'Incomplete district list for {city}')
    return dict(catalog)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    data = compile_catalog()
    text = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False) + '\n'
    if parser.parse_args().check:
        if text != OUT.read_text('utf-8'):
            raise SystemExit('Run python3 scripts/city_catalog.py to refresh city_catalog.json')
    else:
        OUT.write_text(text, 'utf-8', newline='\n')
    print(len(data), 'cities', {k: sum(len(v[k]) for v in data.values()) for k in ('prices', 'wages', 'districts')})
