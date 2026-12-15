"""Run captured answers through the exact Rust desktop. Never applies a proposal."""
import argparse
import json
from copy import deepcopy
from pathlib import Path

from cases import corpus
from collect import CAP, HERE, MODELS, call, canonical, digest, sequence
from desktop import desktop, response, trial


def key(row):
    return row["model"], row["id"]


def read_rows(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def index(rows):
    keyed = {key(r): r for r in rows}
    if len(rows) != len(keyed):
        raise ValueError("Повтор метки испытания")
    return keyed


def check_record(row):
    if type(row.get("ms")) is not int or row["ms"] < 0:
        raise ValueError("Задержка")
    if row.get("source") != "local" or row.get("model") not in MODELS:
        raise ValueError("Источник")
    if "error" in row:
        if not row["error"] or set(row).intersection(("finish", "text", "tokens")):
            raise ValueError("Противоречивый результат запроса")
        return
    if not isinstance(row.get("text"), str) or not isinstance(row.get("finish"), str):
        raise ValueError("Некорректная запись ответа")
    tok = row.get("tokens", {})
    cnt = [tok.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens")]
    if any(x is not None and (type(x) is not int or x < 0) for x in cnt):
        raise ValueError("Счётчик токенов")
    if None not in cnt and cnt[0] + cnt[1] != cnt[2]:
        raise ValueError("Сумма токенов")


def check_batch(rows):
    keyed = index(rows)
    stamp = json.loads((HERE / "freeze.json").read_text(encoding="utf-8"))
    if stamp["cases_sha256"] != digest(corpus()) or stamp["order"] != sequence():
        raise ValueError("Изменён корпус или порядок")
    expected = {(model, code) for model in MODELS for code in sequence()}
    if set(keyed) != expected:
        raise ValueError("Не тот состав пар")
    ordered = [(m, code) for i, code in enumerate(sequence())
               for m in list(MODELS)[::1 if i % 2 == 0 else -1]]
    if [key(r) for r in rows] != ordered:
        raise ValueError("Стартовый порядок пар")
    for row in rows:
        check_record(row)
        if row["sha256"] != stamp["requests"][row["id"]]:
            raise ValueError("Несопоставимый источник")
    return keyed


def verdict(status, answer):
    if status != 200:
        return {"status": status, "reason": answer["error"].split("Черновик не изменён. ")[-1]}
    if "changes" in answer:
        return {"status": status, "changes": answer["changes"]}
    return {"status": status, "person": digest(answer["person"]) if answer["person"] is not None else None}


def primary(payload, code, case):
    req = deepcopy(payload)
    req.pop("model")
    req.update(seed=370000 + sequence().index(code), max_tokens=CAP[case["task"]])
    return digest(req)


def run_trial(app, row, case, fills, collect_fill=False):
    alias, code = key(row)
    meta = dict(model=alias, id=code, raw=digest(row))
    if row.get("error"):
        err = {"status": 0, "reason": row["error"]}
        return dict(meta, direct=err, repair=err)

    def first(payload):
        if primary(payload, code, case) != row["sha256"]:
            raise ValueError("Запрос игры изменился. Снимите новый манифест и проведите собственный прогон")
        return response(payload, row["text"], row["finish"])

    direct = verdict(*trial(app, code, case, first))
    if len(app.model.requests) != 1:
        raise AssertionError("Число обращений в режиме A")
    if case["task"] == "edit":
        return dict(meta, direct=direct, repair=direct)
    missing = []

    def repaired(payload):
        if len(app.model.requests) == 1:
            return first(payload)
        if len(app.model.requests) != 2:
            raise AssertionError("Повторная попытка дозаполнения")
        ctx = json.loads(payload["messages"][1]["content"])
        missing.extend(ctx["missing"])
        if not 1 <= len(missing) <= 8:
            raise ValueError("Вне лимита адресного ремонта")
        request = dict(payload)
        request.pop("model")
        request.update(seed=371000 + sequence().index(code), max_tokens=CAP["fill"])
        if key(row) not in fills:
            # Intercept the request. Never hold the desktop open during inference.
            meta["pending"] = request
            return response(payload, {"fill": {}})
        follow = fills[key(row)]
        if follow["sha256"] != digest(request) or follow.get("source") != "local":
            raise ValueError("Изменившийся запрос дозаполнения")
        return response(payload, follow.get("text", ""), follow.get("finish", "error"))

    result = verdict(*trial(app, code, case, repaired, fill=True))
    if "pending" in meta:
        if not collect_fill:
            raise RuntimeError(f"Требуется явный запуск fill: {alias}, {code}")
        fills[key(row)] = call(alias, code, meta["pending"])
        return run_trial(app, row, case, fills)
    if not missing and result != direct:
        raise AssertionError((direct, result))
    if missing:
        meta.update(missing=missing, follow=digest(fills[key(row)]))
    return dict(meta, direct=direct, repair=result)


def run(args):
    rows = read_rows(args.responses)
    check_batch(rows)
    cases = corpus()
    if args.live_fill and args.fills.exists():
        raise ValueError("Не пополняйте ранее записанную серию")
    fills = index(read_rows(args.fills)) if args.fills.exists() else {}
    with desktop(args.game, args.exe) as app:
        result = [run_trial(app, row, cases[row["id"].split(":")[0]], fills, args.live_fill)
                  for row in rows if row["id"][0] in "CE"]
    if set(fills) != {key(r) for r in result if r.get("missing")}:
        raise ValueError("Непарное дозаполнение")
    with args.output.open("x", encoding="utf-8") as out:
        for r in result:
            print(canonical(r), file=out)
    if args.live_fill:
        with args.fills.open("x", encoding="utf-8") as out:
            for r in fills.values():
                print(canonical(r), file=out)
    created = sum(r["id"].startswith("C") for r in result)
    print(created, "созданий A/B,", len(result)-created, "правок,", len(fills),
          "дополнительных запросов, исходный состав сохранён")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("game", "exe", "responses", "fills", "output"):
        p.add_argument(arg, type=Path)
    p.add_argument("--live-fill", action="store_true",
                   help="Явно разрешить по одному локальному дозаполнению (на тех же портах)")
    run(p.parse_args())
