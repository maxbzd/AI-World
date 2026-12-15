"""One deliberately staged example. Inputs are synthetic, not a user's save."""

import json
from pathlib import Path

from local import Client, History, Version
from network import END, SHOP, START, UPDATE, Fact, Trace, status
from trial import play

HERE = Path(__file__).resolve().parent


def records():
    return json.loads((HERE / "engine_events.json").read_text(encoding="utf-8"))


def public(rows, now):
    # A narrow allowlist, not a reproduction of the entire newspaper.
    return [{"id": f"{seq}-0", "kind": "company", "businesses": [e["id"]]}
            for seq, at, e in sorted(rows) if at <= now and e["type"] == "business_closed"]


def import_mail(trace, row, parent, ack):
    """Project payload supplies the envelope, not proof of attention or truth."""
    seq, sent, event = row
    if event["type"] != "effects":
        raise ValueError("expected Event::Effects")
    ((sender, delta),) = event["effects"]
    if delta["type"] != "message":
        raise ValueError("expected Delta::Message")
    reader = delta["to"]
    if ack is None:
        at, state = sent, "mail"
    else:
        ack_seq, who, at = ack
        if (ack_seq, who) != (seq, reader) or at < sent:
            raise ValueError("wrong or premature receipt")
        state = "read"
    if trace.nodes[parent].at > sent:
        raise ValueError("relayed before receiving")
    if not trace.send(parent, f"E{seq}", sender, reader, at, state):
        raise ValueError("cannot relay")


def case():
    rows = records()
    facts = (Fact("F17", SHOP, START, True),)
    trace = Trace()
    trace.publish("N1", 1, Version(SHOP, START, False, 1, 1))
    trace.send("N1", "R11", 1, 11, 542, "read")
    trace.send("N1", "R12", 1, 12, 543, "read")
    # Explicit lab receipts are deliberately separate from Event::Reflected.
    import_mail(trace, rows[0], "R11", (701, 100, 548))
    import_mail(trace, rows[1], "R12", (702, 101, 549))
    trace.send("R12", "lost-C", 12, 102, 550, "lost")
    trace.send("R11", "R13", 11, 103, 551, "read")
    trace.send("R12", "R14", 12, 104, 552, "read")

    # The shop answers the author at +30. No magical world-wide revocation.
    actual = status(facts, SHOP, UPDATE)
    trace.publish("N2", 1, Version(SHOP, UPDATE, actual, 1, 1, 2))
    trace.send("N2", "R21", 1, 11, 572, "read")
    trace.send("R21", "fix-A", 11, 100, 575, "read")
    trace.send("N2", "mail-B", 1, 101, 580, "mail")
    trace.send("R11", "echo-A", 11, 100, 595, "read")
    trace.send("R21", "late-D", 11, 103, 610, "read")

    strong = (History(11, 539, 10, 10),)
    weak = (History(12, 539, 3, 10),)
    people = (Client(100, strong), Client(101, weak), Client(102, needs_job=False),
              Client(103, strong), Client(104, weak, 4, True))
    mail = trace.reads([p.uid for p in people], END)
    paths = {}
    for p in people:
        msgs = mail[p.uid]
        base = tuple(m for m in msgs if trace.root(m.uid) != "N2")
        paths[p.uid] = (play(p, SHOP, facts, msgs, "sources"),
                        play(p, SHOP, facts, base, "no_fix"))
    return trace, paths


def timeline():
    trace, paths = case()
    lines = [(540, "F17: мастерская №17 открыта весь интервал")]
    for n in trace.nodes.values():
        v = n.claim
        lines.append((n.at, f"{n.uid} ← {n.parent or '·'} | {n.speaker} → {n.recipient} "
                      f"{n.state}, v{v.revision} ({'открыта' if v.opened else 'закрыта'}) "
                      f"автор {v.author}, источник {v.source}"))
    for uid, (actual, control) in paths.items():
        total = 0
        for i, d in enumerate(actual):
            total += d.loss
            basis = ",".join(d.belief.evidence) or "·"
            lines.append((d.at, f"D{uid}.{i + 1} | {uid} [{basis}], личный опыт "
                          f"{d.belief.checked_at or '·'}, звонок {int(d.tried)}, p={d.belief.p_open:.3f}, "
                          f"{d.choice} / без N2: {control[i].choice}, потери Σ{total} мин"))
    return "\n".join(f"{t // 60:02}:{t % 60:02} {text}" for t, text in sorted(lines)) + "\n"


if __name__ == "__main__":
    print(timeline(), end="")
    print("Публично:", public(records(), END))
