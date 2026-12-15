"""Run the same external checks on R6 or a later standalone candidate."""
import argparse
from collections import Counter
from hashlib import file_digest, sha256
from importlib.metadata import version
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from desktop import check, launch, studio
from evidence import FAIL, SKIP, Record, exit_code, observe
from player import Player, local_editor
from trials import damaged, employment, first_hire, one_cent, pairs


def file_sha(path):
    with path.open("rb") as binary:
        return file_digest(binary, "sha256").hexdigest()


def package(args, record):
    if os.name != "nt" or not args.windows_package:
        record.missing("Windows", "requires clean Windows runner and --windows-package", SKIP)
        return
    # Only the existing preview smoke owns setup/reinstall/uninstall. Never
    # install on the user's PC or unpack a zip from an unverified URL.
    with record.step("Windows.package") as step:
        check(os.getenv("GITHUB_ACTIONS") == "true"
              and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
              and os.getenv("AIWORLD_PREVIEW") == "1"
              and os.getenv("GITHUB_SHA") == args.sha
              and os.getenv("AIWORLD_VERSION") == args.version,
              "requires disposable hosted Preview runner with matching SHA/version")
        project = args.root.parent
        check(args.root.name == "stage" and args.exe == args.root / "AIWorld.exe",
              "use Preview staging directory")
        for filename, expected in zip(("AIWorld-Setup.exe", "AIWorld-portable.zip"),
                                      args.windows_package, strict=True):
            actual = file_sha(project / "dist" / filename)
            check(actual == expected.lower(), f"digest mismatch: {filename}")
            step[filename] = actual
        subprocess.run([sys.executable, "scripts/integration/windows.py"],
                       check=True, cwd=project, timeout=1000)


def identify(app, args, record):
    with record.step("build") as row:
        st = app.call("/app/api/state")
        row.update({k: st[k] for k in ("os", "version", "commit", "preview")})
        row.update(binary_sha256=file_sha(args.exe),
                   platform=platform.platform(), python=platform.python_version())
        check(re.fullmatch("[0-9a-f]{40}", args.sha) and st["commit"] == args.sha,
              "embedded commit differs from expected SHA (compile with AIWORLD_COMMIT)")
        check(st["version"] == args.version, "unexpected version")
        if args.windows_package:
            check(st["preview"], "not a Windows Preview candidate")
        check(not st["n_worlds"], "non-empty data directory")
        menu = "menu" if (args.root / "menu").is_dir() else "app/ui"
        row["assets"] = {}
        # Before opening a world only menu resources can be read.
        for name in ("studio.js", "menu.js"):
            served = app.call("/menu/" + name, raw=True)
            check(served == (args.root / menu / name).read_bytes(), "menu from wrong build")
            row["assets"][name] = sha256(served).hexdigest()


