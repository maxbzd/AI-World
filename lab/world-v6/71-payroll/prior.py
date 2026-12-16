"""Recount published #52 measurements; doesn't rerun that engine."""
import json
import subprocess
from pathlib import Path

PIN = '007c5ebb56faf3a4e158c29341209fb498a444e7'
ROOT = Path(__file__).resolve().parents[3]


def prior():
    obj = PIN + ':lab/world-v5/52-payroll/results.json'
    result = json.loads(subprocess.check_output(['git', 'show', obj], cwd=ROOT))
    rows = result['pairs']
    if len(rows) != 12 or len({r['seed'] for r in rows}) != 12:
        raise ValueError('missing world')
    keys = ('events', 'gaps', 'gap_external_to_firm', 'gap_pensioner',
            'gap_student', 'two_sources', 'firms', 'rows')
    totals = {k: sum(row[k] for row in rows) for k in keys}
    if (list(totals.values()) != [143482, 47, 47, 29, 3, 2, 636, 4986]
            or any(result['totals'][k] != v for k, v in totals.items())):
        raise ValueError('historical counts')
    payments = result['prior']['payments']
    if [(w['seq'], w['basis_seq'], w['net'], w['period']) for w in payments] != [
            (694, 414, 1301070, None), (806, 734, 2082722, None)]:
        raise ValueError('historical payroll')
    return totals


if __name__ == '__main__':
    print(json.dumps(prior(), sort_keys=True))
