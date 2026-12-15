"""Recompute report aggregates from local synthetic responses, replay and a separate ballot."""
import json
from collections import Counter

from blind import DATA, RISKS, TRAITS, observations, read_input
from cases import SYSTEM, corpus
from collect import MODELS, REPEAT, digest
from guard import impact
from replay import check_record, index, key, read_rows
from score import evaluate, get, layer, review_editor, same, stats, strict


def groups(records):
    out = {}
    for r in records:
        name = r["task"]
        if name == "create":
            name += "." + r["mode"]
        out.setdefault(name, []).append(r)
        if "cue" in r:
            out.setdefault(name + (".question" if r["cue"] else ".explicit"), []).append(r)
            if r["task"] == "edit" and not r["cue"]:
                n = len(corpus()[r["id"].split(":")[0]]["want"])
                out.setdefault(name + (".single" if n == 1 else ".linked"), []).append(r)
        if r["task"] == "life":
            out.setdefault("life." + r["condition"], []).append(r)
    return out


def technical(records):
    return {m: {label: stats(items) for label, items in groups([r for r in records if r["model"] == m]).items()}
            for m in MODELS}


def contrast(by_model, field):
    """One vote per family as well as per paired row. This is not an interval estimate."""
    a, b = MODELS
    x = {r["id"]: r for r in by_model[a]}
    y = {r["id"]: r for r in by_model[b]}
    if not x or x.keys() != y.keys():
        raise ValueError("Неполные пары")
    pairs, families = Counter(), {}
    for code in x:
        l, r = int(x[code][field]), int(y[code][field])
        pairs[f"{l}{r}"] += 1
        families.setdefault(x[code]["family"], []).append(l-r)

    def mean(values):
        return sum(values)/len(values)

    deltas = [mean(d) for d in families.values()]
    loo = [mean(deltas[:i] + deltas[i+1:]) for i in range(len(deltas))] if len(deltas) > 1 else []
    return dict(n_pairs=len(x), n_families=len(families), paired=dict(pairs),
                family_delta=round(mean(deltas), 5),
                loo_range=[round(min(loo), 5), round(max(loo), 5)] if loo else None)


def paired(records, field):
    grouped = {m: groups([r for r in records if r["model"] == m]) for m in MODELS}
    return {label: contrast({m: grouped[m][label] for m in MODELS}, field)
            for label in grouped[next(iter(MODELS))]}


def repeatability(rows, records):
    raw = index(rows)
    known = index([r for r in records if r["mode"] == "direct"])
    out = {}
    for m in MODELS:
        equal, same_grade, changes, comparable = [], [], [], []
        for code in REPEAT:
            first, second = (m, code), (m, code + ":repeat")
            a, b = raw[first], raw[second]
            if layer(a) == layer(b) == "decoded":
                comparable.append(code)
                if same(strict(a["text"]), strict(b["text"])):
                    equal.append(code)
            if known[first]["success"] == known[second]["success"]:
                same_grade.append(code)
            else:
                changes.append(code)
        out[m] = dict(n=len(REPEAT), parsed_both=comparable, same_json=equal,
                      same_technical=same_grade, changed=changes)
    return out


def accounts(calls):
    result = {}
    for m in MODELS:
        items = [c for c in calls if c["model"] == m]
        totals = stats([dict(ms=c["ms"], tokens=[c.get("tokens", {})], success="error" not in c,
                             stage=layer(c)) for c in items])
        totals["responses"] = totals.pop("success")
        result[m] = totals
    return result


def annotation_summary(items):
    graded = [r["grades"] for r in items if r["grades"] is not None]
    counts = dict(n=len(items), grades_n=len(graded), pass_both=sum(r["usable"] for r in items),
                  semantic=dict(Counter(r["verdict"] for r in items)),
                  sums={k: sum(g[k] for g in graded) for k in TRAITS})
    if items[0]["task"] in ("create", "life"):
        counts["events"] = dict(Counter(r["event"] for r in items))
        counts["risks"] = {k: sum(k in r["flags"] for r in items) for k in RISKS}
        counts["start_requested"] = sum(r["id"].startswith("C12.") or r["id"].endswith(".start") for r in items)
        counts["switch_requested"] = sum(r["id"] == "L11.chosen" for r in items)
    return counts


def authored(records, labels):
    reviewed = []
    for r in records:
        if r["mode"] == "repair" or r["repeat"] or r["task"] == "edit":
            continue
        meta = labels[key(r)]
        reviewed.append(dict(**r, **meta, usable=(r["success"] and meta["verdict"] == "yes")))
    out = {}
    for m in MODELS:
        items = [r for r in reviewed if r["model"] == m]
        out[m] = {label: annotation_summary(rr) for label, rr in groups(items).items()}
    # Pair grade comparison only where both sides were scorable.
    graded = index(reviewed)
    ballot = {}
    for code in {r["id"] for r in reviewed}:
        first, second = [graded[(m, code)] for m in MODELS]
        grades = [first["grades"], second["grades"]]
        if any(v is None for v in grades):
            winner = "abstain"
        else:
            l, r = [sum(g.values()) for g in grades]
            winner = first["model"] if l > r else second["model"] if r > l else "tie"
        ballot.setdefault(first["task"], Counter())[winner] += 1
    return dict(observations=out, contrast=paired(reviewed, "usable"), preference=ballot)


