"""Independent classification, money reconciliation and compact report for campaign.py."""
import argparse
import collections
import json
from pathlib import Path
from statistics import median

p = argparse.ArgumentParser()
p.add_argument("raw", type=Path)
p.add_argument("output",type=Path)
args = p.parse_args()
runs = json.loads(args.raw.read_text())
seeds = [row["seed"] for row in runs]
assert seeds == [133001,133002] or seeds == list(range(133011,133019))


def audit(row):
    case = row["case"]
    orders, packages, awards = {}, {}, collections.defaultdict(lambda:[0,0])
    checked, accepted = [], {}
    work, retries = 0, 0
    for item in case["trace"]:
        seq, actor, intent = item["seq"], item["actor"], item["action"]
        op = intent["op"]
        retries += int(item["retry"])
        if op == "open":
            orders[seq] = dict(terms=intent["terms"], buyer=actor)
        elif op == "select":
            orders[intent["order"]]["worker"] = intent["worker"]
        elif op == "list":
            packages[seq] = (actor, intent["terms"])
        elif op == "hire":
            worker, terms = packages[intent["package"]]
            orders[seq] = dict(terms=terms,worker=worker,buyer=actor)
        elif op == "submit":
            key = intent["order"]
            assert key == intent["for_order"]
            o = orders[key]
            assert o["worker"] == actor
            brief = o["terms"]["brief"]
            values = intent["weekly_uah"]
            weights = [1,1,1,1] if brief["split"]=="equal" else [2,1,1,1]
            gold = [n * brief["reserve_uah"] // sum(weights) for n in weights]
            nominal = len(values)==4 and min(values)>=100
            summed = nominal and sum(values)==brief["reserve_uah"]
            checked.append([key, seq, values==gold, nominal, summed])
        elif op in ("accept", "resolve"):
            accepted[intent["order"]] = op
        if item["transfer"]:
            t = item["transfer"]
            key = intent["order"]
            o = orders[key]
            assert [t["buyer"],t["worker"],t["service"]] == [
                o["buyer"], o["worker"], o["terms"]["service"]]
            paid, fee = t["gross_minor"], t["fee_minor"]
            assert paid > fee >= 0
            assert [x-y for x,y in zip(item["after"],item["before"])] == [-paid,paid-fee,fee]
            assert op != "approve" or fee == 0
            awards[key][0] += paid
            awards[key][1] += fee
        work += item["cost"]

    # Actual accepted transfers decide C, not the tag printed by a grader.
    # Every wrong final submission was also tried via explicit Accept.
    wrong = [case for case in checked if not case[2]]
    rejected = sum(r[2]=="requirements" for r in case["rejections"])
    assert len(wrong) == rejected
    for key, op in accepted.items():
        gold = [c[2] for c in checked if c[0]==key][-1]
        assert op=="resolve" or gold
        gross = orders[key]["terms"]["price_minor"]
        if not gold:
            gross //= 2
        assert awards[key] == [gross, gross*345//12345]
    if case["status"] in ("returned","paid"):
        assert sorted(awards.values()) == [[6172,172],[12345,345]]
        assert work == sum(t[2] for t in case["observed"]["work"]) == 180
    assert work == case["observed"]["work_min"]
    false_a = sum(int(c[3]) for c in wrong)
    false_b = sum(int(c[4]) for c in wrong)
    first = case.get("first_rank", [])
    back = case.get("return_rank", [])
    if back:
        assert {b["worker"] for b in back} == {b["worker"] for b in first}
        assert all(b["reviews"]==1 for b in back)
    return dict(seed=row["seed"],status=case["status"],busy_days=case["busy_days"],
                actors=case.get("ids",[]), checks=len(checked), wrong=len(wrong),
                false_A=false_a,false_B=false_b,false_C=len(wrong)-rejected,
                retries=retries,rejections=len(case["rejections"]),
                first_top=first[0]["worker"] if first else None,
                return_top=back[0]["worker"] if back else None,
                awards=awards, normalized_sha256=row["normalized_sha256"],
                baseline=row["base"], off=row["off"],off_repeat=row["off_repeat"],
                shadow=row["shadow"], off_shadow_equal=row["off_shadow_equal"],
                changed=dict(row["changed"],**case["observed"]),
                changed_repeat=row["changed_repeat"])


data=[audit(row) for row in runs]
summary={k:sum(r[k] for r in data) for k in ("wrong","checks","false_A","false_B","false_C","retries","rejections")}
summary["status"]=dict(collections.Counter(r["status"] for r in data))
summary["reject_reasons"]=dict(collections.Counter(x[2] for r in runs for x in r["case"]["rejections"]))
summary["top_changed"]=sum(r["return_top"] is not None and r["return_top"]!=r["first_top"] for r in data)
for mode in ["baseline","off","shadow","changed"]:
    aggregate = {k:sum(r[mode][k] for r in data) for k in
                 ("events","meetings","sessions","session_min","optional","optional_min","actions","orders")}
    for k in ["wall_us","rss_kib","owner_us","clock_us","peak_kib"]:
        if k in data[0][mode]:
            aggregate["median_"+k]=median(r[mode][k] for r in data)
    summary[mode]=aggregate
print(json.dumps(summary, ensure_ascii=False, indent=2))
args.output.write_text(json.dumps(dict(summary=summary,rows=data,example=runs[0]["case"]),
                                  ensure_ascii=False,indent=2)+"\n")
