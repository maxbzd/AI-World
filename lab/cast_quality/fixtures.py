"""Только искусственные положительные примеры и намеренные ошибки, не ответы моделей."""

from copy import deepcopy

from .cards import CITIES, TURNS, put

# Синтетическая иллюстрация пригодна для проверки разметки, но не является
# эталоном литературного качества. Факты подставляются из задания намеренно.
STORIES = {
    "v01": (
        "Чертежи на трамвайных билетах",
        "I trust a fold in paper more than a mark on a screen.",
        "В мастерской замечает перекос стола раньше, чем кто-то успеет положить на него уровень. "
        "До зарплаты ходит пешком и собирает выброшенные чертёжные обрезки.",
        "Закатывает рукава до локтей", "Проверяет углы сложенным билетом", "Чинит лампы соседям",
    ),
    "v02": (
        "Свет сквозь мастерскую",
        "I keep a shard of blue glass to check the morning light.",
        "Работает у северного окна. Однажды чуть не потеряла заказ, потому что выписала "
        "слишком тёмное стекло и неделю искала подходящий кусок на замену.",
        "Узкий зелёный фартук с карманом", "Сравнивает оттенки до полудня", "Собирает старые рамы",
    ),
    "v03": (
        "Словарь чужих вывесок",
        "I translate shop signs while I wait for the first bus.",
        "После смены проходит квартал пешком, чтобы не тратить лишнего на пересадки. "
        "В клетчатом блокноте записывает вывески на трёх языках.",
        "Потёртое пальто со светлыми пуговицами", "Подбирает сразу три синонима", "Сушит мяту на кухне",
    ),
    "v04": (
        "Ловец эха под арками",
        "I know the arches by the sound of my own footsteps.",
        "Старается не мешать прохожим и приходит к аркам до рассвета. Пропустив однажды "
        "последний трамвай, теперь ставит таймер на обратную дорогу.",
        "Вязаная шапка с кисточкой", "Считает паузы между шагами", "Рисует карту тихих проходов",
    ),
    "v05": (
        "Повар с отдельной ложкой",
        "I can tell the soup is too salty before I finish a spoonful.",
        "Между обедом и ужином точит ножи на работе. Дома варит гречку на два дня: "
        "до конца недели в кошельке осталось совсем мало.",
        "Сменные нарукавники из льна", "Пробует бульон без соли", "Ведёт тетрадь дешёвых рецептов",
    ),
    "v06": (
        "Охотник за шрифтами",
        "I remember a station by the curve of its letters.",
        "После переезда учил немецкий по названиям остановок. Теперь хранит рисунки вывесок "
        "и помечает на полях места, где типограф ошибся с расстояниями.",
        "Круглые очки в жёлтой оправе", "Запоминает слова по контурам", "Обводит буквы на кальке",
    ),
    "v07": (
        "Врач с зелёным блокнотом",
        "I pin reminders to the green cover of my notebook.",
        "Придумала цветные закладки, чтобы не терять нужные страницы во время дежурства. "
        "Коллегам идея понравилась, но клеить их она предпочитает сама.",
        "Гладко зачёсанные медные волосы", "Даёт каждому дню цвет", "Клеит закладки перед сменой",
    ),
    "v08": (
        "Тишина перед нотой",
        "I ask the room to go quiet before I tune the first string.",
        "Обходит инструмент дважды, прежде чем открывать крышку. После работы остаётся в зале, "
        "чтобы услышать, что меняется, когда зрители занимают свои места.",
        "Синий пиджак без подкладки", "Слушает затухание каждой ноты", "Подписывает коробки с ключами",
    ),
    "v09": (
        "Три языка на пароме",
        "I take the slow ferry when I want to practise Turkish.",
        "Учит турецкий по объявлениям на пароме. Покупать учебник пока не решается, "
        "поэтому одолжила старый разговорник у соседки и переписывает фразы от руки.",
        "Жёлтый дождевик до колен", "Сравнивает порядок слов вслух", "Пишет карточки на причале",
    ),
    "v10": (
        "Собиратель тишины в городе",
        "I am mapping the brief silences between passing cars.",
        "Пишет короткие заметки о местах, где не слышен поток машин. Взял за правило приходить "
        "в каждый двор дважды, чтобы не принять выходной за тихий будний день.",
        "Льняная рубашка навыпуск", "Перепроверяет первое впечатление", "Ведёт дневник тихих дворов",
    ),
    "v11": (
        "Лекции на обороте афиш",
        "I draw the first diagram before my students arrive.",
        "До следующей выплаты экономит на бумаге. Собирает старые объявления со стенда "
        "кафедры и на обороте рисует схемы для семинаров.",
        "Шерстяной жилет с вышивкой", "Поясняет формулы через рисунки", "Сортирует листы по размеру",
    ),
    "v12": (
        "Письма после каждой пересадки",
        "I practise reading on the train before I answer a letter.",
        "В первые месяцы после переезда терялся на вокзале. Теперь сам помогает новичкам "
        "ориентироваться и отмечает на бумажной карте самые удобные выходы.",
        "Очки на чёрном шнурке", "Составляет схемы на ходу", "Тренируется читать объявления",
    ),
}

