"""Negative controls over the serialized lab ledger, distinct from SavedReplay."""
from copy import deepcopy
from ledger import validate
from engine import require


def regressions(cases):
    original = cases['B']
    index = next(i for i,p in enumerate(original['posts']) if p['payer'] == 501)
    external = next(i for i,p in enumerate(original['posts'])
                    if p['payer'] is None and p['rows'][0]['id'] == 14)

    def altered(case):
        trace = deepcopy(original)
        p = trace['posts'][index]
        line = next(l for l in p['tag']['lines'] if l['id']==20)
        require(len(line['parts']) == 2, 'fixture: rate revision')
        if case == 'unknown_period':
            p['tag'] = None
        elif case == 'retroactive_legacy':
            trace = deepcopy(cases['A'])
            trace['posts'][0]['tag'] = deepcopy(p['tag'])
        elif case == 'wrong_version':
            p['tag']['method'] = 'calendar-v2'
        elif case == 'wrong_month':
            p['tag']['start'] -= 1
        elif case == 'swapped_payer':
            p['tag']['payer'] = 502
        elif case == 'wrong_basis':
            # The draft Studio population is rewritten before play: do not keep draft seqs.
            line['parts'][0]['seq'] += 48
        elif case == 'overlap':
            line['parts'][0]['end'] += 1
        elif case == 'gap':
            line['parts'][1]['start'] += 1
        elif case == 'wrong_gross':
            line['gross'] += 1
        elif case == 'consistent_extra_penny':
            line['net'] += 1
            row = next(r for r in p['rows'] if r['id']==20)
            for k in ['net','after','earned_after']:
                row[k] += 1
        elif case == 'wrong_till':
            p['firm']['after'] -= 1
        elif case == 'wrong_wallet':
            p['rows'][0]['after'] += 1
        elif case == 'entire_payment_absent':
            del trace['posts'][external]
        elif case == 'entire_statement_absent':
            del trace['posts'][index]
        elif case == 'repeat_statement':
            trace['posts'].insert(index, p)
        elif case == 'time_reversal':
            history = [r for r in trace['changes'] if r['id']==20]
            history[-2]['at'] = history[-1]['at'] + 1
        else:
            raise AssertionError(case)
        return trace

    for mode in ('A','B'):
        validate(cases[mode],mode)
    checks = ['unknown_period','retroactive_legacy','wrong_version','wrong_month',
              'swapped_payer','wrong_basis','overlap','gap','wrong_gross',
              'consistent_extra_penny','wrong_till','wrong_wallet',
              'entire_payment_absent','entire_statement_absent','repeat_statement',
              'time_reversal']
    for name in checks:
        bad = altered(name)
        try:
            validate(bad, 'A' if name == 'retroactive_legacy' else 'B')
        except ValueError:
            continue
        raise AssertionError(name)
    return checks
