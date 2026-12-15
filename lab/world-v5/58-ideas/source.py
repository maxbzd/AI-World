"""Read-only observation of disposable worlds. No provider, no user save."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from contextlib import closing, contextmanager

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "86012594a125a26329bc48994f3e4eafa3d65279"
# No clinical queue (its priority must be preserved). Only the stock Match
# intervention in each topic, not all ways of addressing a need.
TOPICS = {
    "Сменная работа мешает закончить курс": ("Сменщики", "наставники в свободные часы"),
    "После переезда трудно объясняться в магазинах": ("Новосёлы", "партнёры для языковой практики"),
    "Мастерам без отзывов трудно получить первый заказ": ("Новые мастера", "заказы посильной сложности"),
    "Редко нужные инструменты дорого покупать в одиночку": ("Соседи", "предложения проката по сроку"),
    "Новичкам долго ждать ответов на рабочие вопросы": ("Стажёры", "свободные коллеги нужной специальности"),
    "Людям без компании трудно решиться на первую встречу": ("Новички клуба", "собеседники с общим интересом"),
    "Молодым группам не хватает помещений для репетиций": ("Ансамбли", "залы по составу и акустике"),
    "Машины возвращаются после доставки пустыми": ("Перевозчики", "попутные заказы без перегруза"),
}
UNSEEN = frozenset(list(TOPICS)[-2:])
DEV = range(58001, 58009)
TEST = range(58501, 58549)


def check(ok, label):
    if not ok:
        raise ValueError(label)


def environment():
    return {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "TMPDIR", "TMP", "TEMP") if k in os.environ}


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


@contextmanager
def world(exe, seed, size=36):
    """Only create / advance a fresh database under a private temporary path."""
    with tempfile.TemporaryDirectory(prefix="ideas58-") as directory:
        db = Path(directory) / "world.db"
        for command in (["new", "--seed", str(seed), "--residents", str(size)],
                        ["run", "--days", "364", "--parallel", "0", "--mind", "mock"]):
            subprocess.run([str(exe), *command, "--db", str(db)], check=True, env=environment(),
                           cwd=ROOT, stdout=subprocess.DEVNULL)
        yield db


def eligible(proposal):
    return (proposal["need"] in TOPICS and proposal["parent"] is None
            and proposal["method"] == STOCK[proposal["need"]].get(proposal["track"]))


def stock():
    """Load the actual eight marker interventions. Never look at a title."""
    import re
    source = (ROOT / "core/src/initiatives/ideas.rs").read_text(encoding="utf8")
    wrappers = {k.lower(): v for k, v in re.findall(
        r'Track::(\w+) => format!\("([^"]+)"\)', source)}
    check(len(wrappers) == 4, "stock track wrappers changed")
    book = {}
    for block in source.split("    Problem {")[1:]:
        need = re.search(r'need: "([^"]+)"', block)
        match = re.findall(r'\(Match, "([^"]+)"\)', block.split("],\n    }", 1)[0])
        if need and need[1] in TOPICS:
            check(len(match) == 1, "stock catalogue changed")
            metric = re.search(r'measure: "([^"]+)"', block)
            book[need[1]] = {k: fmt.format(action=match[0], measure=metric[1])
                             for k, fmt in wrappers.items()}
    check(book.keys() == TOPICS.keys(), "unmatched need")
    return book


STOCK = stock()


def read(db, seed, development):
    """At prediction time use earlier successful, personal positive sessions only."""
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        check(con.execute("select count(*) from llm_calls").fetchone() == (0,), "nonlocal call")
        rows = con.execute("select seq,t,kind,subject,payload from events order by seq")
        trace, attempts, cases, born = hashlib.sha256(), 0, [], {}
        expected = 0
        lessons = collections.defaultdict(list)
        for expected, (seq, at, kind, who, raw) in enumerate(rows, 1):
            check(seq == expected, "broken journal")
            trace.update(f"{seq}|{at}|{kind}|{who}|{raw}\n".encode())
            if seq == 1:
                check(kind == "world_created" and json.loads(raw)["seed"] == seed, "wrong seed")
            if kind == "born":
                birth = json.loads(raw)
                check(birth["id"] == who and not birth["real"], "non-synthetic profile")
                born[who] = birth["born"]
            if kind != "action_resolved":
                continue
            event = json.loads(raw)
            check(event["id"] == who, "author mismatch")
            for action in event["actions"]:
                p = action["primitive"]
                if p["kind"] == "initiative" and p["action"]["op"] == "propose":
                    attempts += 1
                    a = p["action"]
                    if (eligible(a) and action["ok"]
                            and not (development and a["need"] in UNSEEN)):
                        check(len(event["actions"]) == 1 and at - born[who] >= 18 * 525960
                              and action["minutes"] == 30
                              and action["price"] is None, "unpaired or nonstandard proposal")
                        seen = {}
                        for entry in reversed(lessons[who]):
                            if 0 < at - entry["at"] <= 90 * 1440:
                                seen.setdefault(entry["subject"], entry)
                        cases.append(dict(seed=seed, seq=seq, at=at, who=who, a=a,
                                          lessons=list(seen.values())[:12]))
                if not action["ok"]:
                    continue
                for actor, effect in action["effects"]:
                    if actor != who or effect["type"] != "life":
                        continue
                    record = effect["record"]
                    if record["change"] != "session" or not record.get("skill"):
                        continue
                    entry = record["entry"]
                    if (entry["at"] == at and entry["minutes"] > 0
                            and entry["subject"] and entry["change"] > 0):
                        lessons[who].append(dict(seq=seq, who=who, at=at, subject=entry["subject"],
                                                 kind=entry["activity"], minutes=entry["minutes"]))
        check(expected > 0, "empty journal")
        return dict(seed=seed, events=expected, proposals=attempts, selected=len(cases),
                    sha256=trace.hexdigest()), cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aiworld", type=Path)
    exe = parser.parse_args().aiworld.resolve()
    with world(exe, 58000, 24) as one, world(exe, 58000, 24) as two:
        left = read(one, 58000, True)
        check(left == read(two, 58000, True), "A/A mismatch")
        print("A/A", left[0])
