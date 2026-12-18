"""Explicit open accounting controls. These never dispatch a game command."""
from copy import deepcopy
from audit import need
def closure(cash,claim,share=2500):
    if any(type(i) is not int for i in (cash,claim,share)) or min(cash,claim,share)<0 or share>10000:raise ValueError('invalid amounts')
    paid=min(cash,claim);res=cash-paid;partner=res*share//10000
    return {'firm_cash':0,'creditor_paid':paid,'uncovered_claim':claim-paid,'partner_paid':partner,'owner_paid':res-partner}
def controls():
    # Equal claims across both sides before and after an explicit seven-day arrears interval.
    s={'employer':10000,'household':900,'landlord':0,'salary_payable':0,'salary_receivable':0,'rent_payable':0,'rent_receivable':0}
    history=[]
    def record(day,step,delta):
        before=s.copy()
        for k,v in delta.items():s[k]+=v
        need(sum(s[k] for k in ('employer','household','landlord'))==10900 and s['salary_payable']==s['salary_receivable'] and s['rent_payable']==s['rent_receivable'],step,'balance')
        history.append(dict(day=day,step=step,before=before,after=s.copy()))
    record(0,'salary due',{'salary_payable':6000,'salary_receivable':6000})
    record(1,'rent due but insufficient cash',{'rent_payable':1200,'rent_receivable':1200})
    record(6,'still unpaid',{});record(7,'receipt after seven days',{'employer':-6000,'household':6000,'salary_payable':-6000,'salary_receivable':-6000})
    record(7,'clear rent arrears',{'household':-1200,'landlord':1200,'rent_payable':-1200,'rent_receivable':-1200})
    need(s['household']==5700 and s['landlord']==1200 and s['employer']==4000,'rent','settlement')
    base={'roles':['founder','partner'],'owner_basis_points':[7500,2500],'prototype':'firm-A','pending_order':{'id':'order-1','claim':4000,'debtor':'firm-A'},'cash':2500}
    leave=deepcopy(base);leave['roles'].remove('partner')
    # Compare all commercial rights and the unpaid order, not just the person roster.
    need({k:v for k,v in base.items() if k!='roles'}=={k:v for k,v in leave.items() if k!='roles'},'partner leaves','lost claim')
    loss=closure(2500,4000);need(loss==dict(firm_cash=0,creditor_paid=2500,uncovered_claim=1500,partner_paid=0,owner_paid=0),'insolvency','lost debt')
    tie=closure(2224690,0);need(tie['owner_paid']+tie['partner_paid']==2224690,'closure','rounding drift')
    return dict(scope='hand-authored synthetic lab reference only; not implemented game semantics',rent_and_salary=history,
        partner_exit={'before':base,'after':leave},insolvent_liquidation=loss,balanced_rounding_tie=tie)
