"""Controlled workshop cases. Not Studio residents or evidence about game outcomes."""
from copy import deepcopy
from facts import require
from market import market


def workshop(seed=1, demand=10):
    person = dict(id=1, city="kyiv", district="podilskyi", field="engineering",
                  title="Мастер-механик", age=39, schedule="full_time",
                  skills=dict(engineering=42, evidence=39, cooking=25),
                  wage=500_000, available=True, employer=None, student=False, family=True)
    firm = dict(id=1, owner=99, city=person["city"], district=person["district"],
                kind="manufacturing", base=1_100_000, cash=7_700_000, staff={},
                revenue=demand*1_100_000, target=1)
    return dict(residents=[person], firms=[firm], day=180, audit={"log": []},
                seed=seed, food_base=1_100_000, net_bp=8050)


def line_test():
    """Negative controls: no unmet demand; no second skill; new role unavailable."""
    rows = {}
    for label in ("enabled", "disabled", "low_load", "no_evidence", "alias"):
        x = workshop(demand=0 if label == "low_load" else 10)
        if label == "no_evidence":
            x["residents"][0]["skills"]["evidence"] = 0
        if label == "alias":
            x["residents"][0]["title"] = "Специалист второй смены"
        before = deepcopy(x)
        trace = []
        outcome = market(x, "A", new_trade=label != "disabled", trace=trace)
        require(x == before, "probe wrote to source")
        rows[label] = {
            **{k: outcome[k] for k in ("served", "demand", "hires", "special", "separations",
                                       "net", "minutes")},
            "events": [event for event in trace if event[1] != "work"],
            "delivered": [event[4] for event in trace if event[1] == "work"],
        }
    return rows
