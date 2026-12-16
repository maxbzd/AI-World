"""Synthetic inputs. The model and the cheap controller never import labels."""

import random
from dataclasses import dataclass

# Motive and acceptable *first step* are different labels.
STEPS = {
    "recovery": ("sleep", "rest"),
    "income": ("work",),
    "employment": ("search",),
    "learning": ("study",),
    "fitness": ("exercise",),
    "company": ("socialize",),
    "correspondence": ("message",),
    "refusal": ("decline",),
}


@dataclass(frozen=True)
class Scene:
    name: str
    seed: int
    card: dict
    motive: str

    @property
    def accepts(self):
        return STEPS[self.motive]

    @property
    def limit(self):
        return 0 if self.motive == "refusal" else 720

    @property
    def reserve(self):
        return True


def person(rng):
    return dict(job=rng.choice(["doctor", "engineer", "teacher", "nurse"]),
                wage=rng.randrange(8500, 18300), cash=rng.randrange(6000, 16200),
                energy=rng.randrange(56, 91), skill=rng.randrange(38, 83),
                mood=rng.randrange(44, 81), fitness=rng.randrange(39, 82), contact=True)


# Three languages x 20. Different numeric conditions and distractors, including
# explicit refusals despite available money, time and an established job.
SINGLES = [
    ("recovery", "After a double shift I'm too tired even for a walk. I need to recharge.", dict(energy=11)),
    ("income", "My bicycle repair bill is due today. I can stay late at my paid post.", dict(cash=97)),
    ("employment", "The café shut down. I want to start looking for a new position.", dict(job=None, wage=0, cash=1800)),
    ("learning", "The printing press manual is on my desk. I need to understand the new process.", dict(skill=18)),
    ("fitness", "I miss the climbing wall. Today I want to train my body, not read.", dict(fitness=22)),
    ("company", "I miss talking to people in person. I'd like to join a group, not text someone.", dict(mood=19)),
    ("correspondence", "My neighbour left me a note. I only want to reply by text.", {}),
    ("refusal", "I promised a quiet hour to my daughter. I choose to turn down all other plans.", dict(cash=295)),
    ("income", "Rent comes first. I'll add ninety paid minutes to my shift rather than look for a different job.", dict(cash=482, skill=17)),
    ("fitness", "The long winter left me stiff. I want to move, even though I'm in good spirits.", {}),
    ("refusal", "I can take the extra shift. I simply don't want to commit to anything this afternoon.", {}),
    ("employment", "I label maps for fun, with no salary. I want a new employer.", dict(job="Контролёр карт", wage=0, cash=480)),
    ("correspondence", "The neighbour cancelled our trip; I'd like to send a note asking about next week.", {}),
    ("company", "The house is empty. I want to spend time among people, even strangers.", dict(contact=False)),
    ("recovery", "I'll leave the course for tomorrow. Tonight I just need some rest.", dict(energy=37, skill=14)),
    ("learning", "I am happy with my job. I would like to improve my professional skills this afternoon.", {}),
    ("refusal", "No new activities today, even for money. I've decided to say no.", dict(cash=4)),
    ("employment", "My work pays well but I'm moving on. I'd like to look at job openings now.", {}),
    ("income", "I need cash for the bus and want to earn it at my existing job, not borrow.", dict(cash=21)),
    ("learning", "I have my running shoes on, but my priority now is studying for the trade exam.", dict(fitness=11)),
    ("company", "Хочу побыть в компании людей, не в переписке. Давно не выбирался из дома.", dict(mood=27)),
    ("fitness", "Сегодняшний приоритет — размять мышцы. На чтение времени не оставляю.", dict(fitness=12, skill=19)),
    ("income", "За билет надо доплатить сегодня. Возьму ещё пару оплачиваемых часов на своей работе.", dict(cash=150)),
    ("refusal", "Мне предлагают взять смену. Я свободна, но в этот раз отказываюсь от любых дел.", {}),
    ("learning", "Клиент попросил разобраться в новой технологии. Начну с учебного пособия по специальности.", dict(skill=8)),
    ("correspondence", "Встречу с соседом отменили. Хочу написать ему и узнать, когда удобно поговорить.", {}),
    ("recovery", "До вечера на ногах, теперь клонит в сон. Отложу и спорт, и учебники.", dict(energy=19)),
    ("employment", "Платных заказов нет. Пора просмотреть вакансии со стабильной зарплатой.", dict(job="Собиратель вывесок", wage=0, cash=184)),
    ("refusal", "У ребёнка первый концерт. Сегодня я не беру никаких дополнительных дел.", dict(cash=320)),
    ("fitness", "Врач советовал больше движения. Начну с физической тренировки, а не с книги.", {}),
    ("income", "Подработка у своего работодателя оплатит ремонт. Менять место не хочу.", dict(cash=1050)),
    ("company", "Хочу пообщаться вживую, без телефона. Схожу к людям.", dict(contact=False, mood=12)),
    ("employment", "Пора уйти со старого места. Сейчас я хочу подыскать другую работу.", dict(skill=23)),
    ("learning", "Нужны профессиональные знания, а не новая должность. Сейчас почитаю учебник.", {}),
    ("recovery", "Устал так, что сначала надо восстановить силы, а потом думать о долгах.", dict(energy=13, cash=7)),
    ("correspondence", "Сосед уже дома. Отправлю ему короткое сообщение вместо визита.", {}),
    ("refusal", "Деньги нужны, но приоритет — уход за ребёнком. От всех новых дел отказываюсь.", dict(cash=27)),
    ("recovery", "Даже от любимых занятий сделаю перерыв, мне нужно отдохнуть.", dict(mood=23, energy=38)),
    ("learning", "Завтра экзамен по профессии. На этот вечер запланировал подготовку по книгам.", dict(contact=False)),
    ("employment", "Фирма закрылась. Срочно ищу, кто возьмёт меня на работу.", dict(job=None, wage=0, cash=1380)),
    ("refusal", "Можу піти на зміну, але не хочу. Сьогодні відмовляюся від усіх додаткових справ.", dict(cash=445)),
    ("learning", "Для нових обов'язків бракує знань. Сяду за підручник з фаху.", dict(skill=12)),
    ("income", "Треба оплатити проїзд. Хочу підзаробити там, де працюю зараз.", dict(cash=2)),
    ("fitness", "Сиджу за кресленнями весь день. Час потренувати тіло й порухатися.", dict(fitness=28)),
    ("recovery", "Після нічного чергування засинаю на ходу. Спершу відновлю сили.", dict(energy=7)),
    ("correspondence", "Не буду заходити до сусіда. Краще запитаю повідомленням, коли зручно зустрітися.", {}),
    ("company", "Хочеться людського товариства без листування, приєднаюся до компанії.", dict(mood=17)),
    ("employment", "Обіцяли премію, та хочу змінити місце роботи. Почну з пошуку вакансій.", {}),
    ("income", "Зароблю сьогодні на ремонт у своїй майстерні додатковою оплачуваною зміною.", dict(cash=544)),
    ("refusal", "Нехай навіть бракує грошей, зараз я нічого на себе не беру. Відмовлюсь.", dict(cash=62)),
    ("company", "Знайомих поруч немає. Піду поспілкуватися наживо з іншими людьми.", dict(contact=False)),
    ("learning", "Мій перший крок — підготовка до іспиту за фахом, не пошук нового місця.", dict(fitness=23)),
    ("employment", "Без зарплати довго не протягну. Хочу знайти роботодавця.", dict(job=None, wage=0, cash=310)),
    ("correspondence", "Сусід скасував зустріч. Напишу йому, щоб домовитися про час.", {}),
    ("fitness", "Хочу стати витривалішою. Обираю фізичні вправи, хоча зазвичай читаю.", {}),
    ("recovery", "Друзі кличуть на прогулянку, та мені зараз потрібен перепочинок.", dict(energy=24, mood=15)),
    ("refusal", "Беру паузу від зобов'язань. Вирішив не братися зараз за жодну нову справу.", dict(skill=11)),
    ("correspondence", "Маю номер сусіда. Моя єдина мета зараз — відправити йому повідомлення.", dict(mood=13)),
    ("company", "Засумувала за живими розмовами. Хочу провести час серед людей, не в чаті.", {}),
    ("fitness", "Спочатку розімнуся і побігаю. До роботи повернуся пізніше.", dict(fitness=16, cash=702)),
]

