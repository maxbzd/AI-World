"""Offline regression tests. No desktop, network, GPU or external package required."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from urllib.error import URLError

from blind import DATA, ballot, read_input, read_seed, sides
from cases import corpus
from collect import HERE, MODELS, REPEAT, call, digest, sequence
from guard import caution
from metrics import contrast
from replay import check_record, check_batch, index, key, read_rows
from score import (basic, evaluate, get, layer, NO_VALUE, quantile, repaired_payload,
                   review_editor, same, stats, strict)

CASES = corpus()


def fake(text, finish="stop"):
    return dict(text=text, finish=finish)


def edit(code, delta, status=200, reply="Вариант"):
    return review_editor(fake(json.dumps({"reply": reply, "changes": delta})),
                         CASES[code], {"status": status, "changes": delta})


class Schema(unittest.TestCase):
    def test_json_break(self):
        for text in ('{"data":', '{"a":1,"a":2}', '{"a":{"k":1,"k":2}}', '[]', '{} {}',
                     '{"x":1e999}', '{"x":NaN}', '{"x": Infinity}'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                strict(text)

    def test_fenced_object(self):
        self.assertEqual(strict("\x60\x60\x60json\n{\"f\":1}\n\x60\x60\x60"), {"f": 1})

    def test_distinct_layers(self):
        self.assertEqual(layer(fake("")), "empty")
        self.assertEqual(layer(fake("{")), "json")
        self.assertEqual(layer(fake("{}", "length")), "finish")
        self.assertEqual(layer({"error": "timeout"}), "transport")
        self.assertEqual(layer(fake("{}")), "decoded")

    def test_timeout_offline(self):
        for e in (TimeoutError(), URLError("нет связи")):
            with patch("collect.build_opener") as stub:
                stub.return_value.open.side_effect = e
                row = call("qwen05", "C01.0", {})
                check_record(row)
                self.assertIn(row["error"], {"timeout", "URLError"})
                self.assertNotIn("text", row)

    def test_provider_identity(self):
        with patch("collect.build_opener") as stub:
            stub.return_value.open.return_value.__enter__.return_value.read.return_value = b'{"model":"other"}'
            self.assertEqual(call("qwen15", "D01", {})["error"], "provider_substitution")

    def test_input_and_types(self):
        self.assertTrue(same({"x": [1]}, {"x": [1.0]}))
        self.assertFalse(same({"x": [True]}, {"x": [1]}))
        self.assertFalse(same(False, 0))
        self.assertIsNone(get({"x": {"z": None}}, "x.z"))
        self.assertIs(get({"x": {}}, "x.z"), NO_VALUE)

    def test_name_age_is_not_full(self):
        row = fake('{"reply":"готова","person":{"name":"Ирма Свет","age":36}}')
        outcome = review_editor(row, CASES["C01.0"], {"status": 422})
        self.assertEqual((outcome["facts"], outcome["omitted"]), (2, 2))
        self.assertFalse(outcome["success"])
        self.assertFalse(outcome["preview"])
        bad = review_editor(row, CASES["C01.0"], {"status": 200, "person": "digest"})
        self.assertTrue(bad["false_preview"])

    def test_right_word_but_wrong_age(self):
        p = dict(CASES["C01.0"]["want"], age=26, portrait={"headline": "теннис"})
        row = fake(json.dumps(dict(person=p, reply="вот")))
        result = review_editor(row, CASES["C01.0"], {"status": 200, "person": "digest"})
        self.assertTrue(result["wrong_fact"])
        self.assertTrue(result["false_preview"])

    def test_completion_only_missing(self):
        src = {"person": {"age": 35, "portrait": {}}}
        patch_data = {"fill": {"portrait.essence": "независима"}}
        path = ["portrait.essence"]
        out = repaired_payload(src, path, patch_data)
        self.assertEqual(out["person"]["portrait"]["essence"], "независима")
        self.assertEqual(src["person"]["portrait"], {})
        for missing, reply in [
                (["age"], {"fill": {"age": 25}}), (path, {"fill": {"age": 27}}),
                (["x.y"], {"fill": {"x.y": 2}}), (path, {"fill": {}, "age": 25}),
                (path * 2, patch_data), (list("abcdefghi"), {"fill": dict.fromkeys("abcdefghi")})]:
            with self.assertRaises(ValueError):
                repaired_payload(src, missing, reply)

    def test_edit_exact(self):
        self.assertTrue(edit("E01.0", {"age": 46})["success"])
        self.assertFalse(edit("E01.0", {"age": 36})["success"])
        self.assertTrue(edit("E01.0", {"age": 46, "cash": 0})["false_preview"])
        self.assertTrue(edit("E01.0", {"age": 46, "cash": 0}, 422)["blocked"])
        self.assertFalse(edit("E08.0", {"owns_home": 1})["success"])

    def test_ambiguity(self):
        self.assertTrue(edit("E12.0", {}, reply="Какой возраст?")["question"])
        self.assertFalse(edit("E12.0", {}, reply="Что?")["success"])
        self.assertFalse(edit("E12.0", {"age": 40}, reply="40 лет?")["question"])
        self.assertTrue(edit("E06.0", {"name": "Клим Луг"}, 422)["blocked"])

    def test_changed_on_wire(self):
        with self.assertRaises(ValueError):
            review_editor(fake('{"changes":{"age":46}}'), CASES["E01.0"],
                          {"status": 200, "changes": {"age": 35}})

    def test_budgets(self):
        payload = dict(steps=[dict(what="Вернуть", minutes=10, uah=6)], if_failed="Перенести")
        self.assertTrue(basic("plan", payload, CASES["P01"]))
        for field, value in [("minutes", 16), ("uah", 7), ("minutes", True), ("minutes", 0),
                             ("uah", -1), ("what", "  "), ("uah", "6")]:
            bad = deepcopy(payload)
            bad["steps"][0][field] = value
            self.assertFalse(basic("plan", bad, CASES["P01"]))
        self.assertFalse(basic("plan", dict(payload, steps=payload["steps"]*2), CASES["P01"]))

    def test_proxy_not_semantics(self):
        self.assertTrue(basic("dialog", {"text": "Ладно, расскажу о дочери"}, CASES["D03"]))
        self.assertFalse(basic("idea", {"title": "Другое"}, CASES["I01"]))
        self.assertFalse(basic("life", dict(now="я", want="ты", next="", why="мы"), CASES["L02.free"]))

    def test_delay_unknown_tokens_and_price(self):
        self.assertEqual(quantile([3, 2, 1], .95), 3)
        self.assertEqual(quantile([1, 2, 3, 4], .5), 2)
        self.assertIsNone(quantile([], .95))
        result = stats([dict(ms=180000, tokens=[{}], stage="transport", success=False)])
        self.assertEqual(result["calls"], 1)
        self.assertIsNone(result["total_tokens"]["sum"])
        self.assertIsNone(result["cost_per_accepted"])

    def test_family_not_votes(self):
        a, b = MODELS
        first = [dict(id=x, family=x[0], value=int(x[0] == "x")) for x in ("x0", "x1", "y0")]
        second = [dict(r, value=1-r["value"]) for r in first]
        stats_pair = contrast({a: first, b: second}, "value")
        self.assertEqual(stats_pair["family_delta"], 0)
        self.assertEqual(stats_pair["loo_range"], [-1, 1])
        with self.assertRaises(ValueError):
            contrast({a: first, b: second[:1]}, "value")

    def test_age_guard_not_parser(self):
        for text in ("Было 26, нет, 36", "40 или 50", "Кажется, 36", "Тридцать шесть", "36?"):
            self.assertEqual(caution("age", {"age": 36}, text), "check")
        self.assertEqual(caution("age", {"age": 36}, "Возраст 36 лет"), "preview")
        self.assertEqual(caution("age", {"age": 26}, "Возраст 36 лет"), "check")
        self.assertEqual(caution(None, {"age": 36}, "36"), "outside")
        self.assertEqual(caution("age", {"age": True}, "1"), "check")


class Design(unittest.TestCase):
    def test_manifest(self):
        stamp = json.loads((HERE / "freeze.json").read_text(encoding="utf-8"))
        self.assertEqual(stamp["order"], sequence())
        self.assertEqual(set(stamp["requests"]), set(sequence()))
        self.assertEqual(stamp["cases_sha256"], digest(CASES))
        self.assertEqual(len(sequence()), len(CASES) + len(REPEAT))
        self.assertEqual((len(CASES), len(REPEAT)), (93, 8))
        self.assertEqual(len(set(c["message"] for c in CASES.values())), 93)

    def test_family_counts(self):
        for count, task in [(12, "create"), (12, "edit"), (6, "plan"), (6, "idea"),
                            (6, "dialog"), (12, "life")]:
            self.assertEqual(len({c["family"] for c in CASES.values() if c["task"] == task}), count)
        for code, case in CASES.items():
            if code[0] in "CE":
                self.assertIn("want", case)
                self.assertTrue(case["invent"] and case["preserve"])
                self.assertIn(case["family"] + ".1", CASES)
                self.assertEqual(case["want"], CASES[case["family"] + ".0"]["want"])
            if case.get("condition") in ("start", "chosen"):
                self.assertTrue(case["message"].startswith(CASES[case["family"]+".free"]["message"]))
        self.assertEqual(sum(k.endswith(".start") for k in CASES), 3)

    def test_before(self):
        cards = read_input()
        self.assertEqual(len(cards), 12)
        self.assertEqual(len({p["name"] for p in cards.values()}), 12)
        for family, card in cards.items():
            self.assertEqual(card["name"], CASES[family+".0"]["name"])
            self.assertFalse(card["real"])
        sample = json.loads((DATA / "sample.json").read_text(encoding="utf-8"))
        for derived in ("real", "id", "body.appearance", "portrait.memories"):
            self.assertIs(get(sample, derived), NO_VALUE)

    def test_fixture_outcomes(self):
        probes = json.loads((DATA / "probes.json").read_text(encoding="utf-8"))
        self.assertEqual(len(probes), 23)
        checks = {(mode, fill): (status, calls) for _, mode, fill, status, calls in probes}
        for name in ("empty", "broken", "duplicate", "length", "substitution"):
            self.assertEqual(checks[name, True], (502, 1))
        for active in (True, False):
            self.assertEqual(checks["small", active], (422, 1))
        self.assertEqual(checks["missing", True], (200, 2))
        self.assertEqual(checks["overwrite", True], (502, 2))
        self.assertEqual(checks["refused", False], (400, 0))
        self.assertEqual(checks["absent", False], (400, 0))
        self.assertEqual(checks["wrong", False], (200, 1))

    def test_invalid_counters(self):
        r = dict(model="qwen15", source="local", ms=0, text="{}", finish="stop")
        for extra in (dict(ms=-1), dict(ms=True), dict(error="timeout"),
                      dict(tokens=dict(prompt_tokens=2, completion_tokens=2, total_tokens=3))):
            with self.assertRaises(ValueError):
                check_record(dict(r, **extra))


class Archives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = read_rows(DATA / "local.jsonl")
        cls.verdicts = read_rows(DATA / "desktop.jsonl")
        cls.fills = read_rows(DATA / "fills.jsonl")

    def test_order_and_identity(self):
        check_batch(self.rows)
        for changed in (self.rows[:-1], self.rows + self.rows[:1], self.rows[::-1]):
            with self.assertRaises(ValueError):
                check_batch(changed)

    def test_prompt_mutation(self):
        for k, v in [("sha256", "edited"), ("model", "alias"), ("source", "fixture")]:
            with self.assertRaises(ValueError):
                check_batch([dict(self.rows[0], **{k: v})] + self.rows[1:])

    def test_verdict_mutation(self):
        for changed in (self.verdicts[:-1], self.verdicts + self.verdicts[:1],
                        [dict(self.verdicts[0], raw="another")] + self.verdicts[1:]):
            with self.assertRaises(ValueError):
                evaluate(self.rows, changed, self.fills)

    def test_transport_in_denominator(self):
        original = next(r for r in self.rows if r["id"] == "D01")
        lost = {k: v for k, v in original.items() if k not in ("text", "finish", "tokens")}
        lost["error"] = "timeout"
        trial = [lost if r is original else r for r in self.rows]
        out = evaluate(trial, self.verdicts, self.fills)
        result, = [r for r in out if key(r) == key(original)]
        self.assertEqual((result["stage"], result["calls"], result["success"]), ("transport", 1, False))

    def test_ballot(self):
        seed = read_seed()
        obs = list(ballot(self.rows, seed, read_input()))
        self.assertEqual(len(obs), 93)
        self.assertEqual(len({sides(seed, r["id"]) for r in obs}), 2)
        raw = index(self.rows)
        for record in obs:
            self.assertFalse({"model", "tokens", "ms", "sha256", "answer", "want"}.intersection(record))
            for slot, m in zip("AB", sides(seed, record["id"])):
                self.assertEqual(raw[m, record["id"]].get("text", ""), record[slot])
            self.assertNotIn(":repeat", record["id"])

    def test_ui_is_not_the_server(self):
        from metrics import ui_stats
        checks = read_rows(DATA / "ui.jsonl")
        totals = ui_stats(self.verdicts, checks)
        for r in totals.values():
            self.assertEqual(r["server"], r["visible"] + len(r["no_op"]))
            self.assertEqual(r["visible"], r["correct"] + len(r["wrong"]))
        with self.assertRaises(ValueError):
            ui_stats(self.verdicts, checks[:-1])
        with self.assertRaises(ValueError):
            ui_stats(self.verdicts, [dict(checks[0], visible=["intruder"])] + checks[1:])

    def test_selected_examples(self):
        sheet = list(ballot(self.rows, read_seed(), read_input()))
        shown = read_rows(DATA / "examples.jsonl")
        selected = {p["id"] for p in shown}
        self.assertEqual({k[0] for k in selected}, {"E", "L", "D", "I", "P"})
        self.assertEqual(shown, [r for r in sheet if r["id"] in selected])
