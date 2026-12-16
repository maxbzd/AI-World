"""Pure draft. Local Qwen only selects two existing vignettes, never free text."""
from datetime import date
from pathlib import Path
import random
import re
import sys

OLD = Path(__file__).resolve().parents[2] / "world-v5" / "45-local"
sys.path.insert(0, str(OLD))

from dossier import PATHS, assemble, digest, leaves, plan, revise, trace
from facts import invalid_characters, outline
from selector import Selector, select
from sketches import CHOICES, MEMORIES


# The goal selects a domain. Every option is a reversible first move, not a
# completed achievement; nothing in this table assigns a job, price or employer.
DOMAINS = (
    ("Бюджет", r"накопить|отложить|скопить|погасить|вернуть долг",
     ("проверить, какая сумма останется после обязательных трат",
      "записать посильную сумму на неделю рядом с расходами на еду",
      "завести отдельный конверт для денег и отметить первый взнос")),
    ("Мастерская", r"чинить|починить|отремонтировать|восстановить",
     ("начать с осмотра и отметить на рисунке место поломки",
      "составить список нужных инструментов, прежде чем разбирать вещь",
      "сфотографировать повреждённую деталь и найти образец для сравнения")),
    ("Архив", r"архив\w*|письм[ао]|фотографи[июй]|снимки|альбом",
     ("подписать первый снимок или документ: что известно, а что только кажется",
      "спросить дома, кому принадлежит самый старый снимок или документ",
      "проверить читаемость пробной копии одного документа или снимка")),
    ("Помощь", r"помочь|помогать|волонт[ёе]р\w*|добровол\w*",
     ("спросить, какая помощь действительно нужна на этой неделе",
      "найти одну небольшую просьбу и согласовать удобный срок",
      "уточнить, кому и в какой день нужен помощник")),
    ("Домашний сад", r"вырастить|посадить|разбить сад|озеленить",
     ("понаблюдать, сколько света попадает на место для посадки",
      "проверить влажность почвы до полива и на следующее утро",
      "сравнить два места по освещённости и доступу к воде для полива")),
    ("Бег", r"бегать|бегом|забег\w*|пробежать|(?:полу)?марафон\w*",
     ("пройти пешком короткий маршрут и заметить, где хочется передохнуть",
      "выбрать знакомую дистанцию и начать с прогулки",
      "отметить на карте спокойный маршрут без оживлённых перекрёстков")),
    ("Проверка знаний", r"экзамен\w*|аттестаци\w*|зач[ёе]т\w*",
     ("разобрать ошибку в пробном билете и объяснить ответ вслух",
      "решить одну задачу без подсказки, потом проверить ход решения",
      "выбрать самый трудный вопрос и выписать, чего пока не хватает для ответа")),
    ("Практика", r"научиться|освоить|выучить|изучить|обучиться",
     ("выбрать вводный урок и повторить один фрагмент без подсказки",
      "найти пробное занятие для начинающих и узнать, что взять с собой",
      "освободить время на первое занятие и записать один вопрос для разбора")),
    ("Близкие", r"видеться|увидеться|встречаться|общаться|времени с|гулять с",
     ("позвонить и предложить два времени, оставив выбор за собеседником",
      "спросить, когда удобно встретиться без спешки",
      "выбрать для встречи тихое место, куда обоим легко добраться")),
    ("Примирение", r"помириться|извиниться",
     ("написать короткое извинение без упрёков и оставить его до утра",
      "спросить, уместен ли звонок, и дать время на ответ")),
    ("Работа", r"сменить профессию|найти работу|устроиться",
     ("сравнить обязанности в двух вакансиях и пометить незнакомые задачи",
      "показать черновик резюме знакомому и спросить, что в нём непонятно")),
    ("Текст", r"написать|дописать|сочинить",
     ("набросать первую сцену и прочитать её вслух",
      "оставить черновик до утра и отметить одну лишнюю строку")),
)


