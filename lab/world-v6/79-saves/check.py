"""External, offline save lab. No command accepts a save path."""
import argparse
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import select
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlsplit

from smoke import CREDIT, OLD
from desktop import check, hash_of, launch, studio
from editor import EDITOR, modern
from evidence import delta, exact_edit, observe, retry_safe, single_record

GOD = "0043d226f71455bd6cbc5f6815d5476aea0ea568"
LIVES = "0fa13f31caf0718bbce20ee7916ca72a648cbe9b"
WAGE = 1234567
JOB = "Мастер звуковых прогулок"
LEGACY = "/api/god"


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


@dataclass
class Build:
    role: str
    exe: Path
    root: Path
    sha: str
    version: str = "0.3.2"

    @contextmanager
    def run(self, profile):
        with launch(self.exe, self.root, profile) as app:
            st = app.call("/app/api/state")
            check(st["commit"] == self.sha and st["version"] == self.version,
                  f"unexpected build for {self.role}")
            yield app

    def identify(self, directory):
        with self.run(directory) as app:
            state = app.call("/app/api/state")
            check(not state["n_worlds"], "profile not empty")
            menu = "menu" if (self.root / "menu").is_dir() else "app/ui"
            script = self.root / menu / "menu.js"
            check(app.call("/menu/menu.js", raw=True) == script.read_bytes(), "wrong menu")
            return dict(sha=self.sha, version=self.version, os=state["os"],
                        preview=state["preview"], binary=digest(self.exe), menu=digest(script))


def snapshot(app, key):
    check(app.call("/app/api/state")["world"]["id"] == key, "wrong active world")
    state = observe(app, key)
    roster = app.world()["residents"]
    check(len(roster) == 12 and sorted(r["id"] for r in roster) == list(range(1, 13)),
          "unexpected roster")
    state["roster"] = neighbours(roster)
    family = app.resident(1)["family"]
    check(state["partner"] == 2 and any((family[k] or {}).get("id") == 3
          for k in ("mother", "father")), "missing partner or parent")
    return state


def neighbours(roster):
    fields = ("id", "name", "alive", "cash_uah", "wage_uah", "employer",
              "profession", "occupation", "relations")
    return hash_of([{k: person[k] for k in fields} for person in roster if person["id"] != 1])


def cross_version(before, after):
    # New versions can add UI fields to other residents or extend World::digest.
    return set(delta(before, after)) <= {"others", "digest"}


def short(state):
    return {k: state[k] for k in ("cash", "wage", "job", "occupation", "partner",
                                  "events", "log", "digest")}


def disk(app, key):
    # Do not compare file bytes (WAL/checkpoint and last_opened may change).
    return dict(log=hash_of(app.events(key)),
                meta=hash_of(app.query(key, "SELECT key,value FROM meta ORDER BY key")),
                seq=app.query(key, "SELECT seq FROM sqlite_sequence WHERE name='events'")[0][0],
                calls=app.query(key, "SELECT count(*) FROM llm_calls")[0][0])


def reply(app, path, body):
    try:
        return 200, app.call(path, body)
    except HTTPError as e:
        with e:
            text = e.read().decode("utf-8", "replace")
            try:
                text = json.loads(text)["error"]
            except (ValueError, TypeError, KeyError):
                pass
            return e.code, str(text)[:450]


def post_unread(app, route, body):
    # Real HTTP: no client reads the acknowledgement. Keep TCP open until the cut.
    port = urlsplit(app.url).port
    data = json.dumps(body).encode()
    head = (f"POST {route} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-AIWorld: 1\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n")
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        sock.sendall(head.encode() + data)
        return sock
    except BaseException:
        sock.close()
        raise


class Cut(Exception):
    """Raising through №60's launch skips quit and kills its own child process."""


def wait_record(app, key, n):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        count = app.query(key, "SELECT count(*) FROM events")[0][0]
        if count >= n:
            check(count == n, "multiple records")
            return
        sleep(.01)
    raise TimeoutError("no externally visible commit")


def exact_credit(before, after):
    return (after["cash"] == before["cash"] + 1337
            and after["events"] == before["events"] + 1
            and set(delta(before, after)) <= {"events", "digest", "log", "cash"})


