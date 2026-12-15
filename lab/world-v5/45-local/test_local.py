"""No model, download or running game required. Fixtures are not generations."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cases import prompt, EDITS, UNCLEAR, HOLDOUT
from dossier import assemble, digest, plan, trace, revise, leaves, diff, wire, RULES
from evaluate import check_record, matches, rows, repeated_windows
from facts import edit, number, outline
from lora import load_set
from runtime import check, verify_binary
from scenes import generate, problem
from selector import select
from studio import HERE
from transfer import bind, url, import_copy

PREFIX = "Лада Кипень, 30 лет. Пол: женский; работа: помощница бутафора; "
TEXT = PREFIX+"цель: украсить двор"


class Inputs(unittest.TestCase):
    def test_facts(self):
        for i in range(20):
            f = plan(prompt(i))
            card = assemble(f,{"memory":3,"choice":4},i)
            self.assertEqual(matches(card,i),11)

    def test_plain_sentences(self):
        text = ("Лада Кипень, 30 лет. Она — помощница бутафора. Живёт в Киеве. "
                "Хочет украсить двор. Любит старые вывески. Не хочет открывать фирму.")
        f = plan(text)
        self.assertEqual(f,dict(plan(TEXT),city="kyiv",hobby="старые вывески",constraint="Не хочет открывать фирму"))
        with self.assertRaises(ValueError):
            plan(text.replace("бутафора.","бутафора и хочет сменить профессию."))
        with self.assertRaises(ValueError):
            plan(text.replace("украсить двор","открыть свою фирму"))

    def test_age_correction(self):
        self.assertEqual(plan(prompt(10))["age"],46)
        self.assertEqual(number("36 лет, точнее, 46 лет","age"),46)

    def test_numeric_limits(self):
        self.assertEqual(number("10 000 000 000 грн","cash"),10**10)
        self.assertEqual(number("0,01 ₴","wage"),.01)
        for value in ("-1","NaN","50.000","50.001","10 000 000 000.01","3,02 доллара","один","0 или 100"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                number(value,"cash")

    def test_no_colon_free_text(self):
        with self.assertRaises(ValueError):
            plan("Создай интересного игрока")

    def test_unknown_or_incomplete(self):
        for text in (TEXT+"; родители: отец", TEXT+"; город: Херсон", TEXT+"; профессия: механик",
                     TEXT+"; возраст: 45", TEXT+"; работа: нет", TEXT+"; хобби: ",
                     TEXT+"; направление: wrong", TEXT+"; район: mitte", TEXT+"; город: Прага",
                     TEXT+"; рост: 273", TEXT.replace("30 лет","17 лет")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                plan(text)

    def test_negations(self):
        f = plan(TEXT+"; ограничение: без бизнеса; характер: тихая")
        card = assemble(f,{"memory":3,"choice":4},33)
        self.assertEqual(card["portrait"]["personality"]["values"],["без бизнеса"])
        self.assertIn("без бизнеса",card["portrait"]["essence"])
        self.assertLess(card["traits"]["extraversion"],.4)
        self.assertIn("без бизнеса",outline(f)["ограничение"])

    def test_reject_contradictory_work(self):
        for x in (TEXT+"; ограничение: без смен; график: смены",
                  TEXT+"; график: по заказам; оклад: 1",
                  TEXT.replace("помощница бутафора","нет")+"; оклад: 1",
                  PREFIX+"цель: открыть фирму; ограничение: не хочу открывать фирму",
                  PREFIX+"цель: открыть свою фирму; ограничение: без бизнеса",
                  PREFIX+"цель: не хочет торговать и хочет торговать"):
            with self.subTest(text=x), self.assertRaises(ValueError):
                plan(x)

    def test_unsupported_dates(self):
        for x in ("родиться в 2022 году","повзрослеть в пять лет","заработать 2500 грн","стать подростком в 16"):
            with self.assertRaises(ValueError):
                plan(PREFIX+"цель: "+x)

    def test_broken_input(self):
        for text in (TEXT+"\u200b",TEXT+"\u202e",TEXT+"\ufeff",TEXT+"\0",TEXT+" сбой"*480):
            with self.subTest(text=text[-8:]), self.assertRaises(ValueError):
                plan(text)


class Card(unittest.TestCase):
    def setUp(self):
        self.f = plan(TEXT+"; ограничение: без оклада")
        self.picks = {"memory":4,"choice":3}
        self.card = assemble(self.f,self.picks,58609)

    def test_repeatable_and_origin(self):
        self.assertEqual(self.card,assemble(self.f,self.picks,58609))
        self.assertNotEqual(self.card,assemble(self.f,self.picks,58610))
        origins,empty = trace(self.f,self.card,self.picks)
        self.assertEqual(set(origins),set(leaves(self.card)))
        self.assertIn("portrait.secrets",empty)
        self.assertIn("portrait.relationships.family_members",empty)
        self.assertEqual(origins["name"],"из описания")
        envelope = json.loads(wire(self.card))["person"]
        self.assertFalse({"id","real"} & set(envelope))
        self.assertNotIn("appearance",envelope["body"])
        self.assertNotIn("memories",envelope["portrait"])

    def test_eight_ambiguities(self):
        for kind,text in UNCLEAR:
            with self.subTest(text=text), self.assertRaises(ValueError):
                plan(text) if kind=="create" else revise(self.card,text,(),self.f)

    def test_exact_edit_without_mutation(self):
        f = plan(TEXT+"; оклад: 12000")
        for text,path,value in EDITS:
            with self.subTest(text=text):
                c = assemble(f,self.picks,58609)
                before = digest(c)
                newer,change = revise(c,text,(),f)
                self.assertEqual(change,(path,leaves(c)[path],value))
                self.assertEqual([change],diff(c,newer))
                self.assertEqual(before,digest(c))
                self.assertEqual(trace(f,newer,self.picks,[change])[0][path],"явная правка")

    def test_nonworking(self):
        f = plan(TEXT.replace("помощница бутафора","нет"))
        p = assemble(f,self.picks,5)
        self.assertIsNone(p["profession"])
        self.assertNotIn("occupation",p)
        self.assertIn("profession",trace(f,p,self.picks)[1])
        with self.assertRaises(ValueError):
            revise(p,"Оклад 1000",(),f)

    def test_protection(self):
        for case,locks in (("Оклад: 12",()), ("Возраст: 35",["age"]), ("Рост: 163",["portrait"]),
                           ("Здоровье: 55",["body.health"]), ("Возраст: 30",()),("id: 56",()),
                           ("Хобби: шитьё и возраст на сорок",()),("Имя: Ася или Тома",()),
                           ("Хобби: бег и поменяй навыки",()), ("Манера речи: громкая\u200b",())):
            with self.subTest(text=case),self.assertRaises(ValueError):
                revise(self.card,case,locks,self.f)
        with self.assertRaises(ValueError):
            edit(dict(self.card,real=True),"Возраст: 35")

    def test_free_text_is_not_a_model_selection(self):
        out = trace(self.f,self.card,self.picks,free=True)[0]
        self.assertIn("локальной модели",out["portrait.history.childhood"])
        self.assertFalse(any(x.startswith("выбор модели") for x in out.values()))

    def test_example_file(self):
        report = json.loads((HERE/"evidence/example.json").read_text(encoding="utf8"))
        base = check_record(rows(HERE/"evidence/selector.jsonl")[0])
        self.assertEqual(diff(base,report["card"]),[("age",41,46)])
        self.assertEqual(report["changes"],[["age",41,46]])
        self.assertEqual(report["sha"],digest(report["card"]))
        origins, empty = trace(plan(prompt(0)),report["card"],report["choices"],report["changes"])
        self.assertEqual((origins,empty),(report["origins"],report["empty"]))

    def test_clean_repeat(self):
        rerun = rows(HERE/"evidence/selector-repeat.jsonl")
        cohort = [x for x in rows(HERE/"evidence/selector.jsonl") if x["arm"]=="C"]
        self.assertEqual(len(rerun),20)
        for x,y in zip(cohort,rerun):
            self.assertEqual(check_record(x),check_record(y))

    def test_incomplete_blocks(self):
        for picks in ({"choice":3},{"memory":3,"choice":-1},{"memory":0,"choice":True}):
            with self.assertRaises(ValueError):
                assemble(self.f,picks,23)
        with self.assertRaises(ValueError):
            assemble(self.f,self.picks,2,{"choice":"нет детства"})

    def test_foreign_district_and_language_variants(self):
        template = dict(self.card,languages={"en":.4},id=1)
        metadata = dict(next_id=9,template=template,cities=RULES["cities"],
                        fields=[["operations"]],people=[],max_people=5,jobs={})
        self.assertEqual(bind(self.card,metadata),dict(self.card,id=9))
        for change in ({"city":"berlin"},{"id":5},{"languages":{}},{"languages":{"uk":2}},{"real":True},{"extra":"no"}):
            with self.assertRaises(ValueError):
                bind(dict(self.card,**change),metadata)
        with self.assertRaises(ValueError):
            bind(self.card,dict(metadata,next_id=5,people=[{"id":5}]))


class Components(unittest.TestCase):
    def test_local_weights_guard(self):
        with tempfile.TemporaryDirectory() as d:
            exe,model=Path(d)/"llama-completion.exe",Path(d)/"model.gguf"
            exe.touch()
            with self.assertRaisesRegex(ValueError,"b13331"):
                verify_binary(exe,"llama-completion")
            model.write_bytes(b"NOTGGUF")
            with self.assertRaisesRegex(ValueError,"GGUF"):
                check(exe,model)
            model.write_bytes(b"GGUF")
            sha = hashlib.sha256(model.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError,"SHA-256"):
                check(exe,model)
            with patch("runtime.memory_mib",return_value=500),self.assertRaisesRegex(MemoryError,"500"):
                check(exe,model,sha)
            with patch("runtime.memory_file",return_value=False),self.assertRaisesRegex(ValueError,"tmpfs"):
                check(exe,model,sha,True)
            with patch("runtime.memory_mib",return_value=1800):
                self.assertEqual(check(exe,model,sha)[2],1800)

    def test_selector_only_retries_the_bad_part(self):
        answers = iter(["C","[end of text]","D"])
        picks,log = select(lambda *_:{"text":next(answers)},outline(plan(TEXT)),55)
        self.assertEqual(set(picks),{"memory","choice"})
        self.assertEqual([r["block"] for r in log],["memory","choice","choice"])
        self.assertEqual([r["attempt"] for r in log],[0,0,1])

    def test_no_silent_model_fallback(self):
        for row,n in [({"text":"AB"},2),({"error":"stopped"},1)]:
            picks,log = select(lambda *_:row,outline(plan(TEXT)),11)
            self.assertEqual(picks,{})
            self.assertEqual(len(log),n)
        with self.assertRaises(ValueError):
            generate(lambda _:{} ,{},13,2)

    def test_free_generation_budget_and_guard(self):
        good = "В детстве на даче возле реки мы часто слушали, как гудит старая железная дорога."
        row = {"finish":"stop","text":good}
        for other in (good+" "+good, good+" В Киеве.", good+" И в 1950 году.", "Сбой."):
            self.assertTrue(problem(dict(row,text=other),{}))
        result, log = generate(lambda _:row,{},123)
        self.assertEqual(result,{"memory":good})
        self.assertEqual(len(log),3)

    def test_offline_selector_replay(self):
        saved=rows(HERE/"evidence/selector.jsonl")
        self.assertEqual(len(saved),40)
        self.assertTrue(all(check_record(r) for r in saved))
        for r in rows(HERE/"evidence/run05.jsonl"):
            if r["arm"]=="B":
                check_record(r)

    def test_repetition_is_between_characters(self):
        s="время идет мимо дома"
        self.assertEqual(repeated_windows([s+" "+s,"отпуск закончился уже вчера"]),{"shared":0,"total":6})
        self.assertEqual(repeated_windows([s,s]),{"shared":2,"total":2})

    def test_dataset(self):
        data = load_set()
        self.assertEqual(len(data),51)
        for split,_,_,x in data:
            self.assertFalse(any(name in x for name,*_ in HOLDOUT))
        result = json.loads((HERE/"evidence/motives.json").read_text())
        self.assertEqual(result["trainable"],1798)
        for split in ("train","dev","blind"):
            cohort=[x for x in result["rows"] if x["split"]==split]
            for key in ("base","tuned"):
                self.assertEqual(result[split][key],sum(r[key]==r["target"] for r in cohort))

    def test_copy_confirmation_and_freshness(self):
        for port in ("localhost",0,True,65536):
            with self.assertRaises(ValueError):
                url(port)
        initial=[{"id":"w1","name":"Игра"}]
        with patch("transfer.listing",return_value=initial),patch("transfer.post") as api:
            result = import_copy(8877,"w1",{},False,lambda *_:False,lambda *_:None)
            self.assertEqual(result["status"],"cancelled")
            api.assert_not_called()
        with patch("transfer.listing",side_effect=[initial,[]]),patch("transfer.post") as api:
            with self.assertRaises(ValueError):
                import_copy(8877,"w1",{},False,lambda *_:True,lambda *_:None)
            api.assert_not_called()
        with patch("transfer.listing",return_value=initial),patch("transfer.post",return_value={"id":"w1"}) as api:
            with self.assertRaises(ValueError):
                import_copy(8877,"w1",{"name":"Герой"},False,lambda *_:True,lambda *_:None)
            self.assertEqual(api.call_count,1)
