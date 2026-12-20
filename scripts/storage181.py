#!/usr/bin/env python3
"""Private R6 owner backup/restore. No unpack-all, original writes or replace."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile

FORMAT = "aiworld.private-save/1"
DB_NAME = "world.db"
MANIFEST = "manifest.json"
BUFFER = 256 * 1024
INDEXES = {
    "events_subject": "CREATE INDEX events_subject ON events(subject, seq)",
    "events_kind": "CREATE INDEX events_kind ON events(kind, seq)",
}

def require(ok, why):
    if not ok:
        raise ValueError(why)

def hashfile(f):
    h = hashlib.sha256()
    for part in iter(lambda: f.read(BUFFER), b""):
        h.update(part)
    return h.hexdigest()

def filehash(p):
    with p.open("rb") as f:
        return hashfile(f)

def syncdir(p):
    if os.name == "posix":
        fd = os.open(p, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

def publish(src, dest):
    # link() is atomic and refuses an existing destination, even on a race.
    # Staging is in dest.parent, so a supported filesystem never crosses devices.
    os.chmod(src, 0o600)
    with src.open("rb") as f:
        os.fsync(f.fileno())
    os.link(src, dest)
    syncdir(dest.parent)

def read_con(p):
    c = sqlite3.connect(p.absolute().as_uri() + "?mode=ro", uri=True, timeout=3)
    c.execute("PRAGMA trusted_schema=OFF")
    c.execute("PRAGMA query_only=ON")
    return c

def inspect(db, checker, pack):
    # The strict engine opens only a privately staged copy. A report via the
    # historical permissive Sim::open is *not* an acceptance check.
    with contextlib.closing(read_con(db)) as c:
        require(c.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite integrity")
    result = subprocess.run([str(checker), "--db", str(db), "--pack", str(pack)],
                            check=True, stdout=subprocess.PIPE, text=True, timeout=600)
    info = json.loads(result.stdout)
    require(info["events"] > 0 and "world_digest" in info and info["history"] is None, "incomplete replay")
    return info

def recover_indexes(db):
    # Only two engine-generated historical indexes are derived. Do not invent
    # extension tables, clocks, rights, receipt keys or model answers.
    with contextlib.closing(sqlite3.connect(db)) as c:
        c.execute("PRAGMA trusted_schema=OFF")
        with c:
            for name, sql in INDEXES.items():
                row = c.execute("SELECT type,tbl_name FROM sqlite_schema WHERE name=?", (name,)).fetchone()
                if row is None:
                    c.execute(sql)
                else:
                    require(row == ("index", "events"), "unexpected index type")
                    table = c.execute("PRAGMA index_list(events)").fetchall()
                    rec = next(x for x in table if x[1] == name)
                    cols = [x[2] for x in c.execute(f"PRAGMA index_info({name})")]
                    expect = ["subject" if name == "events_subject" else "kind", "seq"]
                    require(not rec[2] and not rec[4] and cols == expect, "unexpected R6 index definition")
        # Always fold staged WAL into this standalone DB before linking it.
        require(c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0, "checkpoint busy")

def copy_db(source, db, cap):
    deadline = time.monotonic() + 120
    def progress(status, remaining, total):
        require(total * page <= cap, "snapshot exceeds byte budget")
        require(time.monotonic() < deadline, "source remained busy")
    with contextlib.closing(read_con(source)) as src, contextlib.closing(sqlite3.connect(db)) as dst:
        page = src.execute("PRAGMA page_size").fetchone()[0]
        require(src.execute("PRAGMA page_count").fetchone()[0] * page <= cap, "snapshot exceeds byte budget")
        src.backup(dst, pages=64, progress=progress, sleep=.05)

def validate_dest(p, is_db):
    require(p.parent.is_dir(), "destination parent must exist")
    require(not os.path.lexists(p), "destination exists")
    if is_db:
        require(not any(os.path.lexists(str(p) + s) for s in ("-wal", "-shm", "-journal")),
                "destination has SQLite sidecars")

def create(source, out, checker, pack, cap):
    validate_dest(out, False)
    with tempfile.TemporaryDirectory(prefix=".storage181-", dir=out.parent) as tmp:
        root = Path(tmp)
        db = root / DB_NAME
        copy_db(source, db, cap)
        info = inspect(db, checker, pack)
        manifest = {"format": FORMAT, "bytes": db.stat().st_size,
                    "sha256": filehash(db), "replay": info}
        stage = root / "archive"
        with zipfile.ZipFile(stage, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            z.write(db, DB_NAME)
            z.writestr(MANIFEST, json.dumps(manifest, sort_keys=True))
        # Test the actual compressed archive against its manifest before publication.
        with stage.open("rb") as f, zipfile.ZipFile(f) as z, z.open(DB_NAME) as data:
            require(hashfile(data) == manifest["sha256"], "archive readback failed")
            require(json.loads(z.read(MANIFEST)) == manifest, "manifest readback failed")
        digest = filehash(stage)
        # A readable ZIP is not yet a usable backup: exercise the real restore,
        # including index recovery and strict replay, before publication.
        proof = restore(stage, digest, root / "proof.db", checker, pack, cap)
        require(proof["replay"] == info, "archive did not restore")
        publish(stage, out)
        return {"archive_sha256": digest, "world_bytes": manifest["bytes"],
                "archive_bytes": out.stat().st_size, "replay": info}

def restore(source, pin, out, checker, pack, cap):
    validate_dest(out, True)
    require(len(pin) == 64 and all(i in "0123456789abcdef" for i in pin), "expected lowercase SHA-256")
    with tempfile.TemporaryDirectory(prefix=".storage181-", dir=out.parent) as tmp:
        root = Path(tmp)
        archive = root / "incoming"
        # Private, immutable-for-this-operation bytes. Do not verify one open
        # file then extract a separately reopened or concurrently edited path.
        with source.open("rb") as src, archive.open("xb") as dst:
            left = cap + cap // 100 + 65536
            while chunk := src.read(BUFFER):
                left -= len(chunk)
                require(left >= 0, "archive exceeds byte budget")
                dst.write(chunk)
        require(filehash(archive) == pin, "archive SHA-256 mismatch")
        db = root / DB_NAME
        with zipfile.ZipFile(archive) as z:
            require(sorted(z.namelist()) == sorted([DB_NAME, MANIFEST]), "unexpected or duplicate archive member")
            require(z.getinfo(MANIFEST).file_size <= 8192, "oversize manifest")
            manifest = json.loads(z.read(MANIFEST))
            require(manifest["format"] == FORMAT, "unsupported archive version")
            size = z.getinfo(DB_NAME).file_size
            require(type(manifest["bytes"]) is int and 0 < size == manifest["bytes"] <= cap, "wrong database size")
            with z.open(DB_NAME) as src, db.open("xb") as dst:
                shutil.copyfileobj(src, dst, BUFFER)
            require(db.stat().st_size == size and filehash(db) == manifest["sha256"], "database SHA-256 mismatch")
        recover_indexes(db)
        info = inspect(db, checker, pack)
        require(info == manifest["replay"], "world replay differs")
        validate_dest(out, True)
        publish(db, out)
        return {"archive_sha256": pin, "restored_sha256": filehash(db), "replay": info}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for op in ("create", "restore"):
        s = sub.add_parser(op)
        s.add_argument("source", type=Path)
        s.add_argument("destination", type=Path)
        s.add_argument("--checker", type=Path, required=True)
        s.add_argument("--pack", type=Path, required=True)
        s.add_argument("--max-bytes", type=int, default=1024**3)
        if op == "restore":
            s.add_argument("--sha256", required=True)
    a = p.parse_args()
    require(a.max_bytes > 0, "invalid limit")
    checker = a.checker.resolve(strict=True)
    result = (create(a.source, a.destination, checker, a.pack, a.max_bytes) if a.cmd == "create"
              else restore(a.source, a.sha256, a.destination, checker, a.pack, a.max_bytes))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        print(f"storage181: {exc}", file=sys.stderr)
        sys.exit(1)
