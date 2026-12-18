"""Linux regression for knowledgecheck's real CLI, using only disposable R6 worlds."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(reader, path):
    return subprocess.run([reader, path], capture_output=True, timeout=20)


def check_public(run):
    assert run.returncode == 0 and not run.stderr, run.stderr
    data = json.loads(run.stdout)
    assert "personal" not in data
    assert [post["target"]["id"] for post in data["posts"]] == [1, 2]
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reader", type=Path, help="built knowledgecheck binary")
    parser.add_argument("native_fixture", type=Path, help="built knowledge_native115 example")
    args = parser.parse_args()
    if os.name != "posix" or os.geteuid() == 0 or not __debug__:
        parser.error("Use local POSIX permissions as a non-root user with asserts enabled.")
    reader, native = args.reader.resolve(), args.native_fixture.resolve()
    report = {}
    with tempfile.TemporaryDirectory(prefix="knowledge115-sqlite-") as tmp:
        root = Path(tmp)
        fixture = root / "native.db"
        subprocess.run([native, fixture], check=True, timeout=20)
        # Checkpoint only this generated, disposable fixture before taking any copy.
        with closing(sqlite3.connect(fixture)) as writer:
            assert writer.execute("PRAGMA journal_mode").fetchone() == ("wal",)
            assert writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
        fixture_wal = Path(f"{fixture}-wal")
        assert not fixture_wal.exists() or fixture_wal.stat().st_size == 0
        frozen = digest(fixture)

        for mode in (0o755, 0o555):
            folder = root / f"mode-{mode:o}"
            folder.mkdir()
            db = folder / "frozen.db"
            shutil.copyfile(fixture, db)
            db.chmod(0o444)
            folder.chmod(mode)
            try:
                run = export(reader, db)
                stderr = run.stderr.decode("utf-8").strip()
                entries = {p.name for p in folder.iterdir()}
                sidecars = sorted(entries - {db.name})
                assert frozen == digest(db)
                if mode == 0o755:
                    check_public(run)
                    assert sidecars == ["frozen.db-shm", "frozen.db-wal"]
                else:
                    assert run.returncode == 1 and not run.stdout, run
                    assert "WAL/SHM" in stderr and "каталоге, доступном для записи" in stderr, stderr
                    assert "Не удаляйте действующий WAL" in stderr and str(db) not in stderr, stderr
                    assert not sidecars
                report[f"dir_{mode:o}_file_444"] = {
                    "exit": run.returncode, "stdout_bytes": len(run.stdout),
                    "stderr": stderr, "main_unchanged": True, "sidecars": sidecars,
                }
            finally:
                folder.chmod(0o755)

        absent = export(reader, root / "missing.db")
        assert absent.returncode == 1 and not absent.stdout
        assert "Проверьте путь и доступ на чтение файла" in absent.stderr.decode("utf-8")
        assert not (root / "missing.db").exists()
        report["missing"] = {"exit": absent.returncode, "created_db": False}

        db = root / "committed-wal.db"
        shutil.copyfile(fixture, db)
        initial = check_public(export(reader, db))
        wal = Path(f"{db}-wal")
        with closing(sqlite3.connect(db)) as writer:
            writer.execute("PRAGMA wal_autocheckpoint=0")
            assert writer.execute("SELECT value FROM meta WHERE key='studio'").fetchone() != ("pending",)
            writer.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('studio','pending')")
            writer.commit()
            assert digest(db) == frozen and wal.stat().st_size > 32
            wal_before = digest(wal)
            pending = export(reader, db)
            assert pending.returncode == 1 and not pending.stdout
            assert "проверить мир, права или версию" in pending.stderr.decode("utf-8"), pending.stderr
            assert digest(wal) == wal_before and digest(db) == frozen

            writer.execute("DELETE FROM meta WHERE key='studio'")
            writer.commit()
            assert digest(db) == frozen
            wal_before = digest(wal)
            restored = check_public(export(reader, db))
            assert (initial["revision"], initial["now"]) == (restored["revision"], restored["now"])
            assert digest(wal) == wal_before and digest(db) == frozen
            report["committed_wal"] = {
                "pending_exit": pending.returncode, "pending_stdout_bytes": len(pending.stdout),
                "restored_post_count": len(restored["posts"]), "main_unchanged": True,
                "wal_unchanged_by_exporter": True,
            }
        assert digest(fixture) == frozen
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