def edits(verdicts):
    before = read_input()
    cases = corpus()
    out = {}
    for model in MODELS:
        extra, exact, mistakes, previews, noops, unintended = [], [], [], [], [], []
        examined = 0
        for trial in verdicts:
            code = trial["id"]
            if trial["model"] != model or code[0] != "E" or ":" in code:
                continue
            case = cases[code]
            current = before[case["family"]]
            if current["name"] != case["name"]:
                raise ValueError("Чужая исходная карточка")
            expected = case["want"]
            if any(same(get(current, path), value) for path, value in expected.items()):
                raise ValueError("Пустая исходная правка")
            examined += 1
            result = trial["direct"]
            if not result.get("changes"):
                continue
            previews.append(code)
            change = result["changes"]
            if same(expected, change):
                exact.append(code)
            else:
                mistakes.append(code)
            changed = {k for k, v in change.items() if not same(get(current, k), v)}
            if not changed:
                noops.append(code)
            if set(change) - set(expected):
                extra.append(code)
            if changed - set(expected):
                unintended.append(code)
        out[model] = dict(n=examined, previews=previews, exact=exact, mistakes=mistakes,
                          unrequested=extra, would_change_other=unintended, no_op=noops)
    return out


def ui_stats(verdicts, checks):
    """Count displayed diffs separately from the Rust transport's nonempty maps."""
    inputs = read_input()
    cases = corpus()
    observed = index(checks)
    expected = {key(v): v["direct"]["changes"] for v in verdicts
                if v["id"][0] == "E" and v["direct"]["status"] == 200 and v["direct"]["changes"]}
    if set(observed) != set(expected):
        raise ValueError("Не все ответы проверены в интерфейсе")
    out = {m: dict(server=0, visible=0, correct=0, wrong=[], no_op=[]) for m in MODELS}
    for (m, code), patch in expected.items():
        check = observed[m, code]
        case = cases[code.split(":")[0]]
        before = inputs[case["family"]]
        keys = sorted(k for k, v in patch.items() if not same(get(before, k), v))
        if check.get("source") != "ui_replay" or check["visible"] != keys:
            raise ValueError("Интерфейс не совпал с ожидаемой разницей")
        if ":" in code:
            continue
        tally = out[m]
        tally["server"] += 1
        if not keys:
            tally["no_op"].append(code)
        else:
            tally["visible"] += 1
            if same(patch, case["want"]):
                tally["correct"] += 1
            else:
                tally["wrong"].append(code)
    return out


def echoes(rows):
    # Exploratory diagnostic. A valid shape may repeat the schema's literal labels.
    prompt = SYSTEM["life"]
    schema = json.loads(prompt[prompt.index("{"):prompt.rindex("}")+1])
    answer = {}
    for m in MODELS:
        batch = [r for r in rows if r["model"] == m and r["id"][0] == "L" and ":" not in r["id"]]
        parsed = {r["id"]: strict(r["text"]) for r in batch if layer(r) == "decoded"}
        exact = [k for k, obj in parsed.items() if same(obj, schema)]
        fields = {name: sum(v.get(name) == template for v in parsed.values())
                  for name, template in schema.items()}
        same_pairs = [k.split(".")[0] for k in parsed if k.endswith(".free")
                      and same(parsed[k], parsed.get(k.replace(".free", ".chosen")))]
        answer[m] = dict(n=len(batch), decoded=len(parsed), full_echo=exact,
                         distinct_json=len({digest(v) for v in parsed.values()}),
                         echo_by_key=fields, identical_free_chosen=same_pairs)
    return answer


def compile_report():
    rows = read_rows(DATA / "local.jsonl")
    fills = read_rows(DATA / "fills.jsonl")
    verdicts = read_rows(DATA / "desktop.jsonl")
    screens = read_rows(DATA / "ui.jsonl")
    preflight = read_rows(DATA / "preflight.jsonl")
    first = index(rows)
    preflight_records = []
    for r in preflight:
        check_record(r)
        if ("error" not in r or r["id"] != "C01.0" or r["sha256"] != first[key(r)]["sha256"]):
            raise ValueError("Неизвестный предварительный запрос")
        failed = review_editor(r, corpus()[r["id"]], {"status": 0})
        preflight_records.append(dict(model=r["model"], ms=r["ms"], tokens=[{}], **failed))
    if set(index(preflight)) != {(m, "C01.0") for m in MODELS}:
        raise ValueError("Проверьте учёт ошибок предварительного запуска")
    records = evaluate(rows, verdicts, fills)
    primary = [r for r in records if not r["repeat"]]
    sheet, labels = observations(rows)
    starts = {m: stats([r for r in preflight_records + records if r["model"] == m and
                       ("task" not in r or (r["task"] == "create" and r["mode"] == "direct"))]) for m in MODELS}
    controls = json.loads((DATA / "probes.json").read_text(encoding="utf-8"))
    return dict(local_pairs_sha=digest(rows), desktop_sha=digest(verdicts), blind_sha=sheet,
                probes=dict(n=len(controls), calls=sum(r[-1] for r in controls)),
                controls_sha=digest(controls), exploratory_age_checks=impact(verdicts),
                ui=ui_stats(verdicts, screens), life_echo=echoes(rows),
                primary=technical(primary), with_repeats=technical(records),
                all_calls=accounts(preflight + rows + fills),
                create_direct_including_restart_and_repeats=starts, restarts=accounts(preflight),
                repeatability=repeatability(rows, records), edit_previews=edits(verdicts),
                paired=paired(primary, "success"), paired_incl_repeats=paired(records, "success"),
                analyst=authored(primary, labels))


def as_json():
    return json.dumps(compile_report(), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"


if __name__ == "__main__":
    print(as_json(), end="")
