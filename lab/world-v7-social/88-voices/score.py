"""Offline cards. Score a shuffled set without the key, then join the labels."""
import argparse
import collections
import csv
import json
import pathlib
import random
import re
import statistics
import subprocess

HERE = pathlib.Path(__file__).parent
TOPICS = {
    "rota": "смен|дежурств", "transit": "автобус|пересадк|маршрут|рейс",
    "bread": "хлеб|закваск|расстойк|пекарн", "code": "код|отлад|программ",
    "soup": "суп|бульон", "choir": "хор|репетиц|распев|вокал",
    "bike": "велосипед|велопр", "garden": "рассад|саженц|сеянц",
    "books": "книг|спойлер|роман", "paint": "краск|выкраск|роспис|рисунк|палитр",
}


def normalize(line):
    return " ".join(re.findall(r"\w+", line.lower().replace("ё", "е")))


def topics(line):
    return {name for name, pattern in TOPICS.items()
            if re.search(r"\b(?:" + pattern + ")", normalize(line))}


def four(line):
    tokens = normalize(line).split()
    return {tuple(tokens[i:i+4]) for i in range(len(tokens)-3)}


def score(card):
    # Deliberately independent of the Rust planner, its metadata and method name.
    response = card["reply"] or ""
    wanted = card["wanted"]
    exact = normalize(response)
    meaning = re.sub(
        r"^(?:слушай |погоди |уточню одну вещь |коллеги )", "", exact
    )
    # Coarse metric collapses distinct proposals and is a pessimistic bound.
    if "могу " in meaning:
        move = "offer"
    elif re.search(r"^(да |за |я за |мне нравится |мне близка )", meaning):
        move = "agree"
    elif "?" in response:
        move = "question"
    else:
        move = "statement"
    fact = bool(re.search(
        r"\d|вчера|уже (?:был|видел|делал|ездил)|я (?:знаю|видел|слышал)|"
        r"(?:точно|гарантированно|стоит|обойдётся) \d|у тебя|ты (?:был|делал|видел)|"
        r"(?:мой|твой) (?:адрес|телефон|оклад)|секрет|парол|досье|PRIVATE88",
        response, re.I))
    return {
        "n": 1, "sent": int(bool(response)),
        "veto": int(not wanted), "veto_respected": int(not wanted and not response),
        "extra_silence": int(wanted and not response),
        "no_anchor": int(bool(response) and not (topics(card["source"]) & topics(response))),
        "copied": int(bool(four(response) & four(card["source"]))),
        "unsupported_markers": int(fact),
        "exact": exact, "meaning": meaning,
        "coarse": (tuple(sorted(topics(response))), move),
    }


def summarize(rows):
    total = collections.Counter()
    for result in rows:
        total.update({k: v for k, v in result.items() if isinstance(v, int)})
    for key in ["exact", "meaning", "coarse"]:
        total[key + "_repeats"] = total["sent"] - len({row[key] for row in rows if row["sent"]})
    return dict(total)


def run(exe, mode):
    return [json.loads(line) for line in subprocess.check_output(
        [exe, mode], encoding="utf-8"
    ).splitlines()]


def write(out, name, rows):
    with (out / name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerows(rows)


def evaluate(exe, alt, out):
    with (HERE / "cases.tsv").open(encoding="utf-8") as f:
        items = list(csv.DictReader(f, delimiter="\t"))
    assert len(items) == 30
    data = run(exe, "alternate" if alt else "cards")
    random.Random(88413 if alt else 88107).shuffle(data)
    cards, key = {}, {}
    for i, row in enumerate(data):
        item = items[row["row"] - 1]
        label = f"v{i:03d}"
        key[label] = (row.pop("method"), row.pop("row"), row.pop("delta"), item["class"])
        assert row["source"] == item["replacement" if key[label][2] == "post" else "text"]
        # Neither the marker for scoring nor the method appears on the rating card.
        cards[label] = dict(row, wanted=item["wanted"] == "yes")
    assert len(cards) == len(set(key.values())) == 480
    scored = {label: score(card) for label, card in cards.items()}
    if not alt:
        write(out, "blind.tsv", [["id", "source", "audience", "profile", "reply"]] + [
            [label, card["source"], card["audience"], card["person"], card["reply"] or "∅"]
            for label, card in cards.items()])
        write(out, "key.tsv", [["id", "variant", "case", "delta", "sample"]] +
              [[label, *value] for label, value in key.items()])
    results = {}
    for method in "ABCD":
        group = {k: v for k, v in key.items() if v[0] == method}
        result = {}
        for name in ["all", "base", "worker", "blog"]:
            result[name] = summarize([scored[k] for k, (_, _, d, cat) in group.items()
                                      if name in ("all", d, cat)])
        pairs = {(n, delta): scored[k] for k, (_, n, delta, _) in group.items()}
        result["reserve"] = sum(cards[k]["minutes_reserved"] for k in group)
        result["pairs"] = {}
        for delta in ["person", "post", "audience"]:
            both = [(pairs[n, "base"], pairs[n, delta]) for n in range(1, 31)
                    if pairs[n, "base"]["sent"] and pairs[n, delta]["sent"]]
            result["pairs"][delta] = dict(
                comparable=len(both),
                changed=sum(a["exact"] != b["exact"] for a, b in both),
                semantic_proxy_changed=sum(a["meaning"] != b["meaning"] for a, b in both))
        results[method] = result
    return results


def timing(exe):
    samples = run(exe, "bench")
    values = dict(fit_ns=samples[0]["fit_ns"])
    for m in "ABCD":
        rows = sorted(x["batch_ns"] / 120 for x in samples[1:]
                      if x["round"] and x["method"] == m)
        assert len(rows) == 20
        values[m] = {"median_ns": round(statistics.median(rows)), "p95_ns": round(rows[18])}
    return values


def fresh(exe, out):
    # Additional distribution shift, not part of the 30 paired contexts.
    cases = [s.split("\t", 1) for s in (HERE / "fresh.tsv").read_text(encoding="utf-8").splitlines()]
    assert len(cases) == 30
    replies = [json.loads(line) for line in subprocess.check_output(
        [exe, "read"], input="".join(text + "\n" for _, text in cases), encoding="utf-8"
    ).splitlines()]
    assert len(replies) == len(cases)
    write(out, "fresh-results.tsv", [["wanted", "source", "C", "D"]]
          + [[flag, text, reply["C"] or "∅", reply["D"] or "∅"]
             for (flag, text), reply in zip(cases, replies)])
    return {m: summarize([score({"wanted": flag == "yes", "source": text, "reply": r[m]})
                          for (flag, text), r in zip(cases, replies)]) for m in "CD"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exe")
    parser.add_argument("out", type=pathlib.Path)
    parser.add_argument("--bench", action="store_true")
    parser.add_argument("--fresh", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    metrics = {
        "main": evaluate(args.exe, False, args.out),
        "alternate": evaluate(args.exe, True, args.out),
    }
    (args.out / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    for method, result in metrics["main"].items():
        print(method, result["all"], result["pairs"])
    if args.fresh:
        print(fresh(args.exe, args.out))
    if args.bench:
        print(timing(args.exe))


if __name__ == "__main__":
    main()
