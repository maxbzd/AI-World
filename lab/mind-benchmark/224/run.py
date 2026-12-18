import sys
from balance import *
def coverage(inp):
    upstream={}
    for n in ('216','217','218','219','223'):
        for r in lines(inp/n/'coverage.jsonl'):
            upstream.setdefault(r['check_id'],[]).append([n,r['state'],r['limitation']])
    result=[]
    for x in (10,11,12,13,14,15,24,25):
        for j in range(1,5):
            id=f'{x}.{j}';refs=upstream.get(id,[])
            reason='; '.join(f'#{n} {s}: {l}' for n,s,l in refs) or 'No end-to-end scenario matching this item in the eight housing pairs.'
            partial=id in ('10.3','10.4','11.1','11.3','12.1','12.2','12.3','13.1','24.2','25.2')
            state='fail' if id=='12.4' else ('inconclusive' if partial or any(s not in ('unrun','unimplemented','blocked') for _,s,_ in refs) else 'unrun')
            if id=='12.4':reason='Upstream game-core seller fee and repeated-transfer control fail; not repaired by this analysis.'
            result.append(dict(check_id=id,scope="224 local synthetic core + separately cited pinned inputs; not release",build_sha=BASE,state=state,command="python3 -B run.py run INPUTS DRIVER SERVER PACK VIEWER OUT",evidence_ref="balance.json#input_findings" if id!='25.2' else "world-deltas.jsonl",owner="224",limitation=reason))
    return result
def summary(rows,inp):
    ids=[r['seed'] for r in rows];need(tuple(ids)==SEEDS,"missing, repeated or out-of-order planned world");need(len({r['initial_state'] for r in rows})==len(SEEDS),"aliased seed")
    g=load(inp/'216/groups.json')['08.2'];a=load(inp/'217/matrix.json');e=load(inp/'218/results.json')['core'];d=load(inp/'219/fixture.json')['last_seat'];dig=indexed(lines(inp/'219/digital.jsonl'),'check_id')
    changes=lambda k:[r['delta']['all'][k]['total'] for r in rows]
    return dict(schema_version="224.1",scope="unmodified local synthetic game core with recorded mock rules, read-only loopback dossier API; not human or neural",independent_worlds=len(rows),residents_per_world=100,arm_observations=1600,days=30,currency="UAH",money_unit="minor (0.01 UAH)",time_unit="minutes per resident per 30 days; divide by 60 for hours",units_note="Recorded successful extra work only; selected explicit leisure/sleep actions, not complete diaries. Income: earned wages + dividends + creator + business payouts; not total receipts or cash flow. Debt: remaining loan principal, excluding negative wallets.",world_level_total_deltas={k:changes(k) for k in ('cash','income','debt','work_extra','rest_proxy','living','migrated_district','trips','buys_ok','changed_profession')},bottom_quartile_cash_losses_by_world=[r['delta']['initial_bottom_cash_quartile']['cash']['lower'] for r in rows],subgroups="initial bottom cash quartile (not lowest net worth), initial owners/nonowners; IDs frozen, each world one paired observation",input_findings={'216_care':{'scope':g['counts_scope'],'minutes':g['minutes_by_arm']},'217_preference':{'scope':'open synthetic repeated utterances, not observed labour coercion','always_owner_false':a['always_owner']['false_business'],'explicit_rule_false':a['explicit_text_rule']['false_business'],'never_owner_missed':a['never_owner']['missed_business']},'218_negative_core_contracts':e['core_contract_failures'],'219_offline':{'scope':'separate fixed-order last-seat fixture. G online route unavailable, in-person route waitlisted, not a joined resident or proof that offline status caused denial.','journal':d['journal'],'upstream_item':dig['16.4']['state']},'223_worlds':{'start_state_and_event_hash':8,'end_state_and_event_hash':16}},controls=counterexamples(),missing={'forced_vs_willing_in_worlds':None,'whole_day_work_rest_care':None,'offline_resident_core_outcomes':None,'service_unmet_need_including_nonapplicants':None,'yearly_rental_supply_and_transit_modes':None,'external_comparison':None},limitations="No cohort markers for willingness or offline status in these endpoints. Buying actions count accepted/attempted purchases, not capacity or comprehensive access. Spent living is not rent. No district supply or transit treatment, duplicate delivery, annual follow-up or human interpretation in the pinned 223 experiment. Separate exploratory housing-followup.json has repeat and year for one small core world. Initial intervention can revoke a title as well as grant it; do not mix them as uniform aid.")
def write(out,name,d,jsonl=False):
    (out/name).write_bytes(b''.join(enc(x)+b'\n' for x in d) if jsonl else json.dumps(d,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False).encode()+b'\n')
def main():
    cmd=sys.argv[1]
    if cmd=='tamper':
        check(dict(state='ok',sha256='wrong',events=4),dict(state='ok',sha256='pinned',events=4));return
    need(cmd=='run' and len(sys.argv)==8,"run INPUTS DRIVER SERVER PACK VIEWER OUT")
    inp,driver,server,pack,viewer,out=map(Path,sys.argv[2:]);verify_inputs(inp);refs=indexed(lines(inp/'223/evidence/journal.jsonl'),'world_id')
    rows=[run_world((driver,server,pack,viewer),s,refs) for s in SEEDS]
    result=summary(rows,inp);out.mkdir(exist_ok=True);write(out,'world-deltas.jsonl',rows,True);write(out,'balance.json',result);write(out,'coverage.jsonl',coverage(inp),True)
    print('8 closed starting saves, 16 end journals and core digests, 1600 resident endpoints, 32 coverage rows')
if __name__=='__main__':
    try:main()
    except (ValueError,OSError,subprocess.SubprocessError) as e:print(str(e),file=sys.stderr);sys.exit(2)

