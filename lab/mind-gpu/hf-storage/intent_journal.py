"""One-shot, durable intents; the journal is not a lease or credential store."""
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import stat
import uuid

from artifact import Blocked, canonical, full, need


class IntentJournal:
    """Owner-only SQLite file on durable local storage shared by all workers.

    This class never silently initializes, replaces or clears a missing journal.
    An external authority must bind the stable ID, preserve its entire history and
    reject stale replicas. A coordinator with independent disks needs its own
    strongly consistent equivalent; copying this file between hosts is unsafe.
    """
    def __init__(self, path, journal_id):
        need(full(journal_id, "[0-9a-f]{32}"), "unknown_intent_journal")
        self.path, self.journal_id = Path(path).absolute(), journal_id

    @staticmethod
    def _check(path, directory):
        st = path.lstat()
        need((stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
             and st.st_uid == os.getuid() and not st.st_mode & 0o077, "untrusted_intent_journal")

    @classmethod
    def provision(cls, path):
        """One-time operator provisioning, never by stage/CLI or recovery."""
        path = Path(path).absolute()
        value = cls(path, uuid.uuid4().hex)
        try:
            cls._check(path.parent, True)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            os.close(fd)
            with value._connect(check_id=False) as db, db:
                db.execute("CREATE TABLE journal_identity (id TEXT NOT NULL)")
                db.execute("INSERT INTO journal_identity VALUES (?)", (value.journal_id,))
                db.execute("CREATE TABLE intents (repo TEXT, version TEXT, payload BLOB NOT NULL,"
                           "PRIMARY KEY(repo, version)) WITHOUT ROWID")
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except (OSError, sqlite3.Error):
            raise Blocked("intent_journal_provision_failed") from None
        return value

    @contextmanager
    def _connect(self, *, check_id=True):
        try:
            self._check(self.path.parent, True)
            self._check(self.path, False)
            db = sqlite3.connect(self.path.as_uri()+"?mode=rw", uri=True, timeout=5)
            try:
                need(db.execute("PRAGMA journal_mode").fetchone() == ("delete",), "journal_mode")
                # EXTRA adds the parent directory sync when deleting the rollback journal.
                db.execute("PRAGMA synchronous=EXTRA")
                need(db.execute("PRAGMA synchronous").fetchone() == (3,), "journal_sync")
                if check_id:
                    need(db.execute("SELECT id FROM journal_identity").fetchall() == [(self.journal_id,)],
                         "wrong_intent_journal")
                yield db
            finally:
                db.close()
        except (OSError, sqlite3.Error):
            raise Blocked("intent_journal_unavailable") from None

    def prior(self, intent):
        with self._connect() as db:
            return self._present(db, intent)

    @staticmethod
    def _present(db, intent):
        row = db.execute("SELECT payload FROM intents WHERE repo=? AND version=?",
                         (intent["repo"], intent["version"])).fetchone()
        if row is None:
            return False
        need(row[0] == canonical(intent), "intent_identity_conflict")
        return True

    def reserve(self, intent):
        """Return true exactly once, and only after the immutable marker is committed."""
        with self._connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self._present(db, intent):
                return False
            db.execute("INSERT INTO intents VALUES (?, ?, ?)",
                       (intent["repo"], intent["version"], canonical(intent)))
        return True