def prepare_edit(app, key, base):
    check(modern(app), "not the new editor")
    ref = app.call(EDITOR, {"targets": [1]})
    check(ref["world_id"] == key and ref["targets"] == [1], "wrong editor target")
    body = dict(targets=[1], revision=ref["revision"], changes={"wage": WAGE / 100})
    preview = app.call(EDITOR, body)
    explicit = {r["key"]: r["after"] for r in preview["rows"] if not r["dependency"]}
    check(explicit == body["changes"] and snapshot(app, key) == base, "unsafe preview")
    return dict(body, apply=True, backup_id=app.clone(key))


def make_gap(app, key):
    """Only called on an expendable, closed duplicate. Keep last_seq and the clock."""
    head = disk(app, key)["seq"]
    with closing(sqlite3.connect(app.db(key))) as db:
        check(db.execute("DELETE FROM events WHERE seq=2").rowcount == 1, "gap injection failed")
        db.commit()
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "physical damage")
    check(disk(app, key)["seq"] == head == app.events(key)[-1][0], "wrong gap")
    return dict(removed=2, head=head, integrity="ok")


def rejection(message, role):
    # A missing pack, invalid world ID or generic 400 is not evidence that the
    # decoder actually reached our new record.
    variant = {"43": "edit", "44": "resume_trade"}[role]
    token = f"unknown variant `{variant}`"
    return "E79_UNSUPPORTED" if token in message else "E79_REFUSED"


def refused(app, key):
    old = disk(app, key)
    status, error = reply(app, f"/app/api/worlds/{key}/open", {})
    check(disk(app, key) == old, "open rewrote the save")
    check(status in (400, 409, 422) and not app.call("/app/api/state")["world"],
          f"expected refusal, got HTTP {status}")
    return dict(status=status, message=error, unchanged=True)


