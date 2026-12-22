"""Replay only #150's recorded delegation, contributions and payout entitlement. No network."""
from dataclasses import dataclass,field

class Invalid(ValueError):pass

def need(test,message):
    if not test:raise Invalid(message)

def pid(v):
    return type(v) is int and 0<v<=0xffffffff

@dataclass
class Team:
    lead:int
    form:str
    share:dict=field(default_factory=dict)
    offers:dict=field(default_factory=dict)
    refused:set=field(default_factory=set)
    labor:dict=field(default_factory=dict)
    nominee:int|None=None

    def __post_init__(self):
        need(pid(self.lead) and self.form in {"solo","cooperative","company"},"invalid team formation")
        self.share[self.lead]=10000

    def step(self,op,actor,record,employee_only):
        k=op["kind"];lead=actor==self.lead;member=actor in self.share
        need(not record["closed_seq"],"operation after product closure")
        if k=="invite":
            who=op.get("resident");bps=op.get("bps")
            need(lead and self.form!="solo" and not record["ready_seq"] and pid(who) and
                 who not in self.offers and who not in self.share and who not in self.refused
                 and who not in employee_only and type(bps) is int and 0<bps<self.share[self.lead]-sum(self.offers.values())
                 and op.get("duty") in {"design","build","check"},"invalid invitation or share")
            self.offers[who]=bps
        elif k in {"accept","decline"}:
            need(actor in self.offers,"unoffered membership")
            bps=self.offers.pop(actor)
            if k=="accept":
                need(not record["ready_seq"] and actor not in employee_only,"closed membership")
                self.share[self.lead]-=bps;self.share[actor]=bps
            else:self.refused.add(actor)
        elif k=="work":
            need(member and not record["ready_seq"],"worker is not an eligible member")
            self.labor[actor]=self.labor.get(actor,0)+30
        elif k=="ready":
            need(lead and not record["ready_seq"] and
                 (self.form!="cooperative" or len(self.share)>=2) and
                 sum(self.labor.values())>=90 and all(self.labor.get(w,0)>=30 for w in self.share),
                 "release lacks current lead or verified member contributions")
            self.offers.clear()
        elif k=="nominate":
            who=op.get("resident")
            need(lead and pid(who) and who!=actor and who in self.share,"invalid nomination")
            self.nominee=who
        elif k=="take_lead":
            need(member and actor==self.nominee,"no prior nomination")
            self.lead=actor;self.nominee=None;self.offers.clear()
        elif k=="leave":
            need(member and not lead,"invalid exit")
            self.share[self.lead]+=self.share.pop(actor)
            if self.nominee==actor:self.nominee=None
        elif k in {"close","cite"}:
            need(lead,"only acting lead may close or cite")
        elif k=="buy":
            need(not member and record["ready_seq"] and actor not in record["buyers"],"invalid buyer")
        elif k!="start":
            raise Invalid("unknown lifecycle operation")
        need(self.lead in self.share and all(v>0 for v in self.share.values()) and sum(self.share.values())==10000,
             "invalid ownership split")

    def expect_payment(self,price,buyer,lines):
        due={who:price*bps//10000 for who,bps in self.share.items()}
        due[self.lead]+=price-sum(due.values())
        due={who:v for who,v in due.items() if v}
        due[buyer]=-price
        # No duplicate recipient, self-purchase, offsetting sham transfer, or credit to former member.
        need(len(lines)==len(due) and dict(lines)==due, "purchase credits do not match entitled recipients")