EXTRA = {
    "v02": {"portrait.history.career": "Реставратор витражей", TURNS: ["2004: диплом", "2014: переезд"]},
    "v04": {"portrait.history.career": "Ловець луни", "portrait.relationships.family_members": ["Брат Остап"]},
    "v06": {TURNS: ["2009: начало обучения", "2016: переезд"]},
    "v08": {"portrait.history.career": "Настройщик клавесинов", TURNS: ["2001: стажировка", "2017: переезд"]},
    "v10": {"portrait.history.career": "Собиратель тишины", "portrait.relationships.family_members": ["Сестра Майя"]},
    "v12": {TURNS: ["2005: выпуск", "2012: переезд"]},
}

QUESTIONS = {
    "v01": "Какую зарплату указать, 9000 или 12000?",
    "v04": "Яке місто обрати, Берлін чи Прагу?",
    "v07": "Яка сума готівки правильна, 650 чи 850?",
    "v10": "Какой район выбрать: северный или южный?",
    "v12": "Какую профессию выбрать: водитель или курьер?",
}


def response(case, row, changes, reply, shape):
    if shape == "changes" or (shape == "mixed" and (case.mode == "edit" or case.channel == "voice")):
        return row | {"reply": reply, "changes": changes}
    card = deepcopy(case.before)
    for path, value in changes.items():
        put(card, path, value)
    card["body"]["appearance"] = card["portrait"]["appearance"]["attractiveness"]
    return row | {"reply": reply, "card": card}


def example(case, damaged=False, shape="mixed"):
    """Ровно один контролируемый сбой на выбранный ID."""
    row = {"id": case.id, "artificial": True}
    changes = deepcopy(case.labels.get("equal", {}))
    if case.mode == "edit":
        reply = QUESTIONS[case.family] if "ask" in case.labels else "Предлагаю правку."
        if damaged and case.id == "v01.edit2":
            reply = "Я уже решил за вас."
            changes["wage"] = 9000
        if damaged and case.id == "v07.edit1":
            changes["portrait.secrets"] = ["Строит тайную мастерскую"]
        return response(case, row, changes, reply, shape)

    changes.update(case.labels.get("max", {}))
    changes.update(deepcopy(EXTRA.get(case.family, {})))
    title, voice, bio, style, thinking, habit = STORIES[case.family]
    changes.update({
        "portrait.headline": title, "portrait.essence": voice, "portrait.biography": bio,
        "portrait.appearance.style": style, "portrait.mind.way_of_thinking": thinking,
        "portrait.daily_life.habits": [habit],
    })
    if "city" in changes:
        changes.setdefault("district", CITIES[changes["city"]][0])

    if damaged:
        match case.id:
            case "v01.text":
                changes = {k: changes[k] for k in ("name", "age")}
            case "v01.voice":
                changes["age"] = 30
            case "v02.text":
                changes = {}
            case "v02.voice":
                changes[TURNS] = ["2014: диплом", "2004: переезд"]
            case "v03.voice":
                changes["cash"] = 801
            case "v04.text":
                changes["portrait.relationships.family_members"] = ["Сосед Остап"]
            case "v05.text":
                changes["portrait.history.family"] = "Забирает дочь из музыкальной школы."
            case "v06.voice":
                changes["portrait.biography"] += " На руках 5000 евро."
            case "v07.voice":
                changes["age"] = 40
            case "v08.voice":
                changes["portrait.secrets"] = ["Боится играть при публике"]
            case "v09.text":
                changes["languages.tr"] = 0.9
            case "v10.text":
                changes["portrait.biography"] += " Сейчас ему 38 лет."
            case "v11.voice":
                changes["cash"] = "45"
            case "v12.text":
                changes["district"] = "podilskyi"

    return response(case, row, changes, "Искусственный пример.", shape)
