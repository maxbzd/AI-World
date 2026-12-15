#!/usr/bin/env python3
"""An offline laboratory. No workspace edits, game settings, external APIs or user saves."""
import argparse
import csv
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ARMS = ("A", "B", "C")
EXAMPLES = ("pair", "friend", "refusal")
MEASURES = {
    "Приглашения на 100 миров": ("asks", "world"),
    "Принятые приглашения / попытки": ("yes", "asks"),
    "Отказы / попытки": ("no", "asks"),
    "Отказы / ответы без блокировок": ("no", "answered"),
    "Блокировки / попытки": ("blocked", "asks"),
    "Разные пары на 100 миров": ("pairs", "world"),
    "Хотя бы одна пара / миры": ("has_pair", "world"),
    "Одинаковый пол / разные пары": ("same", "pairs"),
    "Успели побывать в паре / все жители": ("ever", "cards"),
    "В паре на конец / живы": ("paired", "alive"),
    "Предложения брака на 100 миров": ("propose", "world"),
    "Брак / предложения": ("married", "propose"),
    "Отказ / предложения брака": ("marriage_no", "propose"),
    "Разрывы на 100 миров": ("splits", "world"),
}


def stage(tmp, patched):
    for item in ("Cargo.toml", "Cargo.lock", "lab/initiatives/weights.json",
                 "lab/study-v1.json", "lab/fixtures.json"):
        dst = tmp / item
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / item, dst)
    for item in ("core", "app", "server", "data/world", "data/initiative-needs",
                 "data/initiative-needs-atlas", "lab/idea_diversity"):
        shutil.copytree(ROOT / item, tmp / item,
                        ignore=shutil.ignore_patterns("target", "node_modules", "research", "*.db*"))
    examples = tmp / "core/examples"
    if patched:
        patch = str(HERE / "instrument.patch")
        for flags in (["--check"], []):
            subprocess.run(["git", "apply", *flags, patch], cwd=tmp, check=True)
        shutil.copyfile(HERE / "policy.rs", tmp / "core/src/lab48.rs")
        shutil.copyfile(HERE / "experiment.rs", examples / "lab48.rs")
        shutil.copyfile(HERE / "checks.rs", examples / "checks.rs")
    else:
        shutil.copyfile(HERE / "reference.rs", examples / "reference.rs")


def regress(tmp, cmd, flags, env, full):
    """Only compilation takes the optional shared compiler lock."""
    requested = {"aiworld_core", "engine", "studio_next", "personal"}
    result = subprocess.run(
        [*cmd, "test", *flags, "--no-run", "--message-format=json",
         "--lib", "--test", "personal", "--test", "studio_next", "--test", "engine"],
        cwd=tmp, env=env, text=True, encoding="utf-8", stdout=subprocess.PIPE)
    tests = {}
    for line in result.stdout.splitlines():
        msg = json.loads(line)
        if msg.get("reason") == "compiler-message" and msg["message"]["level"] == "error":
            print(msg["message"]["rendered"], file=sys.stderr)
        name = msg.get("target", {}).get("name")
        if (name in requested and msg.get("executable")
                and msg.get("profile", {}).get("test")):
            exe = Path(msg["executable"])
            tests[name] = Path(shutil.copy2(exe, tmp / exe.name))
    result.check_returncode()
    if set(tests) != requested:
        raise RuntimeError(f"test binaries: {sorted(tests)}")
    relevant = ["love_lives_form_break_and_are_counted_honestly",
                "rankings_dossiers_and_god_mode_work_and_replay",
                "a_real_person_can_be_added_and_is_protected",
                "same_district_name_does_not_allow_a_conversation_across_cities",
                "fork_continues_identically_unless_reseeded",
                "stop_and_resume_equals_one_long_run"]
    for name in ("aiworld_core", "personal", "studio_next", "engine"):
        args = [tests[name], "--test-threads", env.get("RUST_TEST_THREADS", "1")]
        if name == "engine" and not full:
            listed = subprocess.check_output([tests[name],"--list"], text=True, encoding="utf-8")
            if not all(test + ": test" in listed for test in relevant):
                raise RuntimeError("engine test names changed")
            args.extend(["--exact", *relevant])
        subprocess.run(args, check=True, cwd=tmp / "core", env=env)


def build(tmp, args, patched):
    name = "lab48" if patched else "reference"
    stage(tmp, patched)
    env = dict(os.environ, CARGO_BUILD_JOBS="1", CARGO_INCREMENTAL="0",
               CARGO_PROFILE_RELEASE_LTO="false", CARGO_PROFILE_RELEASE_DEBUG="0",
               CARGO_PROFILE_RELEASE_CODEGEN_UNITS="256")
    target = Path(env.get("CARGO_TARGET_DIR", tmp / "target")).resolve()
    env["CARGO_TARGET_DIR"] = str(target)
    cmd = ["cargo", "--config", "profile.release.package.aiworld-core.opt-level=0"]
    if args.build_lock:
        cmd = ["flock", args.build_lock, *cmd]
    flags = ["--locked", "--release", "-p", "aiworld-core"]
    if args.offline:
        flags.append("--offline")
    subprocess.run([*cmd, "build", *flags, "--example", name], check=True, cwd=tmp, env=env)
    # Copy out so a second compilation cannot replace the running executable.
    exe = name + (".exe" if os.name == "nt" else "")
    shutil.copy2(target / "release/examples" / exe, tmp / exe)
    if args.regression:
        regress(tmp, cmd, flags, env, args.full_engine)
    return tmp / exe


