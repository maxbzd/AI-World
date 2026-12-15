"""Can the unchanged Desktop read and continue a >1,000-person lab save?
Only constructs fixtures in its own temporary directory; never imports a user's file.
"""
from argparse import ArgumentParser
from contextlib import redirect_stdout
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import time

from desktop import check, elapsed, session
from measure import MIB, audit, available, db_size, emit, guard, launch, trial


def test(folder, exe, seed=53153):
    binary = folder / "a"
    # Same horizon and simulation as the control. The short fixture is
    # deliberately about the loader, not another month-speed estimate.
    pilot = trial(binary, folder, 1000, seed, 2)
    guard([pilot])
    ram = available()
    disk = shutil.disk_usage(folder).free // MIB
    check(ram >= 1024 and disk >= 640, "insufficient headroom for the envelope test")
    with TemporaryDirectory(dir=folder) as tmp:
        root = Path(tmp).resolve()
        ref = root / "control.db"
        control = launch(binary, ref, 3000, seed, 2)
        expected = audit(ref)
        data = root / "data"
        folder = data / "worlds" / "scale53"
        folder.mkdir(parents=True)
        db = folder / "world.db"
        # Hand-built *envelope*, real events and world. No deployment of
        # the relaxed validator in the stock app. Use its standard pack.
        first = launch(binary, db, 3000, seed, 1)[-1]["state"]
        check(first == control[1]["state"], "fixture drift")
        meta = dict(id="scale53", name="Scale 53", seed=seed, created=1, residents=3000)
        (folder / "meta.json").write_text(json.dumps(meta))
        stats = []
        for i in (1, 2):
            check(db_size(db) + db_size(ref) <= 512 * MIB, "disk budget")
            with session(exe, data) as (call, _):
                listing = call("/app/api/worlds")
                check(listing["max_founders"] == 1000 and listing["worlds"][0]["residents"] == 3000,
                      "unexpected save/creation limits")
                call("/app/api/worlds", dict(studio=True, residents=3000), reject=b"1000")
                start = time.perf_counter_ns()
                call("/app/api/worlds/scale53/open", {})
                world = call("/api/world")
                opened = elapsed(start)
                check(len(world["residents"]) == 3000 and world["now_minutes"] == i * 1440,
                      "truncated world")
                check(world["digest"] == control[i]["state"]["world"], "wrong snapshot")
                check(call("/api/resident/3000")["id"] == 3000, "missing final dossier")
                if i == 1:
                    timer = time.perf_counter_ns()
                    call("/api/run", {"days": 1})
                    step_us = elapsed(timer)
                    check(call("/api/world")["digest"] == control[2]["state"]["world"], "step drift")
                stats.append(dict(day=i, open_snapshot_us=opened, peak_kib=call.peak_rss()))
            check(audit(db) == expected, "journal differs from uninterrupted control")
        return dict(seed=seed, desktop=exe.name, n=3000, starter_limit=1000, ram_mib=ram,
                    disk_mib=disk, checks=stats, step_us=step_us, step_digest=world["digest"],
                    journal=expected["events"], events=control[2]["state"]["events"],
                    bytes=db_size(db), pilot_peak_kib=pilot["live_kib"], pilot_bytes=pilot["peak_bytes"])


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("desktop", type=Path)
    a = p.parse_args()
    # Preserve all progress and guard diagnostics on failure.
    import sys
    with redirect_stdout(sys.stderr):
        result = test(a.folder.resolve(), a.desktop.resolve(strict=True))
    emit(**result)
