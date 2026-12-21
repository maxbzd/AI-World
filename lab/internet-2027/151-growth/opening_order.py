"""Regress native receipt order, not product / request-ID order or process-local memory."""
import argparse
import json
import tempfile
from pathlib import Path

from campaign import ENV, cp, grow, rows, run, seed_catalog, sig


def native_open(exe, path, actor, publisher, request_id, price):
    view = json.loads(run(exe, "--db", path, "view", "--owner", publisher,
                          "--work", 151, "--my", actor, env=ENV))
    ticket = dict(product=dict(owner=publisher, work=151), actor=actor, request_id=request_id,
                  world_id=view["world_id"], snapshot=view["snapshot"], revision=view["revision"],
                  now=view["now"], approved_minor=0 if view["mine"]["licensed"] else price,
                  intent=dict(kind="open_web"))
    result = json.loads(run(exe, "--db", path, "god", "--actor", actor, "--confirm",
                            body=ticket, env=ENV))
    assert result["reason"] == "committed"
    assert result["event_ref"] == ticket["revision"] + 1
    return result["event_ref"], ticket["now"]


def main():
    parser = argparse.ArgumentParser()
    for name in ("stock", "game", "store", "growth"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="order151-") as d:
        root = Path(d)
        baseline = root / "stock.db"
        run(args.stock, "new", "--db", baseline, "--residents", 14, "--seed", 151090)
        run(args.stock, "run", "--db", baseline, "--days", 7, "--mind", "mock", "--parallel", 0)
        frozen = sig(baseline)
        legacy = json.loads(run(args.growth, "--db", baseline, "summary"))
        assert legacy["products"] == [] and sig(baseline) == frozen
        next_stock = root / "next-stock.db"
        next_joint = root / "next-joint.db"
        cp(baseline, next_stock)
        cp(baseline, next_joint)
        for path, exe in [(next_stock, args.stock), (next_joint, args.game)]:
            run(exe, "run", "--db", path, "--days", 1, "--mind", "mock", "--parallel", 0)
        assert sig(next_stock) == sig(next_joint) and sig(baseline) == frozen

        evidence = []
        for first, last in [(3, 1), (1, 3)]:
            old = root / f"catalog149-{first}.db"
            cp(baseline, old)
            seed_catalog(old, args.store)
            order = {}
            for actor in (6, 8, 9, 11, 12, 13):
                # Sorted map key is the reverse of commit order in BOTH scenarios.
                opens = [
                    native_open(args.store, old, actor, pub, f"same-minute-{actor}-{token}",
                                {1: 0, 3: 900}[pub])
                    for pub, token in [(first, "z"), (last, "a")]
                ]
                assert opens[0][1] == opens[1][1] and opens[0][0] + 1 == opens[1][0]
                order[actor] = [x[0] for x in opens]
            direct_events = {seq: json.loads(payload)["record"]["request"]
                             for seq, _, kind, _, payload in rows(old) if kind == "appstores_v1"}
            for actor, seqs in order.items():
                assert [direct_events[seq]["product"]["owner"] for seq in seqs] == [first, last]
                assert [direct_events[seq]["actor"] for seq in seqs] == [actor, actor]
            on_day = sig(old)
            for actor in order:
                assert grow(old, args.growth, actor, "balanced", "plan")["ticket"] is None
            assert sig(old) == on_day
            # Natural choices differ by day. Never edit prices/rights or scores to force
            # a particular product; continue until both staying and switching are exercised.
            comparisons = []
            for day in range(1, 8):
                run(args.game, "run", "--db", old, "--days", 1, "--mind", "mock", "--parallel", 0)
                loaded = root / f"reopened-{first}-{day}.db"
                reloaded_sig = sig(old)
                cp(old, loaded)
                for actor, seqs in order.items():
                    x = grow(old, args.growth, actor, "balanced", "plan")
                    y = grow(loaded, args.growth, actor, "balanced", "plan")
                    for field in ("ticket", "world_id"):
                        assert (x.get(field) is None) == (y.get(field) is None)
                    if x["ticket"] is None:
                        continue
                    assert x["ticket"]["world_id"] != y["ticket"]["world_id"]
                    assert {k:v for k,v in x["ticket"].items() if k!="world_id"} == {
                        k:v for k,v in y["ticket"].items() if k!="world_id"}
                    assert x["factors"] == y["factors"]
                    offered = x["ticket"]["product"]["owner"]
                    penalty = x["factors"]["switching_penalty"]
                    assert (penalty == 0) == (offered == last), (first, last, actor, seqs, offered, penalty)
                    comparisons.append(dict(day=day, actor=actor, receipt_seq=seqs, offered=offered,
                                            switching_penalty=penalty))
                assert sig(old) == sig(loaded) == reloaded_sig
                if {x["switching_penalty"] == 0 for x in comparisons} == {True, False}:
                    break
            else:
                raise AssertionError(f"Expected both stay and switch for {first}->{last}: {comparisons}")
            evidence.append(dict(opened=[first,last], checked=comparisons,
                                 reloaded_unchanged=True, same_day_refused_no_write=len(order)))
        print(json.dumps(dict(seed=151090, old_unmanaged_save_replayed_unchanged=True,
                              read_only=True, cases=evidence), ensure_ascii=False))


if __name__ == "__main__":
    main()
