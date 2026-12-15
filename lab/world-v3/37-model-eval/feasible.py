"""Check that expected fields can pass the actual Studio validator, not literary quality."""
from pathlib import Path
import sys

from cases import corpus
from desktop import desktop, response, trial
from probe import fixture
from score import TOPICS, get, same


def typed(payload, case):
    want = case["want"]
    create = case["task"] == "create"
    if not want:
        subject = TOPICS[case["family"]].split("|")[0]
        fake = {"reply": "Уточните: " + subject + "?"}
        fake.update({"person": None} if create else {"changes": {}})
    elif not create:
        fake = {"reply": "Технический контроль", "changes": want}
    else:
        import json
        fake = json.loads(fixture(payload, "full")["choices"][0]["message"]["content"])
        person = fake["person"]
        person.pop("occupation")
        person["profession"] = "engineer"
        if any(k.startswith("occupation.") for k in want):
            person["occupation"] = {"field": "music"}
        for path, value in want.items():
            node = person
            keys = path.split(".")
            for k in keys[:-1]:
                node = node[k]
            node[keys[-1]] = value
    return response(payload, fake)


def run(root, exe):
    count = 0
    with desktop(root, exe) as app:
        for code, case in corpus().items():
            if case["task"] not in ("create", "edit"):
                continue
            status, value = trial(app, code, case, lambda payload: typed(payload, case))
            assert status == 200 and len(app.model.requests) == 1, (code, status, value)
            if case["task"] == "edit":
                assert same(case["want"], value["changes"])
            elif case["want"]:
                p = value["person"]
                assert all(same(get(p, k), v) for k, v in case["want"].items()), code
                assert p["id"] == app.data["next_id"] and not p["real"]
                assert p["body"]["appearance"] == p["portrait"]["appearance"]["attractiveness"]
            else:
                assert value["person"] is None
            count += 1
    print(count, "совместимых с Rust наборов целевых полей (не смысловая проверка)")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