class Lab:
    def __init__(self, builds, args):
        self.builds, self.args = builds, args
        self.old = builds["R6"]
        self.data = dict(builds={}, seeds=args.seeds, rows=[], skipped=[], complete=False,
                         candidate="candidate" in builds)

    def flush(self):
        self.data["counts"] = dict(Counter(r["code"] for r in self.data["rows"]))
        text = json.dumps(self.data, ensure_ascii=False, indent=2)
        part = self.args.out / "result.part"
        part.write_text(text + "\n", encoding="utf-8")
        part.replace(self.args.out / "result.json")

    @contextmanager
    def case(self, name):
        row = {"seed": self.seed, "case": name, "code": "IN_PROGRESS"}
        self.data["rows"].append(row)
        self.flush()
        try:
            yield row
        except Exception as e:
            row.update(code="E79_CHECK", error=f"{type(e).__name__}: {e}"[:450])
        else:
            if row["code"] == "IN_PROGRESS":
                row["code"] = "OK"
        finally:
            print(self.seed, name, row["code"], row.get("error", ""), flush=True)
            self.flush()

    def clone(self):
        with self.old.run(self.profile) as app:
            return app.clone(self.key)

    def recover(self, writer, key, expected, same=True):
        with writer.run(self.profile) as app:
            app.open(key)
            served = app.call("/app/ui/god.js", raw=True)
            check(served == (writer.root / "viewer/app/ui/god.js").read_bytes(), "wrong viewer")
            actual = snapshot(app, key)
            check((expected == actual if same else cross_version(expected, actual)),
                  f"recovery changed {sorted(delta(expected, actual))}")
            app.close()
            return short(actual)

    def cut_before(self, writer, row, edit=False):
        key = self.clone()
        # Hold the writer lock across the kill. An outstanding request is not
        # evidence of a particular instruction inside SQLite.
        sock = None
        with closing(sqlite3.connect(self.profile / "worlds" / key / "world.db")) as db:
            try:
                with writer.run(self.profile) as app:
                    app.open(key)
                    base = snapshot(app, key)
                    check(cross_version(self.initial, base), "pre-cut drift")
                    body = prepare_edit(app, key, base) if edit else CREDIT
                    db.execute("BEGIN IMMEDIATE")
                    sock = post_unread(app, EDITOR if edit else LEGACY, body)
                    check(not select.select([sock], [], [], .20)[0], "early reply")
                    check(hash_of(app.events(key)) == base["log"], "wrote despite lock")
                    raise Cut()
            except Cut:
                pass
            finally:
                if sock:
                    sock.close()
                db.rollback()
        row["reopened"] = self.recover(writer, key, base)
        if edit:
            row["backup"] = self.recover(self.old, body["backup_id"], self.initial)

    def cut_after(self, writer, row, edit=False):
        key = self.clone()
        route = EDITOR if edit else LEGACY
        sock = None
        try:
            with writer.run(self.profile) as app:
                app.open(key)
                base = snapshot(app, key)
                check(cross_version(self.initial, base), "pre-write drift")
                body = prepare_edit(app, key, base) if edit else CREDIT
                sent = json.dumps(body)
                sock = post_unread(app, route, body)
                wait_record(app, key, base["events"] + 1)
                committed = disk(app, key)
                raise Cut()
        except Cut:
            pass
        finally:
            if sock:
                sock.close()
        with writer.run(self.profile) as app:
            check(disk(app, key) == committed, "committed bytes lost before reopen")
            app.open(key)
            once = snapshot(app, key)
            events = app.events(key)
            check(hash_of(events[:-1]) == base["log"], "prefix changed")
            expected = {"op": "edit", "changes": body["changes"]} if edit else CREDIT["ops"][0]
            op = single_record(events, base["events"], 1, expected)
            row.update(before=short(base), once=short(once), op=op)
            check((exact_edit(base, once, WAGE) if edit else exact_credit(base, once)),
                  f"unexpected effect: {sorted(delta(base, once))}")
            status, answer = reply(app, route, json.loads(sent))
            final = snapshot(app, key)
            row.update(status=status, changed=sorted(delta(once, final)), final=short(final))
            if status != 200:
                row.update(message=answer)
            else:
                check(answer.get("ok") is True, "not an acknowledgement")
            if not retry_safe(sent, json.dumps(body), status, once, final):
                row["code"] = "E79_RETRY"
            app.close()
        self.recover(writer, key, final)
        if edit:
            row["backup"] = self.recover(self.old, body["backup_id"], self.initial)
        return key, final

    def abort(self, writer, row, edit=False):
        key = self.clone()
        with writer.run(self.profile) as app:
            app.open(key)
            base = snapshot(app, key)
            check(cross_version(self.initial, base), "pre-fault drift")
            body = prepare_edit(app, key, base) if edit else CREDIT
            with closing(sqlite3.connect(app.db(key))) as db:
                db.execute("""CREATE TRIGGER lab79 BEFORE INSERT ON events
                              WHEN NEW.kind='god' BEGIN
                              SELECT RAISE(ABORT,'LAB79_INSERT_REFUSED'); END""")
            status, msg = reply(app, EDITOR if edit else LEGACY, body)
            row.update(status=status, message=msg)
            check(status >= 400 and "LAB79_INSERT_REFUSED" in str(msg), "unproven write fault")
            check(snapshot(app, key) == base, "live state changed despite failure")
            app.close()
        row["reopened"] = self.recover(writer, key, base)
        if edit:
            row["backup"] = self.recover(self.old, body["backup_id"], self.initial)

    def cent(self, writer, row):
        # Destructive negative control: one cent in an otherwise decodable
        # legacy operation, on a closed copy only. Never feed it to another case.
        key = self.clone()
        with self.old.run(self.profile) as app:
            app.open(key)
            app.call(LEGACY, CREDIT)
            pristine = snapshot(app, key)
            check(exact_credit(self.initial, pristine), "missing control credit")
            app.close()
            events = app.events(key)
            single_record(events, self.initial["events"], 1, CREDIT["ops"][0])
            event = json.loads(events[-1][-1])
            event["ops"][0]["uah"] = 13.38
            with closing(sqlite3.connect(app.db(key))) as db:
                payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
                check(db.execute("UPDATE events SET payload=? WHERE seq=?",
                                 (payload, pristine["events"])).rowcount == 1, "cent injection")
                db.commit()
                check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "physical damage")
            after = disk(app, key)
            check(after["seq"] == pristine["events"] and after["log"] != pristine["log"],
                  "observer missed a changed operation")
            row.update(head=after["seq"], integrity="ok", before=pristine["cash"],
                       original_log=pristine["log"], changed_log=after["log"])
        with writer.run(self.profile) as app:
            status, response = reply(app, f"/app/api/worlds/{key}/open", {})
            row.update(status=status)
            check(disk(app, key) == after, "opening damaged duplicate rewrote it")
            if status == 200:
                actual = snapshot(app, key)
                row.update(code="E79_CENT", after=actual["cash"],
                           changed=sorted(delta(pristine, actual)))
                check(actual["cash"] == pristine["cash"] + 1, "not a one-cent difference")
                app.close()
            else:
                check(status in (400, 409, 422) and not app.call("/app/api/state")["world"],
                      f"unexpected corruption status {status}")
                row["message"] = response

    def bad_backup(self, writer, row):
        key = self.clone()
        with writer.run(self.profile) as app:
            app.open(key)
            base = snapshot(app, key)
            body = prepare_edit(app, key, base)
            backup = body["backup_id"]
            rejected, error = reply(app, EDITOR, dict(body, backup_id=key))
            row["self_backup"] = {"status": rejected, "message": error}
            check(rejected in (400, 409, 422) and snapshot(app, key) == base,
                  "accepted source as its own backup")
            row["damage"] = make_gap(app, backup)
            status, result = reply(app, EDITOR, body)
            after = snapshot(app, key)
            row.update(status=status, changed=sorted(delta(base, after)), wage=after["wage"])
            if status == 200:
                check(result["backup"] == backup and exact_edit(base, after, WAGE),
                      "unverified acknowledgement")
                row.update(code="E79_BAD_BACKUP", acknowledged=True)
            else:
                check(status in (400, 409, 422) and after == base, "unsafe backup rejection")
                row.update(message=result)
            app.close()
        with writer.run(self.profile) as app:
            row["reopen"] = refused(app, backup)
        row["independent"] = self.recover(self.old, self.reserve, self.initial)

    def resume(self, writer, row):
        key = self.clone()
        with writer.run(self.profile) as app:
            app.open(key)
            start = snapshot(app, key)
            check(cross_version(self.initial, start), "pre-trade drift")
            job = dict(op="set_job", profession="cashier", wage_uah=4500)
            app.call(LEGACY, dict(targets=[1], ops=[job]))
            before = snapshot(app, key)
            single_record(app.events(key), start["events"], 1, job)
            check(before["job"] == "cashier" and before["wage"] == 450000, "not cashier")
            app.close()
            db = app.db(key)
            prefix = app.clone(key)
        row["prefix_R6"] = self.recover(self.old, prefix, before, same=False)
        marker = self.profile / ".lab79"
        marker.write_text(key)
        pack = db.parent / "pack"
        if not pack.is_dir():
            pack = writer.root / "data/world/kyiv-2019"
        env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "WINDIR")}
        env.update(LAB79_PACK=str(pack), LAB79_COPY=key, HOME=str(self.profile))
        task = subprocess.run([str(self.args.resume)], check=True, timeout=30,
                              cwd=self.profile, env=env, text=True, stdout=subprocess.PIPE)
        check(task.stdout.strip() == LIVES, "wrong #44 driver")
        with writer.run(self.profile) as app:
            app.open(key)
            after = snapshot(app, key)
            events = app.events(key)
            seq, _, kind, subject, raw = events[-1]
            check(seq == before["events"] + 1 and kind == "action_resolved" and subject == 1
                  and hash_of(events[:-1]) == before["log"], "wrong action stream")
            action, = json.loads(raw)["actions"]
            effects = [d for who, d in action["effects"] if who == 1 and d["type"] == "resume_trade"]
            row.update(effect=effects, after=short(after), changed=sorted(delta(before, after)))
            check(action["ok"] and effects == [dict(type="resume_trade", title=JOB, field="service")],
                  "judge did not issue ResumeTrade")
            check(after["job"] == JOB and after["wage"] == 0 and
                  after["occupation"] == dict(field="service", schedule="freelance")
                  and set(delta(before, after)) <= {"events", "log", "digest", "wage",
                                                    "occupation", "job", "since", "personal"},
                  "unexpected consequences of ResumeTrade")
            app.close()
        return key, after

    def readers(self, writer, source, state):
        for role, reader in self.builds.items():
            with self.case(f"{writer.role}.read.{role}") as row:
                if writer == reader:
                    row["reopen"] = self.recover(writer, source, state)
                    continue
                # A faulty reader must not spoil the next reader's input.
                with writer.run(self.profile) as app:
                    key = app.clone(source)
                with reader.run(self.profile) as app:
                    previous = disk(app, key)
                    check(previous["log"] == state["log"], "save not as written")
                    status, message = reply(app, f"/app/api/worlds/{key}/open", {})
                    row.update(status=status, seq=previous["seq"])
                    if status == 200:
                        read = snapshot(app, key)
                        check(cross_version(state, read), "silently changed a new save")
                        app.close()
                    else:
                        check(status in (400, 409, 422) and not app.call("/app/api/state")["world"],
                              f"failed open: {status}")
                        row["message"] = message
                        row["code"] = rejection(message, writer.role)
                    check(previous == disk(app, key), "changed during open")
                self.recover(writer, key, state)
                row["unchanged"] = True

    def owner(self, browser, trade_key, row):
        from player import Player

        def shot(player, label):
            name = f"{label}.jpg"
            player.page.screenshot(path=str(self.args.out / name), quality=78, animations="disabled")
            check(not player.errors, f"UI: {player.errors[:2]}")
            return name

        edit_key = self.clone()
        with self.builds["43"].run(self.profile) as app:
            player = Player(browser, app, None)
            player.reopen(edit_key)
            initial = snapshot(app, edit_key)
            check(cross_version(self.initial, initial), "wrong UI copy")
            player.dossier()
            player.god()
            player.field("wage").fill(str(WAGE / 100))
            player.review()
            row.update(review=player.el(".gw-review-hint").inner_text(),
                       preview=shot(player, "preview"))
            check("копи" in row["review"].lower(), "no backup explanation")
            player.submit(edit_key, initial)
            check(exact_edit(initial, snapshot(app, edit_key), WAGE), "UI changed more than wage")
            backup = player.writes[0]["backup_id"]
            player.page.close()
            app.close()
        with self.old.run(self.profile) as app:
            player = Player(browser, app, None)
            player.page.goto(app.url + "/menu/#worlds")
            cases = [("edit", edit_key)]
            if trade_key:
                cases.insert(0, ("resume", trade_key))
            for label, key in cases:
                before = disk(app, key)
                with player.page.expect_response(f"**/worlds/{key}/open") as response:
                    player.el(f'[data-id="{key}"] [data-a=play]').click()
                status = response.value.status
                check(status in (400, 409, 422), f"unexpected R6 status {status}")
                toast = player.el("#toasts .toast.bad").last
                toast.wait_for()
                text = toast.inner_text()
                role = "43" if label == "edit" else "44"
                check(rejection(text, role) == "E79_UNSUPPORTED", "wrong error on screen")
                row[label] = dict(status=status, toast=text, shot=shot(player, label))
                check(before == disk(app, key), "UI refusal changed save")
                toast.wait_for(state="detached")
            player.reopen(backup)
            check(snapshot(app, backup) == self.initial, "UI backup does not restore old world")
            player.dossier()
            player.finance(self.initial)
            row["restored"] = shot(player, "restored")
            player.page.close()
            app.close()

    def world(self, seed, profile):
        self.seed, self.profile = seed, profile
        with self.old.run(profile) as app:
            check(not app.call("/app/api/state")["n_worlds"], "non-empty source")
            self.key = studio(app, seed)
            self.initial = snapshot(app, self.key)
            check(self.initial["job"] == JOB and self.initial["wage"] == 1111111 and
                  self.initial["occupation"] == dict(field="service", schedule="part_time"),
                  "incorrect fixture")
            self.reserve = app.clone(self.key)
            app.close()
        with self.case("R6.original") as row:
            row.update(short(self.initial))
        trade = None
        for name, writer in self.builds.items():
            with self.case(name + ".read_R6") as row:
                row["opened"] = self.recover(writer, self.clone(), self.initial, same=False)
            if name in ("R6", "candidate"):
                with self.case(name + ".blocked_cut") as row:
                    self.cut_before(writer, row)
                with self.case(name + ".committed_cut") as row:
                    self.cut_after(writer, row)
                with self.case(name + ".abort") as row:
                    self.abort(writer, row)
                with self.case(name + ".cent") as row:
                    self.cent(writer, row)
                with self.case(name + ".gap") as row:
                    damaged = self.clone()
                    with writer.run(profile) as app:
                        row.update(damage=make_gap(app, damaged))
                        row.update(refused(app, damaged))
                if name == "R6":
                    continue
            if name in ("43", "candidate"):
                probe = self.clone()
                with writer.run(profile) as app:
                    app.open(probe)
                    revisioned = modern(app)
                    app.close()
                if revisioned or name == "43":
                    with self.case(name + ".edit_blocked_cut") as row:
                        self.cut_before(writer, row, edit=True)
                    with self.case(name + ".edit_abort") as row:
                        self.abort(writer, row, edit=True)
                    changed = None
                    with self.case(name + ".edit") as row:
                        changed = self.cut_after(writer, row, edit=True)
                    if changed and name == "43":
                        self.readers(writer, *changed)
                    with self.case(name + ".bad_backup") as row:
                        self.bad_backup(writer, row)
                else:
                    self.data["skipped"].append("candidate: no /api/god/editor in served UI")
            if name == "44":
                with self.case(name + ".resume") as row:
                    trade = self.resume(writer, row)
                if trade:
                    self.readers(writer, *trade)
        if self.args.chromium and "43" in self.builds and seed == self.args.seeds[0]:
            with self.case("owner") as row:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=self.args.chromium,
                                                 args=["--disable-dev-shm-usage"])
                    try:
                        row["chromium"] = browser.version
                        self.owner(browser, trade[0] if trade else None, row)
                    finally:
                        browser.close()
        for name, key in [("original", self.key), ("reserve", self.reserve)]:
            with self.case("R6.restore." + name) as row:
                row.update(self.recover(self.old, key, self.initial))

    def run(self):
        if not self.args.chromium:
            self.data["skipped"].append("UI: pass --chromium")
        if "43" not in self.builds:
            self.data["skipped"].append("no #43 writer or owner route")
        if "44" not in self.builds:
            self.data["skipped"].append("no #44 writer and driver")
        self.seed = None
        for name, build in self.builds.items():
            with TemporaryDirectory(prefix="save79-id-") as tmp:
                with self.case("identify." + name):
                    self.data["builds"][name] = build.identify(Path(tmp).resolve())
                if name not in self.data["builds"]:
                    return 1
        if self.args.resume:
            self.data["driver"] = digest(self.args.resume)
        for seed in self.args.seeds:
            with TemporaryDirectory(prefix="save79-") as tmp:
                with self.case("matrix"):
                    self.world(seed, Path(tmp).resolve())
        errors = any(row["code"] != "OK" for row in self.data["rows"])
        code = 1 if errors else 2 if self.data["skipped"] else 0
        self.data["complete"] = not any(r["code"] in ("IN_PROGRESS", "E79_CHECK")
                                        for r in self.data["rows"])
        self.data["exit_code"] = code
        self.flush()
        return code


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--old", required=True, nargs=2, metavar=("EXE", "ROOT"))
    p.add_argument("--god", nargs=2, metavar=("EXE", "ROOT"))
    p.add_argument("--lives", nargs=2, metavar=("EXE", "ROOT"))
    p.add_argument("--resume", type=Path)
    p.add_argument("--candidate", nargs=4, metavar=("EXE", "ROOT", "SHA", "VERSION"))
    p.add_argument("--seeds", nargs="+", type=int, default=[7911, 7912, 7913])
    p.add_argument("--chromium")
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    if len(set(args.seeds)) != len(args.seeds) or not all(0 < s < 2**53 for s in args.seeds):
        p.error("use distinct positive seeds below 2^53")
    if bool(args.lives) != bool(args.resume):
        p.error("supply --lives and --resume together")
    if args.resume:
        args.resume = args.resume.resolve(strict=True)
    builds = {}
    for role, pair, sha in (("R6", args.old, OLD), ("43", args.god, GOD),
                            ("44", args.lives, LIVES), ("candidate", args.candidate, None)):
        if not pair:
            continue
        exe, root = (Path(a).resolve(strict=True) for a in pair[:2])
        identity = [sha] if sha else pair[2:]
        if not re.fullmatch("[0-9a-f]{40}", identity[0]):
            p.error("expected a full lowercase commit SHA")
        builds[role] = Build(role, exe, root, *identity)
    args.out = args.out.resolve()
    try:
        args.out.mkdir(parents=True, exist_ok=False)
    except OSError as err:
        p.error(f"expected a new writable report directory: {err}")
    return Lab(builds, args).run()


if __name__ == "__main__":
    sys.exit(main())
