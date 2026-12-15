"""Exploratory, not a model: flag an ambiguous age for explicit confirmation.
Never auto-apply or infer an age. Developed after seeing E01; not a hold-out.
"""
import re


def caution(scope, changes, transcript):
    if scope != "age" or set(changes) != {"age"}:
        return "outside"
    # Conservative, not a general parser. Multiple numbers can include a year, not just age.
    tokens = re.findall(r"(?<!\w)\d+(?!\w)", transcript)
    if (len(tokens) != 1 or type(changes["age"]) is not int
            or str(changes["age"]) != tokens[0]
            or re.search(r"не |или |возможно|кажется|[?]", transcript.casefold())):
        return "check"
    return "preview"


def impact(verdicts):
    from cases import corpus
    from collect import MODELS
    from score import same
    all_cases = corpus()
    by_model = {}
    for m in MODELS:
        result = {"correct_check": [], "wrong_check": [], "correct_show": [], "wrong_show": []}
        for trial in verdicts:
            if trial["model"] != m or trial["id"][0] != "E" or ":" in trial["id"]:
                continue
            case = all_cases[trial["id"]]
            patch = trial["direct"].get("changes", {})
            category = caution(case["scope"], patch, case["message"])
            if category == "outside":
                continue
            status = "correct" if same(patch, case["want"]) else "wrong"
            result[status + ("_check" if category == "check" else "_show")].append(trial["id"])
        by_model[m] = result
    return by_model
