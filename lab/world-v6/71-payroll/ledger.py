"""Independent checks over the serialized receipts and an unpriced World::apply fold."""
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
from itertools import pairwise

from engine import require

DAY = 1440
FIFTH = 4 * DAY + 480
EPOCH = datetime(2019, 1, 1)
STATUS = {'student', 'pensioner'}


def date(t):
    return EPOCH + timedelta(minutes=t)


def window(t):
    current = date(t).replace(day=1, hour=0, minute=0)
    start = (current - timedelta(days=1)).replace(day=1)
    return (start - EPOCH).days * DAY, (current - EPOCH).days * DAY


def round_up(value):
    require(value >= 0, 'negative amount')
    return int(value + Fraction(1, 2))


def fixed(n):
    return Fraction(Decimal(str(n)).quantize(Decimal('0.000000001'), rounding=ROUND_HALF_UP))


def marked(mode, tick):
    return mode == 'B' or (type(mode) is int and tick <= mode)


def timelines(trace):
    histories = defaultdict(list)
    previous = 0
    for r in trace['changes']:
        history = histories[r['id']]
        require(previous <= r['seq'] and r['seq'] <= trace['events'], 'change order')
        require(type(r['rate']) is int and r['rate'] >= 0 and r['at'] >= 0, 'terms')
        if history:
            require(history[-1]['seq'] < r['seq'] and history[-1]['at'] <= r['at'],
                    f"unordered revisions {r['id']}")
        history.append(r)
        previous = r['seq']
    return histories


def at_date(history, tick, seq=None):
    return next((r for r in reversed(history)
                 if (r['seq'] < seq if seq is not None else r['at'] <= tick)), None)


def project(trace, histories, mode, statements):
    """Allocate from historical rates, never from receipt fields. One main slot per person."""
    wanted, unresolved = {}, []
    ratio = fixed(trace['ratio'])
    require(0 < ratio <= 1, 'ratio')
    for key, raw in trace['prices'].items():
        tick = int(key)
        start, close = window(tick)
        if start < trace['start'] or not marked(mode, tick):
            continue
        external = tick == close + FIFTH
        require(external or tick == close, 'pay calendar')
        price = fixed(raw)
        require(price > 0, 'price')
        for rid, timeline in histories.items():
            pieces = defaultdict(list)
            for entry, following in pairwise(timeline + [{'at': close}]):
                a, b = max(entry['at'], start), min(following['at'], close)
                payer = entry['payer']
                if (a >= b or not entry['alive'] or not entry['rate']
                        or external != (payer is None)):
                    continue
                pieces[payer].append(dict(seq=entry['seq'], start=a, end=b, rate=entry['rate'],
                                          title=entry['title'], city=entry['city']))
            for payer, parts in pieces.items():
                base = sum(p['rate'] * Fraction(p['end'] - p['start'], close-start)
                           for p in parts)
                gross = base * price
                line = dict(id=rid, gross=round_up(gross), net=round_up(gross * ratio), parts=parts)
                seq = statements.get((tick, payer))
                at = at_date(timeline, tick, seq)
                if at is not None and not at['alive']:
                    reason = 'deceased'
                elif payer is not None and seq is None:
                    firm = trace['companies'][str(payer)]
                    require(firm['closed'] and firm['closed'][1] <= tick,
                            f'missing firm statement {payer} at {tick}')
                    reason = 'closed'
                else:
                    wanted[tick, payer, rid] = line
                    continue
                unresolved.append(dict(reason=reason, at=tick, payer=payer, line=line))
    return wanted, unresolved


def cash_gaps(trace, histories, actual):
    """Same observational definition as #52, independent of the interpretation of the period."""
    gaps = []
    for key in trace['prices']:
        t = int(key)
        start, close = window(t)
        if t != close + FIFTH or start < trace['start']:
            continue
        paid = {rid for tick, _, rid in actual if close <= tick <= t}
        for rid, history in histories.items():
            first = at_date(history, start)
            if rid in paid or not first:
                continue
            active = [first] + [r for r in history if start < r['at'] <= t]
            if all(r['alive'] and r['rate'] > 0 for r in active):
                old = at_date(history, close-1)
                gaps.append(dict(id=rid, tick=close, title=old['title'],
                                 was=old['payer'], now=active[-1]['payer'],
                                 old_seq=old['seq'], new_seq=active[-1]['seq']))
    return gaps