def failure_shot(page, record, name):
    """A crashed renderer cannot take a screenshot. Keep the original failure."""
    try:
        if not page.is_closed():
            page.screenshot(path=record.out / name, quality=70, timeout=5000)
    except Exception as exc:
        record.results.setdefault("capture_errors", []).append(
            {"file": name, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        record.flush()


def play(args, record, path):
    try:
        from playwright.sync_api import sync_playwright, Error as BrowserError
    except ImportError:
        record.missing("UI", "Playwright not installed", SKIP)
        return
    with sync_playwright() as pw:
        options = {"args": ["--disable-dev-shm-usage"]}
        if args.chromium:
            options["executable_path"] = args.chromium
        elif os.name == "nt":
            options["channel"] = "msedge"
        try:
            browser = pw.chromium.launch(**options)
        except BrowserError as exc:
            record.missing("UI", str(exc)[:250], SKIP)
            return
        record.results.update(chromium=browser.version, playwright=version("playwright"))
        try:
            with launch(args.exe, args.root, path) as app:
                player = Player(browser, app, record)
                with local_editor(app) as seen:
                    source = player.create(args.seed)
                    player.age(seen)
                initial = player.start(args.seed, source)
                with record.step("served_assets") as step:
                    for name in ["app/ui/god.js", "app/pages/news.js", "app/ui/resident.js"]:
                        served = app.call("/" + name, raw=True)
                        check(served == (args.root / "viewer" / name).read_bytes(),
                              "viewer from wrong build")
                        step[name] = sha256(served).hexdigest()
                player.main_editor(source)
                player.page.close()
                app.close()
                edited = app.clone(source)
                player = Player(browser, app, record)
                player.reopen(edited)
                salary_result = player.salary(edited, initial)
                player.change_job(edited)
                state = player.advance(edited)
                player.news(edited)
                player.page.close()
                app.close()
            with launch(args.exe, args.root, path) as app:
                player = Player(browser, app, record)
                with record.step("UI.restart"):
                    player.reopen(edited)
                    check(observe(app, edited) == state, "lost progress on actual restart")
                    player.shot("21-restart")
                    player.page.close()
                    app.close()
                with record.step("UI.return_original"):
                    player = Player(browser, app, record)
                    player.reopen(source)
                    check(observe(app, source) == initial, "source modified by editing a copy")
                    player.dossier()
                    check("46 лет" in player.el(".rh-main").inner_text(), "late age not saved")
                    player.shot("22-original")
                    player.page.close()
                    app.close()
                for label in ["repeat", "delayed", "zero", "lost_reply"]:
                    try:
                        with record.step("new_copy." + label):
                            k = app.clone(source)
                            player = Player(browser, app, record)
                            player.reopen(k)
                        if label == "repeat":
                            player.repeat(k, salary_result)
                        else:
                            getattr(player, label)(k)
                    except Exception:
                        # Every failed step is already red. Try the other fresh copies.
                        failure_shot(player.page, record, f"failure-{label}.jpg")
                    finally:
                        player.page.close()
                        app.close()
                with record.step("UI.unchanged"):
                    app.open(source)
                    check(observe(app, source) == initial, "source changed by fault tests")
                    app.close()
                with record.step("UI.build_hiring_fixture"):
                    original, _, hero = first_hire(app, args.seed)
                if hero is None:
                    record.missing("UI.salary_employee", "no employee after 28 days", SKIP)
                else:
                    copy = app.clone(original)
                    player = Player(browser, app, record)
                    player.reopen(copy)
                    player.employee(copy, hero)
                    player.page.close()
                    app.close()
        except Exception:
            if "player" in locals():
                failure_shot(player.page, record, "failure.jpg")
            raise
        finally:
            browser.close()


def suite(args, record, tmp):
    with launch(args.exe, args.root, tmp / "identity") as app:
        identify(app, args, record)

    def isolated(label, test):
        try:
            test()
        except Exception as exc:
            # The phase itself may fail between two measured steps.
            record.results["steps"].append(dict(name=label, status=FAIL,
                                                 error=f"{type(exc).__name__}: {str(exc)[:350]}"))
            print(label, str(exc)[:350], file=sys.stderr, flush=True)
            record.flush()

    def run_case(label, test):
        def case():
            with launch(args.exe, args.root, tmp / label) as app:
                test(app)
        isolated(label, case)

    def corruption(app):
        with record.step("damaged_copy"):
            source = studio(app, args.seed)
            original = observe(app, source)
            app.close()
            damaged(app, record, source)
        with record.step("one_cent") as fault:
            fault.update(one_cent(app, source, original))

    isolated("Windows.interrupted", lambda: package(args, record))
    if args.scope != "api":
        isolated("UI.interrupted", lambda: play(args, record, tmp / "ui"))
    else:
        record.missing("UI", "--scope api", SKIP)
    if args.scope != "ui":
        run_case("damaged", corruption)
        run_case("employment", lambda app: employment(app, record, args.seed))
        for seed in [args.seed, *args.holdout]:
            run_case(f"pairs-{seed}", lambda app: pairs(app, seed, record))
    else:
        record.missing("API matrix", "--scope ui", SKIP)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True, help="standalone AIWorld executable")
    parser.add_argument("--root", type=Path, required=True, help="its own assets or source tree")
    parser.add_argument("--sha", required=True, help="expected embedded commit, 40 hex characters")
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", type=Path, required=True, help="new report directory")
    parser.add_argument("--chromium", default=os.environ.get("CHROMIUM"))
    parser.add_argument("--windows-package", nargs=2, metavar=("SETUP_SHA256", "ZIP_SHA256"),
                        help="also run install/reinstall/portable/export/uninstall on a fresh "
                             "GitHub-hosted Windows runner only (trusted build hashes required)")
    parser.add_argument("--seed", type=int, default=6001)
    parser.add_argument("--holdout", type=int, nargs="+", default=[6011, 6012, 6013])
    parser.add_argument("--scope", choices=["all", "api", "ui"], default="all")
    args = parser.parse_args()
    args.exe, args.root, args.out = (p.resolve() for p in (args.exe, args.root, args.out))
    if not args.exe.is_file() or not args.root.is_dir() or args.out.exists():
        parser.error("supply an existing exe and root, and a NEW report directory")
    if len(args.holdout) < 3:
        parser.error("use at least three held-out worlds")
    if any(s < 1 or s > 2**53 - 1 for s in (args.seed, *args.holdout)):
        parser.error("seed must be a positive safe integer")
    if len({args.seed, *args.holdout}) != 1 + len(args.holdout):
        parser.error("duplicate worlds in holdout")
    args.out.mkdir(parents=True)
    record = Record(args.out)
    record.results.update(scope=args.scope, seed=args.seed, holdout=args.holdout,
                          expected_sha=args.sha, expected_version=args.version)
    start = perf_counter()
    try:
        with TemporaryDirectory(prefix="aiworld60-") as folder:
            suite(args, record, Path(folder).resolve())
    except Exception as error:
        record.results["steps"].append(dict(name="suite", status=FAIL, error=str(error)[:350]))
    finally:
        summary = Counter(step["status"] for step in record.results["steps"])
        record.results["seconds"] = round(perf_counter() - start, 2)
        record.results["summary"] = dict(summary)
        record.flush()
        print(dict(summary), record.out)
    return exit_code(summary)


if __name__ == "__main__":
    sys.exit(main())
