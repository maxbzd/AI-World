import sys,tempfile
from pathlib import Path
from audit import race,fixture,audit,mutations,need
from scenarios import controls
from checks import parse,validate,mutants
from core_run import canonical
B='ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3'
rows=[
('12.1','inconclusive','payday_baseline','Four ordinary paydays; no controlled rent vs one-week late wage instrument in this replay. Arrears only in the reference fixture.'),
('12.2','inconclusive','loan6;loan24','Changed term at identical income; APR fixed at 35% for consumer loans. Prepayment not default; no lifetime interest measured.'),
('12.3','inconclusive','firm:12','Cash becomes a 25% stake; no independent market repricing, buyer search or resale measured.'),
('12.4','fail','firm:15','Actual all 12345 to seller; neither platform posting nor full shop refund in this primitive. The split and reversal pass only in the contract fixture.'),
('13.1','unrun',None,'Same product, price and district, two scripted buyers. Different neighborhood needs or organic repeat demand not tested.'),
('13.2','unimplemented','firm:15,16','Buyer A and B can buy same offer sequentially, no remaining-quantity field in base Product. Race/reservation/cancel only in the isolated transactional reference.'),
('13.3','unimplemented',None,'No prepaid shipment with road closure and per-unit physical custody in the tested Sale. Transport in general is not claimed absent.'),
('13.4','unrun',None,'Family entitlement, minute-before-trial cancellation and dispute settlement not exercised.'),
('14.1','unrun',None,'Fictional firm and two independent resident IDs, but scripted same-city purchases do not show spontaneous demand in two cities.'),
('14.2','inconclusive','firm:12,17','Minority stake and rejection of non-owner liquidation; leaving the operating team with IP and pending claims is only a reference fixture.'),
('14.3','unrun',None,'No paired alternative providers, friend links, crossover or retention observations.'),
('14.4','fail','firm:18','Assets distributed with a one-kopiyka surplus. Insolvent liquidation/creditor priority and acquisition not established in the game.')
]
def coverage():
    return [dict(check_id=i,state=s,scope='core: '+i,build_sha=B,command='bash verify.sh REPO NEW_DIR' if e else None,evidence_ref='core.json#'+e if e else None,owner='218',limitation=why) for i,s,e,why in rows]
def produce(path,out):
    x=parse(path.read_text());results=validate(x)
    with tempfile.TemporaryDirectory(prefix='contracts218-') as d:
        races=[race(Path(d)/(str(k)+'.sqlite')) for k in range(8)]
    report=dict(input_authorship='MockMind calendar; scripted core commands; separate hand-authored fixtures and independent integer expectations. No real model.',core=results,
        core_mutants=list(mutants(x)),fixture_mutants=list(mutations()),fixture_journal=fixture(),fixture_final=audit(fixture()),reference_controls=controls(),race_repetitions=len(races),race=races[0])
    need(all(r==races[0] for r in races),'race','nondeterministic outcome aggregates')
    (out/'results.json').write_text(canonical(report)+'\n')
    (out/'coverage.jsonl').write_text(''.join(canonical(r)+'\n' for r in coverage()))
if __name__=='__main__':
    if sys.argv[1]=='strict':
        issues=validate(parse(Path(sys.argv[2]).read_text()))['core_contract_failures']
        for i in issues:print(i)
        sys.exit(1 if issues else 0)
    produce(Path(sys.argv[1]),Path(sys.argv[2]))
