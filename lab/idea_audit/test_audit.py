"""Регрессии измерителя. В тестах нет ни игровых сохранений, ни сети."""
import copy
import json
import random
import tempfile
import unittest
from pathlib import Path

if __package__:
    from . import audit
    from . import similarity as sim
else:
    import audit
    import similarity as sim

NEED = "Пассажиры долго ждут пересадки"
METHOD = "Предупреждать о риске пропустить следующий рейс"
OTHER = "Отметить короткие переходы между остановками"


def proposal(i, need=NEED, method=METHOD):
    return {
        "id": i, "owner": 1, "city": "kyiv", "created": i,
        "origin": "offline_other", "observation": None,
        "hypothesis": {"title": f"Имя {i}", "track": "research", "field": "transport",
                       "need": need, "method": method, "parent": None, "audience": None},
        "outcome": {"stage": "draft", "published_at": None, "first_used_at": None, "users": 0},
    }


def world(rows, seed=1):
    return {"schema": "idea-audit/v1", "seed": seed, "people": 12, "weeks": 52,
            "until": 2 * audit.HORIZON, "pack": "abc", "initial": "def",
            "catalog": "0000000000000000", "rows": rows}


def reference_fixture():
    refs = audit.catalogs()
    digest, index = next(iter(refs.items()))
    n = next(n for entries in index.values() for n in entries if n["available_year"] <= 2019)
    entry = proposal(99, n["problem"], n["game"]["check"] + " " + n["game"]["constraints"])
    entry.update(city=n["city"], origin="catalog_match", catalog=digest,
                 observation={k: n[k] for k in ("id", "signal", "source_id", "available_year")})
    entry["hypothesis"].update(check=n["game"]["check"], audience=n["audience"])
    return refs, entry


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts = sim.read_pairs()
        cls.t = sim.tune(cls.parts["dev"])

    def measure(self, rows):
        return audit.report({1: world(rows)}, self.t)["overall"]

    def test_single_template_generator(self):
        def generator():
            for i in range(1, 101):
                yield proposal(i)

        rows = list(generator())
        self.assertEqual(len({r["hypothesis"]["title"] for r in rows}), 100)
        summary = self.measure(rows)
        self.assertEqual(summary["combinations"], 1)
        self.assertEqual(summary["exact_repeats"], 99)
        self.assertEqual(summary["paraphrase_candidates"], 0)
        self.assertEqual(summary["combination_share"], 0.01)

    def test_noise_and_word_order(self):
        rng = random.Random(17)
        rows = [proposal(1)]
        for i in range(2, 40):
            words = METHOD.split()
            rng.shuffle(words)
            salt = "".join(rng.choices("абвгдеёжзиклмно", k=10))
            row = proposal(i, "В Лондоне " + NEED,
                           " ".join(words) + f" !!! x-{rng.getrandbits(80)} {salt}")
            row["city"] = "london"
            row["hypothesis"].update(field="design", track="art", audience=str(i))
            rows.append(row)
        self.assertEqual(self.measure(rows)["combinations"], 1)

    def test_protocol_is_not_an_intervention(self):
        first = METHOD + ". Сравнить время в пробной и контрольной группах."
        second = METHOD + ". Вместе с соседями проверить время до и после запуска."
        rows = [proposal(1, method=first), proposal(2, method=second),
                proposal(3, method=" ".join(reversed(first.split())))]
        summary = self.measure(rows)
        self.assertEqual(summary["combinations"], 1)
        self.assertEqual(summary["paraphrase_candidates"], 2)
        # Не отсекаем произвольное второе предложение.
        self.assertNotEqual(sim.signature(METHOD + ". " + OTHER, True)[:2],
                            sim.signature(METHOD, True)[:2])

    def test_recombination_and_parent(self):
        rows = [proposal(1), proposal(2, "Дети теряют ключи", OTHER), proposal(3, method=OTHER)]
        rows[2]["hypothesis"]["parent"] = 2
        summary = self.measure(rows)
        self.assertEqual((summary["needs"], summary["methods"], summary["combinations"]), (2, 2, 3))
        self.assertEqual(summary["recombinations"], 1)
        self.assertEqual(summary["transfers"], 1)
        self.assertEqual(len(audit.known_motifs()), 60)
        self.assertEqual(summary["motif_recombinations"], 1)

    def test_negation_and_distinct_actions(self):
        rows = [proposal(1), proposal(2, method="Не " + METHOD),
                proposal(3, method=OTHER), proposal(4, need="Пассажиры не ждут пересадки")]
        self.assertEqual(self.measure(rows)["combinations"], 4)

    def test_empty_and_unsupported(self):
        for worlds in ({}, {1: world([])}):
            r = audit.report(worlds, self.t)
            self.assertIsNone(r["overall"]["adopted_of_published"])
            self.assertIsNone(r["overall"]["author_hhi"])
            self.assertIsNone(r["overall"]["combination_share"])
            self.assertEqual(r["sensitivity"], [])
        result = self.measure([proposal(1, method="x999 🔑 КПП"), proposal(2, need="42")])
        self.assertEqual(result["unscored"], 2)
        self.assertEqual(result["combinations"], 0)

    def test_adoption_uses_projects_not_people_and_full_followup(self):
        rows = [proposal(i) for i in (1, 2, 3)]
        rows[2]["created"] = audit.HORIZON + 1
        for r, minutes in zip(rows, (audit.HORIZON, audit.HORIZON + 1, 30)):
            r["outcome"].update(stage="published", published_at=r["created"] + 5, users=4,
                                first_used_at=r["created"] + minutes)
        result = self.measure(rows)
        self.assertEqual((result["adopted"], result["uses"]), (3, 12))
        self.assertEqual((result["eligible_26w"], result["adopted_26w"]), (2, 1))
        self.assertEqual(result["adopted_of_eligible_26w"], 0.5)

    def test_relative_ids_and_deterministic_order(self):
        a = world([proposal(1), proposal(2)], 1)
        b = world([proposal(1)], 2)
        out = audit.report({1: a, 2: b}, self.t)
        a["rows"].reverse()
        self.assertEqual(out, audit.report({2: b, 1: a}, self.t))
        self.assertEqual(out["overall"]["authors"], 2)
        self.assertAlmostEqual(out["overall"]["author_hhi"], 5/9, places=6)
        self.assertEqual(out["overall"]["exact_repeats"], 2)

    def test_expected_richness(self):
        rows = [proposal(i) for i in range(1, 11)] + [proposal(11, method=OTHER)]
        r = audit.report({1: world(rows)}, self.t)
        self.assertEqual(r["sensitivity"][0]["n"], 10)
        # Первый тип гарантирован, второй не встретится только в 1 случае из 11.
        self.assertAlmostEqual(r["sensitivity"][0]["expected_combinations"], 1 + 10/11, places=4)
        self.assertEqual(r["sensitivity"][-1]["expected_combinations"], 2)

    def test_family_separation_and_training(self):
        dev, test = self.parts["dev"], self.parts["test"]
        self.assertGreaterEqual(len(dev) + len(test), 40)
        self.assertTrue({r[1] for r in dev}.isdisjoint(r[1] for r in test))
        self.assertEqual(sim.tune(list(reversed(dev))), self.t)
        result = sim.evaluate(test, self.t)
        self.assertEqual(sum(result[k] for k in ("tp", "tn", "fp", "fn")), len(test))
        self.assertEqual(len(result["errors"]), result["fp"] + result["fn"])

    def test_compare_requires_identical_initial_worlds(self):
        a = {1: world([proposal(1)])}
        b = copy.deepcopy(a)
        b[1]["rows"].append(proposal(2, method=OTHER))
        self.assertEqual(audit.compare(a, b, self.t)["delta"]["combinations"], 1)
        for key in ("people", "weeks", "until", "initial", "pack"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit.compare(a, {1: {**b[1], key: 999}}, self.t)
        with self.assertRaises(ValueError):
            audit.compare(a, {2: world([], 2)}, self.t)

    def test_duplicate_rows_and_worlds_fail(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "run.jsonl"
            for series in ([world([])] * 2, [world([proposal(1)] * 2)]):
                path.write_text("\n".join(map(json.dumps, series)), encoding="utf-8")
                with self.assertRaises(ValueError):
                    audit.load(path)

    def test_rephrased_need_is_not_a_transfer(self):
        rows = [proposal(1), proposal(2, "В Варшаве " + NEED, OTHER)]
        rows[1]["hypothesis"]["parent"] = 1
        result = self.measure(rows)
        self.assertEqual(result["linked"], 1)
        self.assertEqual(result["transfers"], 0)

    def test_nontransitive_chain(self):
        groups = audit.Groups(2 / 3)
        first = groups.assign(sim.signature("день ночь комната"))
        self.assertEqual(first, groups.assign(sim.signature("день ночь дверь")))
        self.assertNotEqual(first, groups.assign(sim.signature("день дверь окно")))

    def test_do_not_tune_on_heldout_family(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "pairs.tsv"
            lines = sim.PAIRS.read_text(encoding="utf-8").splitlines()
            lines.append(lines[1].replace("dev\t", "test\t", 1))
            path.write_text("\n".join(lines), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "обе выборки"):
                sim.read_pairs(path)

    def test_reject_ghost_adoptions_and_cross_world_parents(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "run.jsonl"
            p = proposal(1)
            p["outcome"].update(stage="published", published_at=4, users=1, first_used_at=5)
            q = proposal(2)
            q["created"] = 6
            q["hypothesis"]["parent"] = 1
            path.write_text(json.dumps(world([q, p])), encoding="utf-8")
            self.assertEqual(len(audit.load(path)[1]["rows"]), 2)
            path.write_text(json.dumps(world([p])) + "\n" + json.dumps(world([q], 2)),
                            encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "предшественник"):
                audit.load(path)
            for invalid in ({"first_used_at": 3}, {"published_at": None},
                            {"users": 0}, {"first_used_at": 2 * audit.HORIZON + 1}):
                row = copy.deepcopy(p)
                row["outcome"].update(invalid)
                path.write_text(json.dumps(world([row])), encoding="utf-8")
                with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "результаты"):
                    audit.load(path)

    def test_timing_contrast_and_safe_reordering(self):
        text = "Отправлять уведомление до согласования заявки"
        sig = sim.signature(text, True)
        for method in ("Уведомление отправлять перед согласованием заявки", text):
            self.assertGreaterEqual(sim.similarity(sig, sim.signature(method, True)), self.t)
        self.assertEqual(sim.similarity(sig, sim.signature(text.replace(" до ", " после "), True)), 0)

    def test_reversed_route_is_not_the_same_bag(self):
        first = "Перевозить ящики из депо в ателье"
        same = "В ателье перевозить ящики из депо"
        reverse = "Перевозить ящики из ателье в депо"
        sig = sim.signature(first, True)
        self.assertEqual(sig.original, sim.signature(reverse, True).original)
        self.assertEqual(sim.similarity(sig, sim.signature(reverse, True)), 0)
        self.assertEqual(sim.similarity(sig, sim.signature(same, True)), 1)
        self.assertEqual(self.measure([proposal(1, method=first), proposal(2, method=reverse)])
                         ["combinations"], 2)

    def test_negation_cannot_claim_motif(self):
        method = "Передавать задание от утренней группы вечерней"
        rows = [proposal(1, method=method), proposal(2, method="Не " + method)]
        result = self.measure(rows)
        self.assertEqual(result["known_motif_rows"], 1)
        self.assertEqual(result["combinations"], 2)

    def test_compare_finds_replacement_without_change_in_counts(self):
        a = {1: world([proposal(1), proposal(2)])}
        b = {1: world([proposal(1, method=OTHER), proposal(2, method=OTHER)])}
        result = audit.compare(a, b, self.t)
        self.assertEqual(result["delta"]["combinations"], 0)
        change = result["composition"]["pairs"]
        self.assertEqual((change["only_before"], change["only_after"], change["shared"]), (1, 1, 0))
        self.assertEqual(change["after_examples"][0]["method"], OTHER)
        self.assertEqual(change["after_examples"][0]["proposals"], 2)
        self.assertEqual(result["matched_volume"], [{"n": 2, "before": 1, "after": 1, "delta": 0}])

    def test_composition_treats_cosmetic_edit_as_the_same_pair(self):
        a = {1: world([proposal(1)])}
        b = {1: world([proposal(1, method=" ".join(reversed(METHOD.split())) + " x901")])}
        b[1]["catalog"] = "0000000000000001"
        result = audit.compare(a, b, self.t)
        self.assertEqual(result["composition"]["literal_pairs"]["jaccard"], 0)
        self.assertEqual(result["composition"]["pairs"]["jaccard"], 1)
        self.assertEqual(result["catalog_changes"], [1])

    def test_frozen_classes_are_preferred(self):
        g = audit.Groups(0.55)
        a = g.assign(sim.signature("день ночь комната"))
        g.freeze()
        b = g.assign(sim.signature("день дверь окно"))
        self.assertNotEqual(a, b)
        self.assertEqual(g.assign(sim.signature("день ночь дверь окно")), a)

    def test_rarefaction_by_seed_includes_world_without_proposals(self):
        r = audit.report({1: world([proposal(i) for i in range(1, 11)]),
                          2: world([proposal(1, method=OTHER)], 2), 3: world([], 3)}, self.t)
        self.assertEqual([x["n"] for x in r["world_sensitivity"]], [1, 2, 3])
        self.assertEqual([x["expected_combinations"] for x in r["world_sensitivity"]],
                         [0.6667, 1.3333, 2.0])

    def test_volume_matches_smaller_series(self):
        a = {1: world([proposal(1), proposal(2, method=OTHER)])}
        b = {1: world([proposal(1), proposal(2), proposal(3, method=OTHER)])}
        actual, = audit.compare(a, b, self.t)["matched_volume"]
        self.assertEqual(actual["n"], 2)
        self.assertEqual(actual["before"], 2)
        self.assertEqual(actual["after"], 1.6667)

    def test_blind_is_a_third_disjoint_sample(self):
        blind = sim.read_pairs(sim.BLIND, splits=("blind",))["blind"]
        self.assertEqual(len(blind), 36)
        self.assertEqual(sum(row[2] for row in blind), 18)
        families = {r[1] for part in self.parts.values() for r in part}
        self.assertTrue(families.isdisjoint({r[1] for r in blind}))

    def test_invalid_records_point_to_line(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "run.jsonl"
            row = proposal(1)
            row["outcome"]["users"] = "17"
            for invalid in ("{", json.dumps(world([row], 2))):
                path.write_text(json.dumps(world([], 1)) + "\n" + invalid, encoding="utf-8")
                with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, r"run\.jsonl:2:"):
                    audit.load(path)

    def test_explicit_method_exclusion_is_not_a_trivial_edit(self):
        method = "Показывать расписание с разбивкой по районам"
        unclear = "Показывать расписание без разбивки по районам"
        self.assertEqual(sim.similarity(sim.signature(method, True), sim.signature(unclear, True)), 0)

    def test_structural_template_check_reports_conflicts_and_unknowns(self):
        step = "Передавать задание от утренней группы вечерней"
        p = proposal(1, method=step + ". Сравнить долю в пробной и контрольной группах.")
        q = proposal(2, method=step + ". Вместе с соседями проверить долю до и после запуска.")
        unknown = proposal(3, method=step + ". Написать список до передачи.")
        rows = audit.classify({1: world([p, q, unknown])}, self.t)
        check = audit.template_check(rows)
        self.assertEqual((check["checked"], check["unknown"], check["split_keys"]), (2, 1, 0))
        rows[1]["pair"] = (100, 101)
        self.assertEqual(audit.template_check(rows)["split_keys"], 1)
        refs, entry = reference_fixture()
        entry["pair"] = rows[0]["pair"]
        result = audit.template_check(rows + [entry], refs)
        self.assertEqual(result["catalog_verified"], 1)
        self.assertEqual(result["merged_clusters"], 1)

    def test_moving_negation_changes_method_but_reordering_clauses_does_not(self):
        first = sim.signature("Показывать расписание, не скрывать маршруты", True)
        reordered = sim.signature("Не скрывать маршруты, показывать расписание", True)
        opposite = sim.signature("Не показывать расписание, скрывать маршруты", True)
        self.assertEqual(first.original, opposite.original)
        self.assertEqual(sim.similarity(first, opposite), 0)
        self.assertEqual(sim.similarity(first, reordered), 1)

    def test_catalog_claim_must_match_reference_bytes_and_all_fields(self):
        refs, row = reference_fixture()
        row["pair"] = (0, 0)
        self.assertEqual(audit.template_check([row], refs)["checked"], 1)
        for changes in (
            {"observation": {"id": "fabricated", "available_year": 9999}},
            {"city": "wrong-city"},
            {"catalog": "0000000000000000"},
            {"hypothesis": {**row["hypothesis"], "method": "Чужой способ. " + row["hypothesis"]["method"]}},
        ):
            result = audit.template_check([{**row, **changes}], refs)
            self.assertEqual(result["checked"], 0)
            self.assertEqual(result["unknown"], 1)

    def test_missing_catalog_digest_is_not_an_identical_catalog(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "run.jsonl"
            w = world([])
            del w["catalog"]
            path.write_text(json.dumps(w), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "хеш каталога"):
                audit.load(path)

    def test_compare_uses_same_classes_when_proposal_order_changes(self):
        p = ("день ночь комната", "день ночь дверь", "день дверь окно")
        q = (p[1], p[0], p[2])
        a, b = ({1: world([proposal(i, method=m) for i, m in enumerate(methods, 1)])}
                for methods in (p, q))
        # Standalone greedy grouping really is sensitive to first occurrence.
        self.assertNotEqual(audit.report(a, self.t)["overall"]["combinations"],
                            audit.report(b, self.t)["overall"]["combinations"])
        result = audit.compare(a, b, self.t)
        self.assertEqual(result["delta"]["combinations"], 0)
        self.assertEqual(result["matched_volume"][0]["delta"], 0)
        self.assertEqual(result["composition"]["pairs"]["jaccard"], 1.0)

    def test_another_catalog_is_verified_only_with_its_matching_bytes(self):
        _, row = reference_fixture()
        with tempfile.TemporaryDirectory() as d:
            h, obs = row["hypothesis"], row["observation"]
            patch = {**obs, "id": "other-version", "city": row["city"], "audience": h["audience"],
                     "problem": h["need"], "game": {"check": h["check"], "constraints": "Новое ограничение."}}
            path = Path(d) / "needs.jsonl"
            path.write_text(json.dumps(patch, ensure_ascii=False) + "\n", encoding="utf-8")
            refs = audit.catalogs([path])
            digest = next(tag for tag in refs if tag != row["catalog"])
            row["catalog"] = digest
            row["hypothesis"]["method"] = h["check"] + " " + patch["game"]["constraints"]
            row["observation"]["id"] = patch["id"]
            row["pair"] = (0, 0)
            self.assertEqual(audit.template_check([row])["catalog_verified"], 0)
            self.assertEqual(audit.template_check([row], refs)["catalog_verified"], 1)