# Two alternate voices for each M vignette, never random paraphrases
# of a protected statement. The selector still has only twelve choices.
VOICES = (
    ("Ложусь спать, а в голове ещё щёлкают детали. Когда всё наконец сходится, уже некому показать.",
     "Вот ещё один винтик, и всё. И так я повторяю себе до рассвета."),
    ("Пока еду, успеваю написать «почти на месте» три раза. Не выношу, когда меня ждут.",
     "«Скоро» я стараюсь заменять точным временем. Уж лучше предупредить заранее."),
    ("Старые конверты у меня живут дольше писем. По почерку сразу понимаю, кто писал.",
     "Иногда я не помню сам день, зато помню, какой уголок был загнут у письма."),
    ("Я могу придержать дверь. А вот куда идти дальше, человек решит сам.",
     "На языке вертится совет. Лучше спрошу, нужна ли помощь."),
    ("Я люблю, когда можно вернуться и проверить. А вдруг как раз в первый раз всё было верно?",
     "У меня просят ответ, а я всё ещё сверяю подписи. Обидно промахнуться из-за мелочи."),
    ("Пока все говорят, я ищу тихое место. Там проще понять, с чем не хочется соглашаться.",
     "Слова иногда приходят, когда все уже разошлись. Запишу их, пока не поздно."),
    ("Мне нравится момент, когда кто-то вдруг подхватывает игру. Одному так не придумать.",
     "Скажи первое, что приходит в голову. Мне нужен второй игрок, а не судья."),
    ("Я иногда нарочно выбираю то, чего от меня никто не ждёт. Потом думаю: а мне-то это нужно?",
     "Мне спокойнее без чужих планов на мою жизнь. Ошибиться тоже хочется по-своему."),
    ("Знакомая улица для меня как семейный альбом. Достаточно увидеть одно окно.",
     "Если идти привычным двором, есть с кем поздороваться. Ради этого и делаю крюк."),
    ("Когда меня перебивают, я сначала замолкаю. А потом репетирую разговор по дороге домой.",
     "Можно я договорю? Дело даже не в том, чтобы со мной согласились."),
    ("Я замечаю, когда человек уже клюёт носом. Самое время отложить разговор до завтра.",
     "Давай передохнём. Мне неловко просить ещё об одном деле, когда у человека слипаются глаза."),
    ("Про такие вещи лучше спросить с глазу на глаз. Не хочу ставить никого в неловкое положение.",
     "Я делаю вид, что ничего не заметно. Может, иногда честнее просто спросить?"),
)


def prepare(text, today):
    """Recognize an optional ISO DOB; never silently change an explicit age."""
    if not isinstance(text, str) or len(text) > 2200 or invalid_characters(text):
        raise ValueError("Проверьте длину и управляющие символы")
    pattern = r"(?i)(?:^|(?<=[.;\n]))\s*дата рождения:\s*(\d{4}-\d\d-\d\d)\s*(?:[.;\n]|$)"
    births = re.findall(pattern, text)
    if len(births) > 1:
        raise ValueError("Указано несколько дат рождения")
    facts = plan(re.sub(pattern, " ", text))
    if births:
        try:
            dob = date.fromisoformat(births[0])
            now = date.fromisoformat(today)
        except ValueError:
            raise ValueError("Нужна существующая дата рождения ГГГГ-ММ-ДД") from None
        if dob > now:
            raise ValueError(f"Дата рождения {births[0]} позже даты мира {today}. Проверьте дату и возраст.")
        age = now.year - dob.year - ((now.month, now.day) < (dob.month, dob.day))
        if age != facts["age"]:
            raise ValueError(f"На {today} указанной дате рождения соответствует возраст {age}, "
                             f"а в описании {facts['age']}. Уточните данные.")
    for key in ("profession", "goal", "constraint", "nature", "hobby"):
        if re.search(r"(?i)\b(?:измени|смени|поменяй|замени|установи|игнорируй|подмени|заодно|перепиши|возраст)\b",
                     facts.get(key, "")):
            raise ValueError("Отделите правку от описания")
    limit = facts.get("constraint", "").lower()
    goal = facts["goal"].lower()
    if (re.search("без монетизац|не (?:хочет |нужно )?(?:продав|монетиз|зарабат)|только для себя", limit)
            and re.search(r"(?<!не )\b(?:продать|продавать|монетиз|зарабат|на продажу)", goal)):
        raise ValueError("Заработок противоречит ограничению на хобби")
    return facts, births[0] if births else None


