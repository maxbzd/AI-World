"""An experiment is committed by a directory rename, never by overwriting a save."""
from contextlib import closing
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time

LAB = Path(__file__).resolve().parent
DB = "timeline.db"
SAMPLE_DAYS = (1, 7, 30, 90)
MODE = dict(seed=4701, residents=24, warm=21, rules=[
    dict(kind="rent", amount=60, cities=["kyiv"], start=1, days=30, every=1),
    dict(kind="energy", amount=-7, cities=["kyiv"], start=2, days=21, every=2),
    dict(kind="transit", amount=120, cities=[], start=1, days=30, every=1),
])


def build():
    # Cargo resolves target-dir relative to its cwd, including when the parent sets it.
    out = subprocess.check_output(["cargo", "metadata", "--format-version=1",
                                   "--locked", "--no-deps"], cwd=LAB)
    target = Path(json.loads(out)["target_directory"])
    subprocess.run(["cargo", "build", "--locked", "--release"], cwd=LAB, check=True)
    return target / "release" / ("world47.exe" if os.name == "nt" else "world47")


class Cancelled(Exception):
    pass


def check(cancel):
    if cancel.is_set():
        raise Cancelled("Расчёт отменён")


def worker(binary, action, folder, cfg, cancel):
    check(cancel)
    with subprocess.Popen([binary, action], cwd=folder, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        data = json.dumps(cfg).encode()
        deadline = time.monotonic() + 240
        try:
            while True:
                check(cancel)
                if time.monotonic() >= deadline:
                    raise TimeoutError("Расчёт остановлен через 240 секунд")
                try:
                    out, err = proc.communicate(input=data, timeout=0.15)
                    break
                except subprocess.TimeoutExpired:
                    data = None
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
    if proc.returncode:
        raise ValueError(err.decode(errors="replace")[:500] or "Процесс остановлен")
    return json.loads(out)


def fingerprint(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError("Требуется отдельный файл")
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def closed(path):
    if any(Path(str(path)+ext).exists() for ext in ("-wal", "-shm", "-journal")):
        raise ValueError("Сначала закройте все подключения к копии")
    return fingerprint(path)


def connect(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)


def audit(path, cuts):
    """Stream all event rows in original sequence, not ordered by fictional dates."""
    closed(path)
    result = {}
    h = sha256()
    with closing(connect(path)) as db:
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("SQLite: нарушена целостность")
        if db.execute("SELECT count(*) FROM llm_calls").fetchone()[0]:
            raise ValueError("В опыте не должно быть записей внешнего ИИ")
        last = 0
        for row in db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"):
            last += 1
            if row[0] != last:
                raise ValueError("Пропущен номер события")
            h.update((json.dumps(row, separators=(',', ':'))+"\n").encode())
            if last in cuts:
                result[last] = h.hexdigest()
        if last != max(cuts) or result.keys() != set(cuts):
            raise ValueError("Неверная граница журнала")
    return result


def trace(path, start, end, who=None, limit=30):
    """Facts only. Explicitly no transcript, no private message payload."""
    with closing(connect(path)) as db:
        rows = db.execute("SELECT seq,t,kind,subject,payload FROM events "
                          "WHERE seq>? AND seq<=? ORDER BY seq DESC", (start, end))
        notes = []
        for seq, minute, kind, rid, payload in rows:
            if rid != who and kind != "business_monthly":
                continue
            fact = json.loads(payload)
            text = ""
            if kind == "business_monthly":
                cash = dict(fact["wages"]).get(who)
                if cash is not None:
                    text = f"Выплата фирмы №{fact['id']}: {cash/100:,.2f} ₴"
            elif kind == "payday":
                text = f"Оклад внешнего сектора: {fact['amount_minor']/100:,.2f} ₴"
            elif kind == "living_costs":
                text = f"Быт: {fact['amount_minor']/100:,.2f} ₴, в т.ч. жильё и счета: {fact['housing_minor']/100:,.2f} ₴"
            elif kind == "action_resolved":
                actions = fact["actions"]
                text = " · ".join(
                    ("✓ " if a["ok"] else "× ") + label(a["primitive"]) for a in actions
                )
            elif kind == "effects":
                if fact["cause"] == "47:ритм":
                    change = fact["effects"][0][1]["d"]
                    text = f"Ритм среды: поправка к энергии {change:+g} (границы 0…100)"
                else:
                    for _, delta in fact["effects"]:
                        record = delta.get("record", {})
                        if isinstance(record,dict) and record.get("change") == "week" and record.get("days"):
                            text = "Неделя: " + " / ".join(d[1] for d in record["days"])
            elif kind in ("died", "distress", "status_lost", "defaulted"):
                text = {"died":"Смерть","distress":"Финансовые трудности",
                        "status_lost":"Возвращение после утраты статуса",
                        "defaulted":"Банкротство"}[kind]
            if text:
                label_date = (date(2019, 1, 1)+timedelta(days=minute//1440)).isoformat()
                notes.append(dict(seq=seq, at=label_date, text=text))
                if len(notes) == limit:
                    break
        return notes


def label(p):
    value = p["kind"]
    return {
        "initiative":"инициатива", "leisure":"свободное время",
        "say":"разговор", "meet":"встреча", "message":"сообщение",
        "travel":"поездка", "buy":"покупка", "post":"публикация",
        "plan":"план", "review":"пересмотр плана", "society":"сообщество",
        "discovery":"исследование", "spend_time":"занятие", "move":"переезд",
        "collaborate":"совместная работа", "transfer":"перевод",
        "found_business":"новая фирма", "project_reply":"ответ партнёру"
    }.get(value, value)


def stories(out):
    a, b = (out[x]["samples"][-1] for x in ("a", "b"))
    ids = [i for i, row in out["seed"]["people"].items() if row["age"] >= 18]
    ids.sort(key=lambda i: (-abs(a["people"][i]["cash"]-b["people"][i]["cash"]),
                            -abs(a["people"][i]["energy"]-b["people"][i]["energy"]), int(i)))
    return [int(i) for i in ids[:3]]


def experiment(binary, home, config, *, cancel=None, notify=lambda _: None, repeat=False):
    """Only new private files. Ignore leftover pending folders on restart."""
    cancel = cancel or threading.Event()
    started = time.monotonic()
    home.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=home, prefix=".pending-"))
    done = home / ("fork-"+stage.name[9:])
    try:
        origin = stage/"seed"
        origin.mkdir()
        source = origin/DB
        notify("Снимок · создаю автономный мир")
        before = worker(binary, "seed", origin, config, cancel)
        seal = closed(source)
        initial = audit(source, [before["seq"]])[before["seq"]]
        out = dict(config=config, seed=before, source_sha=seal, files={"seed":seal})
        for action in ("a", "control", "b", "replay")[:4 if repeat else 3]:
            check(cancel)
            notify({"a":"А · обычная история", "control":"А/А · контроль с перезапуском",
                    "b":"Б · новые законы", "replay":"Б/Б · повтор с перезапуском"}[action])
            folder = stage/action
            folder.mkdir()
            path = folder/DB
            if closed(source) != seal:
                raise ValueError("Изменился исходный файл")
            shutil.copyfile(source, path)
            if closed(path) != seal or os.path.samefile(source, path):
                raise ValueError("Не удалось изолировать копию")
            result = worker(binary, action, folder, config, cancel)
            hashes = audit(path, [before["seq"], *(s["seq"] for s in result["samples"])])
            if hashes[before["seq"]] != initial:
                raise ValueError("Изменилось прошлое")
            for sample in result["samples"]:
                sample["journal"] = hashes[sample["seq"]]
            if action in ("control", "replay"):
                key = "a" if action == "control" else "b"
                if result != out[key]:
                    raise ValueError(f"Расхождение {key}/{key}: контроль не пройден")
                out[action] = True
                shutil.rmtree(folder)
            else:
                out[action] = result
                out["files"][action] = closed(path)
        out["stories"] = stories(out)
        if closed(source) != seal:
            raise ValueError("Контрольная сумма источника изменилась")
        out["id"] = done.name
        out["seconds"] = round(time.monotonic()-started, 3)
        report = stage/"report.json"
        report.write_text(json.dumps(out, ensure_ascii=False, separators=(",",":")), encoding="utf-8")
        (stage/"check.sha256").write_text(fingerprint(report), encoding="ascii")
        check(cancel)
        stage.rename(done)
        return out
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def load_run(home, name):
    if name not in archived(home):
        raise ValueError("Нет завершённой пары с таким номером")
    folder = home/name
    report = folder/"report.json"
    if fingerprint(report) != (folder/"check.sha256").read_text(encoding="ascii"):
        raise ValueError("Нарушена целостность отчёта")
    out = json.loads(report.read_bytes())
    for key in ("seed", "a", "b"):
        if (folder/key).is_symlink() or closed(folder/key/DB) != out["files"][key]:
            raise ValueError("Контрольная сумма копии не совпала")
    return out


def archived(home):
    return [d.name for d in sorted((d for d in home.glob("fork-*") if d.is_dir() and
            not d.is_symlink() and (d/"check.sha256").is_file()),
            key=lambda d: d.stat().st_mtime_ns, reverse=True)]
