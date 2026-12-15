"""Closed effects vocabulary, open combinations. No world mutation here."""
from dataclasses import dataclass

FEE = 1500  # trusted tariff in kopiykas, never read from a model
REPLY_WINDOWS = 2
MAX_WINDOWS = 12
MAX_PEERS = 2
MODES = ("single", "queue", "graph")
NEEDS = ("draft", "release", "fee", "notice", "rest")
GAPS = {
    "accepted": "Нужен отдельный акт приёмки с заказчиком и ID проекта.",
    "adopted": "Нужен факт применения другим жителем со ссылкой на результат.",
    "guarantee": "Гарантировать согласие нельзя; можно только запросить ответ.",
}
# Order is a canonical tie breaker, not the traversal order of a model response.
REQUIRES = {
    "invite": (), "consent": ("invite",), "part1": ("consent",),
    "part2": ("part1",), "draft": ("part2",), "release": ("draft",),
    "fee": ("draft",), "notice": (), "rest": (),
}
WORDS = {
    "draft": ("подготовить общий черновик", "сделать набросок вдвоём"),
    "release": ("объявить о готовом черновике", "опубликовать анонс общего текста"),
    "fee": ("оплатить вклад соавтора", "перевести гонорар напарнику"),
    "notice": ("написать редактору", "сообщить редактору о теме"),
    "rest": ("отдохнуть полчаса", "взять паузу на 30 минут"),
    "accepted": ("добиться приёмки",),
    "adopted": ("внедрить результат",),
    "guarantee": ("гарантировать согласие",),
}


def parse(text):
    """Only entire supported clauses, no execution, prices or inferred consent."""
    if not isinstance(text, str) or not 0 < len(text) <= 500:
        return None
    clauses = " ".join(text.casefold().split()).removesuffix(".").split(" и ")
    lookup = {term: key for key, phrases in WORDS.items() for term in phrases}
    if any(c not in lookup for c in clauses):
        return None
    return sorted(set(lookup[c] for c in clauses))


@dataclass(frozen=True)
class Goal:
    needs: tuple[str, ...]
    windows: int

    @classmethod
    def read(cls, request):
        if type(request) is not dict or set(request) != {"needs", "windows"}:
            raise ValueError("expected only needs and windows")
        targets, windows = request["needs"], request["windows"]
        if (type(targets) is not list or not 1 <= len(targets) <= len(NEEDS)
                or any(type(t) is not str or t not in (*NEEDS, *GAPS) for t in targets)
                or len(set(targets)) != len(targets)
                or type(windows) is not int or not 1 <= windows <= MAX_WINDOWS):
            raise ValueError("unknown, repeated or out-of-bounds request")
        return cls(tuple(sorted(targets)), windows)


@dataclass(frozen=True)
class Material:
    """Content for existing primitives, never a planning feature."""
    title: str = "Карта тихих мест"
    brief: str = "Сверим точки для чтения и составим общий список."
    author: tuple = ("Проверить тишину утром у библиотеки.",
                     "Вынести выходные в отдельную колонку.")
    partner: tuple = ("Отметить доступность читального зала.",
                      "Добавить тихий двор у парка.")

    def notice(self):
        return f"Тема для редакции: {self.title}."

    def announcement(self, project):
        return f"Общий черновик №{project} готов: {self.title}."


@dataclass(frozen=True)
class View:
    # Only the owner's current observations. No seed, future reply, scenario,
    # hidden wallet, private traits of another resident or story text.
    cash: int
    energy: float
    contacts: tuple
    active: tuple
    approved: bool
    project: int | None
    peer: int | None
    invited_at: int | None
    done: frozenset
    tried: tuple
    last_failure: str


@dataclass(frozen=True)
class Step:
    subject: int
    operation: str
    known: dict
    requires: tuple
    reserve_minor: int
    max_minutes: int
    witness: str
    wait_until: int
    alternative: str
    primitive: dict


@dataclass(frozen=True)
class Choice:
    code: str
    missing: str
    visited: tuple
    step: Step | None = None