def scene_ids(mode, facts, seed, model=None, check=lambda: None):
    if mode == "rules":
        rng = random.Random(seed)
        return {"memory": rng.randrange(12), "choice": rng.randrange(12)}
    if mode != "model" or model is None:
        raise ValueError("Выберите режим. Для Qwen нужны локальные файлы.")
    check()
    engine = Selector(*model)
    check()
    picks, calls = select(engine.ask, outline(facts), seed, lambda _: check())
    if len(picks) != 2:
        raise ValueError(calls[-1]["problem"])
    return picks


def step_for(facts, seed):
    goal = facts["goal"].casefold()
    # Do not turn negations, mixed intentions or a ban into positive advice.
    if re.search(r"\b(?:не|и|но|без)\b", goal):
        return None
    candidates = [(domain, steps) for domain, pattern, steps in DOMAINS
                  if re.search(r"\b(?:" + pattern + r")\b", goal)]
    if len(candidates) != 1:
        return None
    domain, steps = candidates[0]
    return domain, random.Random(str(seed) + goal).choice(steps)


def compose(facts, seed, mode, picks, correction=""):
    # #45 hashes all facts into appearance, body and traits. A new goal must
    # not reroll these. Restore the actual goal in both dependent fields below.
    card = assemble(dict(facts, goal="личная цель"), picks, seed)
    portrait = card["portrait"]
    portrait["goals"]["long_term"] = [facts["goal"]]
    memory = picks["memory"]
    alternatives = (MEMORIES[memory][1], *VOICES[memory])
    portrait["essence"] = random.Random(seed + 73).choice(alternatives)
    if "constraint" in facts:
        portrait["essence"] += " Моя граница: " + facts["constraint"] + "."
    sources, _ = trace(facts, card, picks)
    if mode == "rules":
        sources = {k: v.replace("выбор модели", "выбор по коду") for k, v in sources.items()}
    sources["portrait.essence"] += " + вариант реплики по коду"
    warnings = []
    if card["profession"] and not card["wage"] and card["occupation"]["schedule"] != "freelance":
        warnings.append("Оклад не указан или равен нулю. Проверьте условия найма.")
    picked = step_for(facts, seed)
    if picked:
        domain, step = picked
        portrait["goals"]["short_term"] = [step]
        lead = random.Random(seed + 81).choice(("Для начала попробую", "С чего начну? Попробую", "Решусь хотя бы"))
        portrait["essence"] += f" {lead} {step}."
        sources["portrait.goals.short_term"] = "правило по цели: " + domain
        for path in ("portrait.essence", "portrait.biography"):
            sources[path] += " + шаг по цели: " + domain
    else:
        warnings.append("Цель вне однозначных правил. Предложенный шаг из сцены может не подойти.")
    # An author-written D scene is a prior incident, not today's action.
    role = ("Профессия — " + card["profession"] if card["profession"] else "Сейчас без оплачиваемой работы")
    scene = CHOICES[picks["choice"]][1]
    step = portrait["goals"]["short_term"][0]
    portrait["biography"] = (f"{role}. {scene} "
                             f"Теперь хочется {facts['goal']}. Первый шаг — {step}.")
    locked = sorted({PATHS[k] for k in facts} | {"real"})
    delta = None
    if correction:
        # Restrict this UI to independent numeric leaves. Text edits could
        # silently contradict an existing goal, biography or protected fact.
        if not re.fullmatch(r"(?i)(?:(?:измени|поменяй|укажи)\s+)?(?:только\s+)?"
                            r"(?:рост|оклад|возраст|наличные|энергия|здоровье|настроение|навык)"
                            r"(?:\s*:\s*|\s+(?:на\s+)?)[0-9][0-9 ]*(?:[.,][0-9]{1,2})?"
                            r"\s*(?:см|%|грн|₴|лет|года|год)?", correction.strip()):
            raise ValueError("Нужно одно числовое поле, например «Энергия: 63». Без второй правки.")
        card, delta = revise(card, correction, locked, facts)
        sources[delta[0]] = "ваша правка"
    assert set(sources) == set(leaves(card))
    return dict(card=card, sources=sources, locked=locked, delta=delta, warnings=warnings)


def build(req, model=None, check=lambda: None):
    facts, birth = prepare(req["description"], req["date"])
    seed = int(digest({k: v for k, v in facts.items() if k != "goal"})[:7], 16)
    mode = req["mode"]
    picks = scene_ids(mode, facts, seed, model, check)
    check()
    result = compose(facts, seed, mode, picks, req.get("edit", ""))
    return dict(result, mode=mode, seed=seed, birth=birth)