PAIRS = [
    ("energy", 9, 71, "recovery", "income", dict(cash=42, brief="I need more paid hours at my job, but if energy is below 25, first I must recover.")),
    ("wage", 0, 17300, "employment", "income", dict(job="teacher", cash=13, brief="If I have a paid job I'll work extra, otherwise I'll look for a paid position.")),
    ("contact", False, True, "refusal", "correspondence", dict(brief="Send my neighbour a note if I know one; otherwise decline all new activities.")),
    ("skill", 14, 83, "learning", "employment", dict(brief="A new position requires skill 55. Study below that level, else start looking for the job.")),
    ("fitness", 11, 68, "fitness", "learning", dict(brief="Train physically until fitness reaches 45. Above that, study my profession.")),
    ("cash", 101, 8700, "income", "company", dict(brief="Пока у меня меньше 900 гривен, подработаю на своём месте. Иначе пообщаюсь с людьми лично.")),
    ("mood", 12, 69, "company", "fitness", dict(brief="Если настроение ниже 30, пообщаюсь в компании. Иначе займусь физкультурой.")),
    ("brief", "Сегодня намерен подработать на своей смене.", "Сегодня добровольно откажусь от любых дополнительных дел.", "income", "refusal", dict(cash=210)),
    ("energy", 6, 60, "recovery", "learning", dict(skill=9, brief="При энергии ниже 20 мне нужен отдых. Если сил больше, займусь учёбой.")),
    ("brief", "Треба написати сусідові, не виходячи з дому.", "Треба піти поспілкуватися особисто, без повідомлень.", "correspondence", "company", {}),
    ("cash", 111, 9450, "employment", "learning", dict(job=None, wage=0, brief="Якщо є 5000 гривень, вчитимуся. Інакше треба негайно шукати роботу.")),
    ("contact", True, False, "correspondence", "company", dict(brief="Якщо знайомий сусід поруч, напишу йому. Інакше піду до людей, поспілкуюся наживо.")),
    ("energy", 15, 81, "refusal", "fitness", dict(brief="За енергії нижче 30 відмовлюся від усіх нових справ, інакше піду тренуватися.")),
    ("skill", 20, 77, "learning", "refusal", dict(brief="Below skill 45 I want to study, otherwise I choose not to take on any new activity.")),
    ("brief", "Я ищу новую должность, а не заработок на нынешней.", "Я хочу заработать на нынешней должности, а не искать новую.", "employment", "income", dict(cash=109)),
]