def validate(trace, mode):
    histories = timelines(trace)
    posts = trace['posts']
    firms = {(p['at'], p['payer']): p['seq'] for p in posts if p['payer'] is not None}
    require(len(firms) == sum(p['payer'] is not None for p in posts), 'duplicate statement')
    wanted, unresolved = project(trace, histories, mode, firms)
    totals = defaultdict(int)
    facts = {}
    first = {}
    blocked = []
    denied = []
    sequence = 0
    for post in posts:
        seq, t, payer, tag = (post[k] for k in ('seq', 'at', 'payer', 'tag'))
        require(sequence < seq <= trace['events'], 'posting sequence')
        sequence = seq
        start, close = window(t)
        is_firm = payer is not None
        require(t == close + (0 if is_firm else FIFTH) and str(t) in trace['prices'], 'pay date')
        require(marked(mode, t) == (tag is not None), 'missing or invented period')
        amounts = [r for r in post['rows'] if r['net'] is not None]
        if tag is not None:
            require(tag['method'] == 'calendar-v1' and tag['payer'] == payer
                    and (tag['start'], tag['end']) == (start, close)
                    and start >= trace['start'], 'period header')
            require([r['id'] for r in amounts] == [l['id'] for l in tag['lines']], 'tag roster')
        if is_firm:
            f = post['firm']
            require(f['after'] == f['before'] + f['profit'] - f['dividends'] - f['sales'], 'till')
            require(f['dividends'] == sum(r['div'] for r in post['rows']), 'dividend sum')
            residual = abs(f['revenue'] - f['costs'] - f['profit'])
            require(residual <= 1, 'statement rounding')
            totals['rounding_abs'] += residual
            totals['negative_tills'] += f['after'] < 0
            totals['statements'] += 1
            if tag is None:
                roster = {rid for rid, timeline in histories.items()
                          if (r := at_date(timeline, t, seq)) and r['alive'] and r['payer'] == payer}
                require(f['staff'] == len(roster), 'roster')
                require({r['id'] for r in amounts} ==
                        {rid for rid in roster if (close, rid) not in first}, 'missing worker')
        else:
            require(len(amounts) == len(post['rows']) == 1 and post['firm'] is None,
                    'external payment')
        for row in post['rows']:
            v = row['net']
            require(row['after'] == row['before'] + (v or 0) + row['div']
                    and row['earned_after'] == row['earned_before'] + (v or 0), 'wallet')
            if v is None:
                continue
            rid = row['id']
            key = (t, payer, rid)
            require(type(v) is int and v >= 0 and key not in facts, 'duplicate or invalid amount')
            state = at_date(histories[rid], t, seq)
            require(state and state['alive'], 'missing recipient')
            if tag is not None:
                line = next(x for x in tag['lines'] if x['id'] == rid)
                require(line == wanted.pop(key, None) and line['net'] == v,
                        f'invalid or unsupported period #{seq}/{rid}: {line}')
                pieces = line['parts']
                totals['parts'] += len(pieces)
                totals['firm_gross'] += line['gross'] if is_firm else 0
                totals['former_payee'] += payer != state['payer']
            else:
                require(state['payer'] == payer and (is_firm or state['rate'] > 0), 'current contract')
                base = state['rate'] * trace['prices'][str(t)] * trace['ratio']
                require(v == int(base + 0.5), 'snapshot rate')
                pieces = None
            facts[key] = dict(seq=seq, at=t, id=rid, payer=payer, net=v, parts=pieces,
                              before=row['before'], after=row['after'], div=row['div'],
                              current_seq=state['seq'], current=state['payer'])
            totals['rows'] += 1
            totals['net'] += v
            totals['firm_net' if is_firm else 'outside_net'] += v
            totals['january_net' if close == 0 else 'matched_net'] += v
            if v > 0 and (close, rid) in first:
                require(pieces is not None, 'second primary payout under #44')
                other = first[close, rid]
                require(other['payer'] != payer and other['parts'], 'same source')
                spans = sorted((p['start'], p['end']) for p in other['parts'] + pieces)
                require(all(a[1] <= b[0] for a, b in pairwise(spans)), 'overlap')
                status = any(x['title'] in STATUS for x in pieces + other['parts'])
                blocked.append(dict(status=status, first=other, later=facts[key]))
                totals['C_lost'] += v
                totals['C_status'] += status
                totals['C_status_net'] += v if status else 0
            elif v > 0:
                first[close, rid] = facts[key]
    require(not wanted, f'unpaid marked terms: {list(wanted)[:4]}')
    # Verify existence independently of whether any statement started that day.
    for value, raw in trace['prices'].items():
        tick = int(value)
        _, close = window(tick)
        if tick == close:
            for f in trace['companies'].values():
                if f['at'] < tick and (not f['closed'] or f['closed'][1] > tick):
                    require((tick, f['id']) in firms, 'missing open firm')
            continue
        if marked(mode, tick):
            continue
        for rid, history in histories.items():
            r = at_date(history, tick)
            if not r or r['at'] == tick:  # exact-tick edits are checked via seq and fixtures
                continue
            if not r['alive'] or not r['rate'] or r['payer'] is not None:
                continue
            posted = (tick, None, rid) in facts
            earlier = first.get((close, rid))
            suppressed = earlier is not None and earlier['at'] < tick
            require(posted != suppressed, f'external #{rid} at {tick}')
            if suppressed:
                denied.append(dict(id=rid, at=tick, first=earlier['seq'], revision=r['seq'],
                                   title=r['title'], net=int(r['rate'] * raw * trace['ratio'] + .5)))
    gaps = cash_gaps(trace, histories, facts)
    totals.update(events=trace['events'], cash=trace['cash'], negative=trace['negative'],
                  firms_cash=trace['firms_cash'], gaps=len(gaps), C_rows=len(blocked),
                  C_net=totals['net'] - totals['C_lost'],
                  gap_student=sum(g['title']=='student' for g in gaps),
                  gap_pensioner=sum(g['title']=='pensioner' for g in gaps),
                  A_blocked=len(denied), A_foregone=sum(r['net'] for r in denied),
                  unresolved=len(unresolved), unresolved_net=sum(x['line']['net'] for x in unresolved))
    return dict(totals=dict(totals), lost=blocked, denied=denied, gaps=gaps,
                unresolved=unresolved, payments=list(facts.values()))
