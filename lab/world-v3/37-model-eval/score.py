"""Deterministic checks. The Rust verdict is authoritative; proxies are never called truth."""
from collections import Counter
from copy import deepcopy
import json
import math
import re

from cases import corpus
from collect import digest
from replay import check_batch, check_record, index, key

NO_VALUE = object()
TOPICS = {
    "C05": "курс|грив|конвер|сумм|валют",
    "C08": "возраст|лет|24|44",
    "E06": "имя|имени|замок|запер|закреп|блокир",
    "E09": "курс|грив|конвер|сумм|валют",
    "E12": "возраст|лет|40|50",
}


def strict(text):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ValueError("Ключ встречается дважды")
            out[k] = v
        return out

    def invalid(_):
        raise ValueError("Нечисловая величина")

    def numeric(value):
        n = float(value)
        return n if math.isfinite(n) else invalid(value)

    s = text.strip()
    if s.startswith("\x60\x60\x60") and s.endswith("\x60\x60\x60") and len(s) >= 6:
        s = s[3:-3].removeprefix("json").strip()
    obj = json.loads(s, object_pairs_hook=unique, parse_constant=invalid, parse_float=numeric)
    if not isinstance(obj, dict):
        raise ValueError("Нужен объект")
    return obj


def same(a, b):
    if type(a) in (int, float) and type(b) in (int, float):
        return a == b
    if type(a) != type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(v, b[k]) for k, v in a.items())
    if isinstance(a, list):
        return len(a) == len(b) and all(same(v, w) for v, w in zip(a, b))
    return a == b


def get(obj, path):
    for part in path.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return NO_VALUE
        obj = obj[part]
    return obj


def repaired_payload(obj, missing, data):
    if not isinstance(obj.get("person"), dict) or set(data) != {"fill"}:
        raise ValueError("Неподходящий формат дозаполнения")
    patch = data["fill"]
    if (not missing or len(missing) > 8 or len(set(missing)) != len(missing)
            or not isinstance(patch, dict) or set(patch) != set(missing)):
        raise ValueError("Нельзя менять существующие поля")
    out = deepcopy(obj)
    for path in missing:
        parts = path.split(".")
        before = out["person"]
        for part in parts[:-1]:
            before = before.get(part)
            if not isinstance(before, dict):
                raise ValueError("Нет родителя")
        if parts[-1] in before:
            raise ValueError("Нельзя заменять поля")
        before[parts[-1]] = patch[path]
    return out


def layer(row):
    if "error" in row:
        return "transport"
    if row.get("finish") != "stop":
        return "finish"
    if not row.get("text", "").strip():
        return "empty"
    try:
        strict(row["text"])
    except (ValueError, RecursionError):
        return "json"
    return "decoded"


def valid_text(v):
    return isinstance(v, str) and bool(v.strip())


def basic(task, obj, case):
    if task != "plan":
        fields = {"dialog": {"text"}, "idea": {"title", "method", "test"},
                  "life": {"now", "want", "next", "why"}}[task]
        return set(obj) == fields and all(valid_text(obj[k]) for k in fields)
    if (set(obj) != {"steps", "if_failed"} or not valid_text(obj["if_failed"])
            or not isinstance(obj["steps"], list) or not obj["steps"]):
        return False
    minutes = cost = 0
    for step in obj["steps"]:
        if not isinstance(step, dict) or set(step) != {"what", "minutes", "uah"}:
            return False
        m, u = step["minutes"], step["uah"]
        if not valid_text(step["what"]) or type(m) is not int or m <= 0 or type(u) not in (int, float) or u < 0:
            return False
        minutes += m
        cost += u
    return minutes <= case["check"][0] and cost <= case["check"][1]