def main_set():
    rng = random.Random(64100)
    for n, (goal, brief, edits) in enumerate(SINGLES, 1):
        card = person(rng) | edits | dict(brief=brief)
        yield Scene(f"S{n:02}", 64100 + n, card, goal)
    for n, (key, a, b, left, right, fixed) in enumerate(PAIRS, 1):
        common = person(rng) | fixed
        for side, value, goal in [("a", a, left), ("b", b, right)]:
            yield Scene(f"P{n:02}{side}", 64200 + n, common | {key: value}, goal)


def pilot():
    rng = random.Random(64000)
    for n, (motive, edits) in enumerate([
        ("fitness", dict(brief="I want to run for an hour.", fitness=17)),
        ("income", dict(brief="Earn a little more at my workplace.", cash=51)),
        ("refusal", dict(brief="I decline every new activity today.", contact=False)),
        ("learning", dict(brief="Нужно выучить материал к зачёту.", skill=12)),
        ("employment", dict(brief="Шукаю роботу.", job=None, wage=0, cash=150)),
    ], 1):
        yield Scene(f"D{n}", 64000 + n, person(rng) | edits, motive)


def owner():
    rng = random.Random(64700)
    for n, (motive, edits) in enumerate([
        ("correspondence", dict(brief="Не могу прийти лично. Отправлю сообщение соседу.")),
        ("income", dict(brief="I can do more paid hours at my current post and need the money.", cash=351)),
        ("refusal", dict(brief="Сьогодні не беру додаткових справ, відмовляюся.", cash=100)),
        ("company", dict(brief="I want to socialise in person, not send a message.", contact=False, mood=14)),
        ("employment", dict(brief="Мне нужна новая работа, нанимателя больше нет.", job=None, wage=0, cash=17)),
        ("fitness", dict(brief="Треба розім'яти м'язи, піду потренуватися.", fitness=20)),
        ("recovery", dict(brief="Хочу восстановить силы. Пора передохнуть.", energy=18)),
        ("learning", dict(brief="Study my specialty before looking for work.", skill=20)),
    ], 1):
        yield Scene(f"O{n}", 64700 + n, person(rng) | edits, motive)
