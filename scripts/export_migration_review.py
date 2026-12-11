#!/usr/bin/env python3
"""Exports the migration rules that are NOT yet verified (provenance != real) as CSV batches for review by an outside researcher.
Usage: python3 -I scripts/export_migration_review.py OUT_DIR   -> OUT_DIR/visa_rules_<TO>.csv, residence_paths_<TO>.csv, routes.csv, countries.csv
"""
import tomllib, csv, sys, pathlib, collections
root = pathlib.Path(__file__).resolve().parent.parent
m = tomllib.load(open(root / 'data/world/migration.toml', 'rb'))
out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
def dump(name, rows, cols):
    if not rows: return
    with open(out / name, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(cols + ['verified_value_or_OK', 'source_url', 'confidence'])
        for r in rows: w.writerow([r.get(c, '') if not isinstance(r.get(c), (dict, list)) else str(r.get(c)) for c in cols] + ['', '', ''])
by = collections.defaultdict(list)
for r in m['visa_rule']:
    if r.get('provenance') != 'real': by[r['to']].append(r)
for to, rs in by.items():
    dump(f'visa_rules_{to}.csv', rs, ['from', 'to', 'start', 'end', 'entry', 'stay_days', 'work_allowed', 'visa_fee_uah', 'visa_processing_days', 'visa_base_success', 'notes'])
by = collections.defaultdict(list)
for r in m['residence_path']:
    if r.get('provenance') != 'real': by[r['to']].append(r)
for to, rs in by.items():
    dump(f'residence_paths_{to}.csv', rs, ['id', 'to', 'from_countries', 'kind', 'start', 'end', 'needs_job_offer', 'min_savings_uah', 'needs_languages', 'min_skill', 'fee_uah', 'processing_months', 'base_success', 'years_to_permanent', 'years_to_citizenship', 'allows_work', 'notes'])
dump('routes.csv', [r for r in m['route'] if r.get('provenance') != 'real'], ['from', 'to', 'mode', 'hours', 'price_uah_2019'])
dump('countries.csv', [r for r in m['country'] if r.get('provenance') != 'real'], ['id', 'name', 'currency', 'price_level', 'tradable_price_level', 'wage_level'])
print('written to', out, sorted(p.name for p in out.iterdir()))