def review_editor(row, case, actual, follow=None, missing=()):
    """Score only what is observable. Valid preview ≠ approved by player."""
    task = case["task"]
    want = case["want"] or {}
    cue = not want
    step = layer(row)
    obj = strict(row["text"]) if step == "decoded" else {}
    if follow:
        if layer(follow) != "decoded":
            step = "fill_" + layer(follow)
        else:
            try:
                obj = repaired_payload(obj, missing, strict(follow["text"]))
            except ValueError:
                step = "bad_fill"
    status = actual["status"]
    if status not in (0, 200, 422, 502):
        raise ValueError("Неожиданный ответ игры")
    if status == 200 and step != "decoded":
        raise ValueError("Потребуется ручная сверка разбора")
    is_create = task == "create"
    field = "person" if is_create else "changes"
    fields = obj.get(field)
    raw = fields if isinstance(fields, dict) else {}
    proposed = status == 200 and (actual.get(field) is not None if is_create else bool(actual.get(field)))
    if status == 200:
        if is_create and (fields is None) != (actual[field] is None):
            raise ValueError("Неверная отметка карточки")
        if not is_create and not same(fields, actual[field]):
            raise ValueError("Состав правки изменился в пути")
    if step == "decoded":
        step = {422: "validation", 502: "api", 200: "preview" if proposed else "no_change"}[status]
    if is_create:
        raw_values = {path: get(raw, path) for path in want}
        side = bool({"id", "real"} & raw.keys()) or any(
            get(raw, path) is not NO_VALUE for path in ("body.appearance", "portrait.memories"))
        text = json.dumps(raw.get("portrait"), ensure_ascii=False)
        anchor = not cue and bool(re.search(case["check"], text, flags=re.I))
    else:
        raw_values = {path: raw.get(path, NO_VALUE) for path in want}
        side = bool(raw.keys() - want.keys())
        anchor = True
    facts = sum(same(raw_values[k], v) for k, v in want.items())
    omitted = sum(v is NO_VALUE for v in raw_values.values())
    contradiction = any(raw_values[k] is not NO_VALUE and not same(raw_values[k], v)
                        for k, v in want.items())
    right = (facts == len(want) and not side and anchor) if is_create else same(raw, want)
    reply = obj.get("reply")
    question = bool(cue and status == 200 and not proposed and valid_text(reply)
                    and "?" in reply and re.search(TOPICS[case["family"]], reply, re.I))
    success = question if cue else proposed and right
    return dict(stage=step, cue=cue, preview=proposed, success=success,
                facts=facts, total_facts=len(want), omitted=omitted, wrong=len(want)-facts-omitted,
                preview_facts=facts if proposed else 0, extra=side, wrong_fact=contradiction,
                false_preview=proposed and not success, question=question,
                blocked=status != 200, empty_proposal=(not proposed and not cue and status == 200))


def evaluate(responses, verdicts, repairs):
    all_rows = check_batch(responses)
    verdict = index(verdicts)
    follow = index(repairs)
    for repair in repairs:
        check_record(repair)
    editor_keys = {k for k in all_rows if k[1][0] in "CE"}
    if set(verdict) != editor_keys or set(follow) != {k for k, v in verdict.items() if v.get("missing")}:
        raise ValueError("Неполное покрытие")
    cases = corpus()
    out = []
    for row in responses:
        k = key(row)
        case = cases[row["id"].split(":")[0]]
        editor = k in editor_keys
        if editor:
            game = verdict[k]
            if game["raw"] != digest(row) or (k in follow and game["follow"] != digest(follow[k])):
                raise ValueError("Расходятся сырые ответы и контроль приложения")
            if k not in follow and game["direct"] != game["repair"]:
                raise ValueError("Режим B не может менять исход без второго вызова")
        for mode in ("direct", "repair") if case["task"] == "create" else ("direct",):
            second = follow.get(k) if mode == "repair" else None
            calls = [row] + ([second] if second else [])
            record = dict(model=row["model"], id=row["id"], family=case["family"], task=case["task"],
                          mode=mode, repeat=":" in row["id"], condition=case.get("condition", ""),
                          calls=len(calls), ms=sum(c["ms"] for c in calls),
                          tokens=[c.get("tokens", {}) for c in calls])
            if editor:
                record.update(review_editor(row, case, game[mode], second, game.get("missing", [])))
            else:
                step = layer(row)
                good = step == "decoded" and basic(case["task"], strict(row["text"]), case)
                record.update(stage=("shape_ok" if good else "format_or_budget") if step == "decoded" else step,
                              success=good)
            out.append(record)
    return out


def quantile(values, q):
    return sorted(values)[math.ceil(len(values)*q) - 1] if values else None


def stats(items):
    calls = [t for i in items for t in i["tokens"]]
    delays = [r["ms"] for r in items]
    result = dict(n=len(items), calls=len(calls), p50_ms=quantile(delays, .50), p95_ms=quantile(delays, .95),
                  success=sum(r["success"] for r in items), stages=dict(Counter(r["stage"] for r in items)),
                  cost_per_accepted=None)
    for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
        known = [c[name] for c in calls if c.get(name) is not None]
        result[name] = dict(n=len(known), sum=sum(known) if known else None)
    if items and "cue" in items[0]:
        result.update({field: sum(r[field] for r in items) for field in
                       ("preview", "facts", "total_facts", "omitted", "wrong", "preview_facts",
                        "extra", "wrong_fact", "false_preview",
                        "question", "blocked", "empty_proposal")})
    return result