def compile_graph(goals, rules=REQUIRES):
    """Backward slice, hard cap and explicit cycle rejection before any cost."""
    scope, path = set(), set()

    def visit(node):
        if node in path:
            raise ValueError("cycle")
        if node not in rules or len(path) >= 8:
            raise ValueError("missing producer or depth limit")
        if node in scope:
            return
        path.add(node)
        for parent in rules[node]:
            visit(parent)
        path.remove(node)
        scope.add(node)
        if len(scope) > 12:
            raise ValueError("node budget")

    for target in sorted(goals):
        visit(target)
    # Topological order with explicit stable choice inside each frontier.
    order = []
    while len(order) < len(scope):
        ready = [n for n in scope - set(order) if set(rules[n]) <= set(order)]
        order.append(min(ready, key=lambda n: (PRIORITY.get(n, 99), n)))
    return order


PRIORITY = {op: i for i, op in enumerate(REQUIRES)}


def choose(mode, goal, order, v, window, material, preferred=2):
    """A blocking queue vs. nonblocking traversal of the same sliced graph."""
    visited = []
    waiting = None

    def stop(code, node):
        return Choice(code, node, tuple(visited))

    def offer(node, primitive, minutes, witness, cost=0, fallback="остановка",
              until=None, condition=None):
        known = dict(contacts=v.contacts, project=v.project, cash_minor=v.cash,
                     energy=v.energy, approved=v.approved, confirmed=sorted(v.done),
                     present=v.active, tried=v.tried)
        step = Step(1, node, known,
                    condition or REQUIRES.get(node, ()), cost, minutes, witness,
                    min(goal.windows - 1, until if until is not None else window),
                    fallback, primitive)
        return Choice("act", node, tuple(visited), step)

    if mode not in MODES:
        raise ValueError("unknown scheduler")
    if window >= goal.windows:
        return stop("deadline", next(n for n in order if n not in v.done))
    if 1 not in v.active:
        return stop("unavailable", "actor")
    if "fee" in goal.needs and "fee" not in v.done:
        if not v.approved:
            return stop("unauthorized", "fee")
        if v.cash < FEE:
            return stop("funds", "fee")
    for node in order:
        visited.append(node)
        if node in v.done or not set(REQUIRES[node]) <= v.done:
            continue
        if node == "invite":
            known = (set(v.contacts) & set(v.active) & {2, 3}) - set(v.tried)
            options = sorted(known, key=lambda contact: (contact != preferred, contact))
            if not options or len(v.tried) >= MAX_PEERS:
                return stop(v.last_failure or "no_contact", node)
            op = {"kind": "collaborate", "with": options[0],
                  "title": material.title, "brief": material.brief}
            return offer(node, op, 25, "Invited + исходящее сообщение",
                         fallback="другой знакомый после отказа или закрытия",
                         until=window + REPLY_WINDOWS,
                         condition=("known", "available", "not_tried"))
        if node in ("consent", "draft"):
            if node == "consent" and window >= v.invited_at + REPLY_WINDOWS:
                return offer("close", dict(kind="stop_project", project=v.project),
                             25, "Stopped", fallback="следующий знакомый",
                             condition=("нет ответа в срок",))
            waiting = node
            if mode != "graph":
                break
            continue
        if node in ("part1", "part2"):
            if v.peer not in v.active:
                return stop("left", node)
            if v.energy < 21:
                return stop("energy", node)
            return offer(node, dict(kind="contribute", project=v.project,
                                    entry=material.author[node == "part2"], minutes=60),
                         60, "новая запись автора + 60 минут")
        if node == "release":
            return offer(node, dict(kind="post", text=material.announcement(v.project),
                                    topic="черновик"), 60, "Post с ID в ленте")
        if node == "fee":
            if v.peer not in v.active:
                return stop("left", node)
            return offer(node, dict(kind="transfer", to=v.peer, amount_minor=FEE),
                         10, "две противоположные Cash и оба баланса", FEE)
        if node == "notice":
            if 4 not in v.contacts or 4 not in v.active:
                return stop("no_contact", node)
            return offer(node, dict(kind="message", to=4, text=material.notice()),
                         min(25, 3 + len(material.notice()) // 30),
                         "Message редактору; не прочтение")
        if node == "rest":
            return offer(node, dict(kind="spend_time", activity="relax", minutes=30),
                         30, "30 минут + изменение энергии")
        raise ValueError("no implementation for " + node)
    return stop("wait", waiting) if waiting else stop("complete", "")
