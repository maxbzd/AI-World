"""Negative controls. These intentionally incomplete inventories are never shipped."""
from itertools import permutations
import json

for model in ('copy', 'shared', 'shared+reserved'):
    total = double = stolen = missing = 0
    for bid in (False, True):
        for clicks in permutations(['workshop', 'amazon', 'etsy']):
            stock = {k: 1 for k in clicks} if model == 'copy' else {'all': 1}
            sales = 0
            for site in clicks:
                key = site if model == 'copy' else 'all'
                if stock[key] > int(bid and model == 'shared+reserved'):
                    sales += 1
                    stock[key] -= 1
            if bid:
                stolen += sales > 0
                if model == 'copy' or stock['all']:
                    sales += 1
            double += sales > 1
            missing += sales == 0
            total += 1
    print(json.dumps(dict(model=model, total=total, doubles=double, stolen=stolen,
                          missing=missing)))
    assert (double, stolen, missing) == {'copy': (12, 6, 0), 'shared': (0, 6, 0),
                                         'shared+reserved': (0, 0, 0)}[model]
