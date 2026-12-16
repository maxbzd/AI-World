"""Read local synthetic SQLite only. Independent cash and provenance oracle for #155."""
import hashlib
import json
import sqlite3
from contextlib import closing


def rows(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        yield from db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq")


def audit(path, info):
    if not __debug__:
        raise RuntimeError("Do not disable assertions")
    digest = hashlib.sha256()
    expected, holds, reads, orders, paid = {}, {}, {}, {}, {}
    keys, trail = set(), []
    money = dict(held=0, spent=0, returned=0, gross=0, till=0, author=0, customers=0)
    campaign = company = owner = rate = author = None
    closed = False
    total_minutes = legacy = 0
    for pos, row in enumerate(rows(path), 1):
        seq, t, kind, subject, payload = row
        assert pos == seq
        digest.update((json.dumps(row, separators=(",", ":")) + "\n").encode())
        assert (kind == "payment") == (seq in expected)
        if kind == "creator_income" and subject == info.get("author"):
            legacy += json.loads(payload)["amount_minor"]
        if kind not in {"payment", "advertising"}:
            continue
        assert subject is None and (not closed or kind == "payment")
        event = json.loads(payload)
        record = event["record"]
        assert record["payload_version"] == 1 and event["type"] == kind
        cmd = record["command"]
        assert cmd["world_id"] == f"lab152-{info['seed']}-{info['mode']}"
        assert cmd["expected_minute"] == t and cmd["expected_revision"] == seq - 1
        key = cmd["request_id"]
        assert key not in keys
        keys.add(key)
        actor = cmd["actor"]
        entry = {"seq": seq, "at": t, "actor": actor}
        if kind == "advertising":
            assert record["label"] == "Реклама · вымышленный мир AI World"
            [(op, body)] = cmd["action"].items()
            source = record["source_seq"]
            bills = record["payments"]
            entry.update(kind=op, source=source)
            if op == "book":
                assert campaign is None and source is None
                campaign, company, owner = seq, body["company"], actor
                o = body["offer"]
                rate, author, service = o["rate_minor"], o["author"], o["service"]
                assert (campaign, author, o["post_id"], o["app_id"]) == (
                    info["campaign"], info["author"], info["post"], info["app"])
                assert o["world_id"] == cmd["world_id"] and o["topic"] == "work"
                assert len(bills) == min(8, body["budget_minor"] // rate)
                assert body["budget_minor"] == 600 and body["pass_minor"] == 12345
                entry.update(post=o["post_id"], app=o["app_id"], cap=body["budget_minor"],
                             rate=rate, author=author, company=company, label=record["label"])
            else:
                assert campaign == body["campaign"]
                if op == "read":
                    assert len(bills) == 1 and source == campaign and actor not in reads
                    assert actor not in (owner, author)
                    assert body["start"] + body["minutes"] == t < o["expires"]
                    assert 1 <= body["minutes"] <= 8 and o["created"] <= body["week"] <= body["start"]
                    total_minutes += body["minutes"]
                    reads[actor] = seq
                    entry["minutes"] = body["minutes"]
                elif op == "apply":
                    assert not bills and actor not in orders and source == body["impression"] == reads[actor]
                    orders[actor] = seq
                elif op == "buy":
                    assert len(bills) == 1 and actor not in paid and source == body["application"] == orders[actor]
                    assert body["price_minor"] == 12345
                    paid[actor] = seq
                else:
                    assert op == "close" and actor == owner and source == campaign and len(bills) == len(holds)
                    closed = True
            for i, bill in enumerate(bills):
                expected[seq + i + 1] = (bill, op, actor, source)
        else:
            bill, parent, who, source = expected.pop(seq)
            assert bill == cmd
            terms, move = cmd["terms"], record["movement"]
            assert terms["currency"] == "UAH" and terms["fee_minor"] == 0 and terms["service"] == service
            assert move["service"] == 0 and sum(move.values()) == 0
            basis = terms["basis_ref"]
            assert basis["world_id"] == cmd["world_id"] and basis["version"] == 1
            operation = cmd["kind"]
            op = operation if isinstance(operation, str) else next(iter(operation))
            tx = record["transaction_id"]
            amount = terms["amount_minor"]
            assert (op, parent) in {("hold", "book"), ("capture", "read"), ("pay", "buy"), ("cancel", "close")}
            entry.update(kind=op, transaction=tx, amount=amount)
            if op == "pay":
                assert terms["payer"] == {"resident": who} and terms["recipient"] == {"business": company}
                assert actor == who and basis["kind"] == "ad_pass" and basis["id"] == source
                assert tx == seq and amount == 12345 and record["status"] == "settled"
                assert (move["payer"], move["recipient"], move["held_minor"]) == (-amount, amount, 0)
                money["gross"] += amount
                money["customers"] += move["payer"]
                money["till"] += move["recipient"]
            else:
                assert terms["payer"] == {"business": company} and terms["recipient"] == {"resident": author}
                assert actor == owner and basis["kind"] == "ad_slot" and amount == rate and basis["id"] == tx
                money["till"] += move["payer"]
                money["author"] += move["recipient"]
                if op == "hold":
                    assert tx == seq and record["status"] == "held" and not record["source_refs"]
                    holds[tx] = terms
                    money["held"] += amount
                    assert (move["payer"],move["recipient"],move["held_minor"]) == (-amount, 0, amount)
                else:
                    assert holds.pop(tx) == terms and record["source_refs"] == [tx]
                    assert operation[op]["transaction_id"] == tx
                    assert move["held_minor"] == -amount
                    if op == "capture":
                        assert record["status"] == "settled" and (move["payer"],move["recipient"]) == (0,amount)
                        money["spent"] += amount
                    else:
                        assert record["status"] == "cancelled" and (move["payer"],move["recipient"]) == (amount,0)
                        money["returned"] += amount
        trail.append(entry)
    assert pos == info["events"] and not expected and not holds
    if info.get("mode"):
        assert closed == (info["mode"] != "control")
        assert (len(reads),len(orders),len(paid)) == (info["impressions"],info["applications"],info["purchases"])
        assert total_minutes == info["sponsored_minutes"] <= info["read_minutes"]
        for name in ("held", "spent", "returned", "gross"):
            assert info[name] == money[name]
        assert money["held"] == money["spent"] + money["returned"]
        assert money["till"] == money["gross"] - money["spent"]
        assert money["customers"] == -money["gross"]
        assert money["author"] == money["spent"]
        assert legacy == info["legacy"] and legacy+money["author"] == max(info["estimate"],money["author"])
    else:
        assert not trail
    return digest.hexdigest(), {"chain":trail, "cash":money}
