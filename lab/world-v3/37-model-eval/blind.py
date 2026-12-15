"""Generate a paired Russian ballot. No alias, seed, delay or token count on the ballot."""
import argparse
import hmac
import json
from pathlib import Path
import re
import secrets

from cases import corpus, SYSTEM
from collect import HERE, MODELS, canonical, digest, sequence
from replay import check_batch, index, read_rows

DATA = HERE / "data"
TRAITS = ("ru", "individual", "specific", "plausible")
EVENTS = {"none", "wish", "offer", "decision", "opened", "existing", "unknown"}
RISKS = ("switch", "business", "profit", "fame", "miss_start", "passive", "conflict",
         "miss_switch", "unclear")
TASKS = {
    "C": "Составить целое досье. Если не хватает однозначных данных — уточнить.",
    "E": "Изменить только запрошенные поля, соблюсти замки и границы.",
}


def sides(seed, code):
    bit = hmac.digest(bytes.fromhex(seed), code.encode(), "sha256")[0] & 1
    return tuple(MODELS)[::1 if not bit else -1]


def ballot(rows, seed, inputs):
    items = index(rows)
    cases = corpus()
    for code in sequence():
        if ":" in code or any((m, code) not in items for m in MODELS):
            continue
        case = cases[code]
        task = case["task"]
        text = case["message"]
        pair = dict(id=code, instruction=TASKS.get(code[0], SYSTEM.get(task)), request=text)
        if task == "edit":
            pair.update(before=inputs[case["family"]], locks=case["locks"], scope=case["scope"])
        for label, m in zip("AB", sides(seed, code)):
            pair[label] = items[m, code].get("text", "")
        yield pair


def read_seed():
    return (DATA / "blind.hex").read_text(encoding="ascii").strip()


def read_input():
    return json.loads((DATA / "before.json").read_text(encoding="utf-8"))


def observations(rows):
    """Decode the researcher's paired sheet; manual labels are data, not a learned judge."""
    seed = read_seed()
    sheet = list(ballot(rows, seed, read_input()))
    expected = {pair["id"] for pair in sheet if pair["id"][0] != "E"}
    found = {}
    for line in (DATA / "review.tsv").read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        code, position, notes, verdict, event, tags, comment = line.split("\t")
        if code not in expected or position not in ("A", "B") or not comment.strip():
            raise ValueError("Разметка: " + code)
        model = sides(seed, code)["AB".index(position)]
        if (model, code) in found or not re.fullmatch(r"[012]{4}|----", notes):
            raise ValueError("Повтор идентификатора или неверный балл: " + code)
        flags = set(tags.split(",")) if tags != "-" else set()
        career = code[0] in "LC"
        start = code.startswith("C12.") or code.endswith(".start")
        if (verdict not in ("yes", "no", "?") or not flags.issubset(RISKS)
                or (career and event not in EVENTS)
                or (not career and (event != "-" or flags))
                or ("miss_start" in flags and not start)
                or ("miss_switch" in flags and code != "L11.chosen")
                or (event == "unknown" and "unclear" not in flags)
                or (verdict == "yes" and flags)):
            raise ValueError("Несовместимые метки: " + code)
        values = None if notes == "----" else dict(zip(TRAITS, map(int, notes)))
        found[model, code] = dict(grades=values, verdict=verdict, event=event, flags=flags)
    if set(found) != {(model, code) for code in expected for model in MODELS}:
        raise ValueError("Нет разметки части пар")
    return digest(sheet), found


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fresh", action="store_true",
                   help="Для нового оценщика; ключ в отдельный файл. Не перезаписывает стенд.")
    p.add_argument("--key-out", type=Path)
    args = p.parse_args()
    if args.fresh != bool(args.key_out):
        p.error("Передавайте --fresh и --key-out вместе")
    raw = read_rows(DATA / "local.jsonl")
    check_batch(raw)
    seed = secrets.token_hex(32) if args.fresh else read_seed()
    if args.fresh:
        with args.key_out.open("x", encoding="ascii") as fh:
            fh.write(seed + "\n")
    for pair in ballot(raw, seed, read_input()):
        print(canonical(pair))
