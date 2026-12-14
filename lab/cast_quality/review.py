"""Слепая ручная проверка: лист проверяющего отдельно от ключа A/B."""

import hashlib
import secrets
from collections import defaultdict

from .cards import Invalid, leaves, materialize


def masked(case, row):
    try:
        card = materialize(case.before, row, case.locked)
    except Invalid:
        card = None
    data = {"card": card, "reply": row.get("reply") if isinstance(row.get("reply"), str) else ""}
    if card is None:
        # Можно читать текст даже при плохой форме. Не показываем автооценку и метки источника.
        data["unparsed"] = {k: row[k] for k in ("changes", "card") if k in row}
    return data


def sheets(cases, a, b, seed=None):
    if seed is None:
        seed = secrets.token_hex(16)

    def order(key, label):
        return hashlib.sha256(f"{label}\0{seed}\0{key}".encode()).digest()

    strata = defaultdict(list)
    for case in cases.values():
        strata[case.split, case.mode, case.lang].append(case.id)
    left_a = {
        key for group in strata.values()
        for key in sorted(group, key=lambda k: order(k, "side"))[:len(group) // 2]
    }

    key_file = {"review_schema": 1, "seed": seed, "left": {}}
    records = []
    for key in sorted(cases, key=lambda k: order(k, "order")):
        on_left = key in left_a
        key_file["left"][key] = "A" if on_left else "B"
        case = cases[key]
        first, second = (a[key], b[key]) if on_left else (b[key], a[key])
        source = leaves(case.before)
        text_edit = any(path.startswith("portrait.") and isinstance(source.get(path), (str, list))
                        for path in case.required)
        records.append({
            "input": case.prompt(),
            "left": masked(case, first),
            "right": masked(case, second),
            "rate_text": case.mode == "create" or text_edit,
        })
    return records, key_file
