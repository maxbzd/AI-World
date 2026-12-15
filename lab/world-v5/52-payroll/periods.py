"""Shadow payroll. No guessed debt, migration or side effects on a save."""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction

DAY = 1440
START = date(2019, 1, 1)
SCHEDULES = ('full_time', 'part_time', 'shifts', 'freelance')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def rounded(n):
    require(n >= 0, 'negative payment')
    return int(n + Fraction(1, 2))


def price(trace, tick):
    value = Fraction(str(trace['prices'][str(tick)]))
    net = Fraction(str(trace['net_ratio']))
    require(value > 0 and 0 < net <= 1, 'price or net ratio')
    return value * net


def segments(trace):
    """A revision replaces only its own slot. Do not reorder saved transactions."""
    active = {}
    limit = trace['days'] * DAY
    for state in trace['changes']:
        key = state['person'], state.get('slot', 'main')
        require(state['tick'] >= 0 and type(state['base']) is int and state['base'] >= 0,
                'invalid rate or tick')
        require(state['schedule'] in SCHEDULES, 'unknown schedule')
        if key in active:
            old = active[key]
            require(old['seq'] < state['seq'] and old['tick'] <= state['tick'],
                    'duplicate or time reversal within a position')
            yield key, old, min(limit, state['tick'])
        active[key] = state
    for key, state in active.items():
        yield key, state, limit


def months(days, start=START):
    """Only compare a service month when BOTH hypothetical pay dates are visible."""
    require(start.day == 1, 'incomplete start month')
    day = 0
    while True:
        at = start + timedelta(days=day)
        first = day * DAY
        day += monthrange(at.year, at.month)[1]
        last = day * DAY
        if last + 4 * DAY + 480 > days * DAY:
            return
        yield at.strftime('%Y-%m'), first, last


def schedule_share(minutes, schedule, first, last, begin, end):
    column = SCHEDULES.index(schedule)
    total = paid = 0
    for day in range(first // DAY, last // DAY):
        length = minutes[day][column]
        require(type(length) is int and 0 <= length <= DAY, 'schedule minutes')
        total += length
        overlap = max(0, min(end, (day + 1) * DAY) - max(begin, day * DAY))
        paid += length * overlap
    # We know daily minutes but not the shift's start. Uniform exposure, not a time card.
    return Fraction(paid, DAY * total) if total else None


def projections(trace, start=START):
    """Each record is an alternative, NOT an additional charge; integer net amounts."""
    rows = {}
    require(len(trace['minutes']) == trace['days'], 'truncated schedules')
    windows = list(months(trace['days'], start))
    statements = {(x['payer'], x['tick']): x['seq'] for x in trace['firms']}
    for (person, slot), state, stop in segments(trace):
        if not state['alive'] or not state['base']:
            continue
        payer = state['payer']
        for label, first, last in windows:
            begin, end = max(first, state['tick']), min(last, stop)
            if begin >= end:
                continue
            tick = last if payer is not None else last + 4 * DAY + 480
            key = (person, slot, payer, tick)
            row = rows.setdefault(key, dict(person=person, slot=slot, payer=payer, tick=tick,
                                            period=label, parts=[], B=Fraction(), C=Fraction(),
                                            firm_seq=statements.get((payer, tick))))
            row['parts'].append(dict(seq=state['seq'], begin=begin, end=end))
            rate = state['base'] * price(trace, tick)
            row['B'] += rate * Fraction(end - begin, last - first)
            share = schedule_share(trace['minutes'], state['schedule'], first, last, begin, end)
            row['C'] = None if row['C'] is None or share is None else row['C'] + rate * share
    for row in rows.values():
        for method in ('B', 'C'):
            # One rounding per position, payer and service month, not per revision.
            if row[method] is not None:
                row[method] = rounded(row[method])
    return rows


def check_book(trace):
    """Cross-check ledger joins and integer deltas independently of Rust assertions."""
    basis = {(s['seq'], s['person']): s for s in trace['changes']}
    firms = {x['seq']: x for x in trace['firms']}
    require(len(firms) == len(trace['firms']), 'duplicate firm seq')
    for f in firms.values():
        require(f['after'] == f['before'] + f['profit'] - f['dividends']
                - f['sales_already_credited'], 'till')
        require(f['revenue'] - f['costs'] - f['profit'] == f['rounding']
                and abs(f['rounding']) <= 1, 'profit rounding')
    actual = {}
    for w in trace['wages']:
        person, payer, tick = w['person'], w['payer'], w['tick']
        require(w['period'] is None, 'cannot infer historical periods')
        require(w['after'] == w['before'] + w['net'] + w['dividends'], 'wallet')
        state = basis[(w['basis_seq'], person)]
        require(state['alive'] and state['base'] == w['base'] and state['payer'] == payer
                and state['seq'] < w['seq'], 'contract link')
        if payer is not None:
            f = firms[w['seq']]
            require(f['payer'] == payer and f['tick'] == tick and w['source'] == 'business_monthly'
                    and 0 < w['firm_seq'] < w['seq'], 'firm link')
        else:
            require(w['source'] == 'payday' and w['firm_seq'] is None, 'external link')
        require(w['net'] == rounded(w['base'] * price(trace, tick)), 'net')
        key = (person, 'main', payer, tick)
        require(key not in actual, 'duplicate')
        actual[key] = w['net']
    return actual


def summary(trace):
    actual = check_book(trace)
    projected = projections(trace)
    # Compare on matched settlement dates. January's external advance has no prior month.
    dates = {t + offset for _, _, t in months(trace['days']) for offset in (0, 4 * DAY + 480)}
    paired = {k: v for k, v in actual.items() if k[-1] in dates}
    groups = defaultdict(set)
    for w in trace['wages']:
        groups[w['person'], w['at'][:7]].add(w['payer'])
    result = dict(seed=trace['seed'], events=trace['events'], state=trace['digest'],
                  rows=len(actual), firms=len(trace['firms']), sha256=trace.get('sha256'),
                  firm_rows=sum(k[2] is not None for k in actual),
                  firm_net=sum(v for k, v in actual.items() if k[2] is not None),
                  two_sources=sum(len(x) > 1 for x in groups.values()),
                  negative_tills=sum(f['after'] < 0 for f in trace['firms']),
                  abs_rounding=sum(abs(f['rounding']) for f in trace['firms']),
                  A=sum(paired.values()), excluded_net=sum(actual.values()) - sum(paired.values()),
                  unmatched_statement=sum(r['payer'] is not None and r['firm_seq'] is None
                                          for r in projected.values()),
                  schedule_unknown=sum(r['C'] is None for r in projected.values()),
                  A_only=len(paired.keys() - projected.keys()),
                  shadow_only=len(projected.keys() - paired.keys()),
                  BC_differ=sum(r['C'] is not None and r['B'] != r['C'] for r in projected.values()))
    for method in ('B', 'C'):
        # Unknown exposure is not zero. No aggregate C if any income has no schedule.
        if any(x[method] is None for x in projected.values()):
            result[method] = None
            continue
        amounts = {k: x[method] for k, x in projected.items()}
        result[method] = sum(amounts.values())
        result[method + '_abs_delta'] = sum(abs(paired.get(k, 0) - amounts.get(k, 0))
                                            for k in amounts.keys() | paired.keys())
    return result