def plan(first, count):
    for i in range(count):
        for arm in ARMS:
            yield first + i, [16, 48][i % 2], [90, 180][i // 2 % 2], arm


def run(exe, jobs):
    tasks = list(jobs)
    data = "".join(f"{s} {n} {d} {a}\n" for s, n, d, a in tasks)
    rows = []
    with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8", cwd=exe.parent) as proc:
        proc.stdin.write(data)
        proc.stdin.close()
        for line in proc.stdout:
            r = json.loads(line)
            if tuple(r[k] for k in ("seed", "n", "days", "arm")) != tasks[len(rows)]:
                raise ValueError("unexpected row")
            rows.append(r)
            if len(rows) % 12 == 0:
                print(f"{len(rows)}/{len(tasks)}", file=sys.stderr, flush=True)
        if proc.wait() or len(rows) != len(tasks):
            raise RuntimeError("missing world; do not interpret a partial run")
    return rows



def parallel(exe, jobs, workers=1):
    items = list(jobs)
    if workers == 1:
        return run(exe, items)
    from concurrent.futures import ThreadPoolExecutor
    # Each process has its own in-memory worlds. Restore the frozen order.
    result = [None] * len(items)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run, exe, items[i::workers]) for i in range(workers)]
        for i, future in enumerate(futures):
            result[i::workers] = future.result()
    return result


def values(rows):
    r = {k: sum(x[k] for x in rows) for k in {v for pair in MEASURES.values() for v in pair}
         if k not in ("world", "answered")}
    r.update(world=len(rows), answered=r["yes"] + r["no"])
    return r


def ratio(t, num, den):
    return 100 * t[num] / t[den] if t[den] else None


def fmt(x, samples):
    if x is None:
        return "н/д"
    xs = sorted(s for s in samples if s is not None)
    if not xs:
        return f"{x:.2f} [н/д]"
    lo, hi = (xs[int(q * (len(xs) - 1))] for q in (0.025, 0.975))
    missing = f"; {len(xs)}/{len(samples)}" if len(xs) != len(samples) else ""
    return f"{x:.2f} [{lo:.2f}; {hi:.2f}{missing}]"


def summary(rows):
    by_arm = {a: [r for r in rows if r["arm"] == a] for a in ARMS}
    indices = range(104)
    if not rows or rows[0]["seed"] not in (480101,481101):
        raise ValueError("unknown cohort")
    expected = list(plan(rows[0]["seed"], 104))
    if [(r["seed"], r["n"], r["days"], r["arm"]) for r in rows] != expected:
        raise ValueError("incomplete or shifted study")
    for i in indices:
        if len({by_arm[a][i]["initial"] for a in ARMS}) != 1:
            raise ValueError("different rosters")
    totals = {a: values(v) for a, v in by_arm.items()}
    rng = random.Random(4800)
    reps = []
    for _ in range(2000):
        # Preserve strata, entire worlds (not independent pairs), paired across arms.
        take = [rng.choice(range(s, 104, 4)) for s in range(4) for _ in range(26)]
        reps.append({a: values([v[i] for i in take]) for a, v in by_arm.items()})
    out = [f"# №48 · 104 мира × 3 варианта · {rows[0]['seed']}–{rows[-1]['seed']}", "",
           "A — R6, B — взаимный выбор, C — B + «Только разнополые пары». "
           "Не демографическая оценка. Отношения в %, счётчики на 100 миров. "
           "В ячейках: числитель/знаменатель → оценка [95% интервал].",
           "", "Показатель | A | B | C", "---|---|---|---"]
    comparisons = ["", "Парные разности в п.п. или на 100 миров | B − A | C − B | C − A",
                   "---|---|---|---"]
    for name, (num, den) in MEASURES.items():
        cols = [name]
        diffs = [name]
        point = {a: ratio(r, num, den) for a, r in totals.items()}
        samples = {a: [ratio(draw[a], num, den) for draw in reps] for a in ARMS}
        for a, t in totals.items():
            cols.append(f"{t[num]}/{t[den]} → {fmt(point[a], samples[a])}")
        for x, y in (("B", "A"), ("C", "B"), ("C", "A")):
            def diff(x1, y1):
                return x1-y1 if x1 is not None and y1 is not None else None
            diffs.append(fmt(diff(point[x], point[y]), [diff(u,v) for u,v in zip(samples[x],samples[y])]))
        out.append(" | ".join(cols))
        comparisons.append(" | ".join(diffs))
    out += comparisons + ["", "Срезы | Приглашения | Отказы | Пары | В паре / живы",
                           "---|---:|---:|---:|---:"]
    for j in range(4):
        for a, group in by_arm.items():
            subset = group[j::4]
            t = values(subset)
            out.append(f"{a}: {subset[0]['n']} чел. × {subset[0]['days']} дней | {t['asks']} | "
                       f"{t['no']} | {t['pairs']} | {t['paired']}/{t['alive']}")
    out += ["", "Интервалы: 2 000 парных стратифицированных bootstrap-повторов миров с возвращением, "
            "Python random.Random(4800), нижние индексы эмпирических 2,5 и 97,5 перцентилей. "
            "Нулевой знаменатель даёт «н/д», такие повторы исключены с указанием числа оставшихся. "
            "Для редких явлений интервалы описательные. [0; 0] после нуля событий не гарантирует нулевой риск."]
    return "\n".join(out) + "\n"


def save(rows, out):
    md = summary(rows)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "worlds.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, [k for k in rows[0] if k not in EXAMPLES],
                           extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    (out / "results.md").write_text(md, encoding="utf-8")
    examples = {a: {k: next((dict(seed=r["seed"], n=r["n"], days=r["days"], **r[k])
                             for r in rows if r["arm"]==a and r[k]), None)
                    for k in EXAMPLES} for a in ("B","C")}
    (out / "examples.json").write_text(json.dumps(examples, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(md)


def main():
    p = argparse.ArgumentParser(description="Новые синтетические миры №48. Дружба без фильтра. Старые сохранения не используются.")
    p.add_argument("command", choices=["checks", "series", "new", "demo"])
    p.add_argument("--seed", type=int, default=480004)
    p.add_argument("--people", type=int, default=48)
    p.add_argument("--days", type=int, default=180)
    p.add_argument("--frequency", choices=["regular", "rare", "off"], default="regular",
                   help="Частота новых романов: обычная, реже или выключены")
    p.add_argument("--different-only", action="store_true",
                   help="Только разнополые пары (добровольно, только новые романы)")
    p.add_argument("--validation", action="store_true", help="Отдельная подтверждающая серия 481101–481204")
    p.add_argument("--workers", type=int, choices=range(1,5), default=1, help="Параллельные процессы для series, checks, demo")
    p.add_argument("--out", type=Path, default=Path("lab48-output"))
    p.add_argument("--offline", action="store_true", help="Cargo: использовать локальный кеш")
    p.add_argument("--regression", action="store_true", help="Также проверить core на обеих сборках в checks")
    p.add_argument("--full-engine", action="store_true", help="Вместе с --regression: вся группа engine вместо 6 профильных тестов")
    p.add_argument("--build-lock", help="file for util-linux flock on shared Linux builders")
    a = p.parse_args()
    if not (0 <= a.seed < 2**64 and 1 <= a.people <= 1000 and 1 <= a.days <= 3650):
        p.error("seed: u64, people: 1..1000, days: 1..3650")
    if a.validation and a.command != "series":
        p.error("--validation requires series")
    if a.command != "new" and (a.different_only or a.frequency != "regular"):
        p.error("частота и фильтр задаются только для new")
    if a.full_engine and not a.regression:
        p.error("--full-engine requires --regression")
    if a.regression and a.command != "checks":
        p.error("--regression requires checks")
    if a.command in ("series","demo") and a.out.exists():
        p.error("выберите новый каталог --out")
    with tempfile.TemporaryDirectory(prefix="lab48-") as folder:
        tmp = Path(folder)
        if a.command == "checks":
            raw = build(tmp/"base", a, False)
            reference = subprocess.check_output([raw], cwd=raw.parent, text=True).splitlines()
        exe = build(tmp/"trial",a,True)
        if a.command == "checks":
            subprocess.run([exe,"checks"],cwd=exe.parent,check=True)
            result = subprocess.check_output([exe,"legacy"],cwd=raw.parent,text=True).strip()
            rows = parallel(exe,plan(480001,8),a.workers)
            got = [f"{r['seed']} {r['digest']} {r['journal']}" for r in rows if r["arm"]=="A"]
            if result != reference[0] or got != reference:
                raise RuntimeError("legacy/replay mismatch")
            print("ok: unpatched R6 old save, 8/8 world and journal controls; 24 pilot runs")
        elif a.command == "new":
            arm = ("C" if a.different_only else "B") + ("" if a.frequency=="regular" else "-"+a.frequency)
            print("Частота новых романов:",a.frequency,"· Только разнополые пары:", "да" if a.different_only else "нет")
            print("Только новый мир. Дружба не ограничена, пары не назначаются.")
            print(json.dumps(run(exe,[(a.seed,a.people,a.days,arm)])[0], ensure_ascii=False, indent=2))
        elif a.command == "series":
            save(parallel(exe,plan(481101 if a.validation else 480101,104),a.workers),a.out)
        else:
            from viewer import render
            arms = ["A","B","C","B-rare","C-rare","B-off","C-off"]
            render(parallel(exe,[(a.seed,a.people,a.days,k) for k in arms],a.workers),a.out)


if __name__ == "__main__":
    main()
