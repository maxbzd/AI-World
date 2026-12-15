"""AI World · Desktop R3. Запускайте из корня полного клона игры."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
R22 = HERE / "integration/desktop-r22"
GOD = HERE / "god/pause"
PREVIEW = HERE / "integration/preview"
R3 = HERE / "integration/desktop-r3"
LAYERS = {
    "pregame/AIWorld-Foyer.patch": "a4f4942fb4bcbb82b8a4f819f71acf4bd9c7996ca2c507a083c646323402c011",
    "motion/AIWorld-First-Orbit.patch": "453a1783173c593b71d7f8371810cdf5542e0f99d1dabe814fd8a7da6a4c7144",
    "game/AIWorld-R3-Game.patch": "d7abc28a54c8d3d85806395b9faa0c581f5483a2c49ffd5d3dddc2dc2ec9db63",
    "city/AIWorld-R3-City.patch": "1182881be5b27ae6b0b7dfb44ed959b30cfbb6d0c19320c3fe0827896094a204",
}
R3_SUM = "2538df296512896dc81a84712ac63b6a905acaed3e3863383dfd8477479e9f61"


def pinned(path, sha):
    try:
        data = path.read_bytes()
    except OSError as error:
        raise SystemExit(f"Не удалось открыть {path}. Проверьте, что скачали весь комплект: {error}") from None
    if os.name == "nt":
        data = data.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != sha:
        raise SystemExit(f"Изменился файл: {path}. Нужен исходный комплект.")
    return data


def destination(rel, staged):
    if staged and rel.startswith("app/ui/"):
        return "menu/" + rel[7:]
    return rel


def verify(directory, manifest, staged):
    for line in manifest.decode().splitlines():
        sha, rel = line.split()
        path = directory / destination(rel, staged)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise SystemExit(f"Файл отсутствует или не совпала контрольная сумма: {path}")


def install_r3(run, git, env, patches, manifest):
    """Apply all layers to the new sources, then mirror verified UI assets only."""
    source, game = run / "source", run / "game"
    expected = {line.split()[1] for line in manifest.decode().splitlines()}
    combined = b"\n".join(patches)

    def apply(*flags):
        return subprocess.run(git + [*flags, "-"], cwd=source, env=env,
                              input=combined, stdout=subprocess.PIPE, check=True).stdout

    paths = [row.split("\t", 2)[2] for row in apply("--numstat", "-z").decode().split("\0") if row]
    if not paths or len(set(paths)) != len(paths):
        raise SystemExit("Нет правок интерфейса или слои меняют один и тот же файл.")
    for rel in paths:
        if (rel not in expected or ".." in rel or
                not re.fullmatch(r"(?:app/ui/|viewer/)[A-Za-z0-9_./-]+\.(?:js|css|html|svg)", rel)):
            raise SystemExit(f"Неожиданный путь в изменениях интерфейса: {rel}")
        for folder, staged in ((source, False), (game, True)):
            path = folder / destination(rel, staged)
            if path.resolve() != path or (path.exists() and not path.is_file()):
                raise SystemExit(f"Нужна обычная копия файла: {path}")
    apply("--check")
    apply()
    verify(source, manifest, False)
    for rel in paths:
        dest = game / destination(rel, True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / rel, dest)
    verify(game, manifest, True)
    print(f"Desktop R3: сверено файлов: {len(expected)}. Исходники и игра совпадают.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-only", action="store_true", help="Не открывать игру после сборки")
    parser.add_argument("--r22", action="store_true", help="Собрать прежнюю R2.2 с паузой вместо R3")
    args = parser.parse_args()
    windows = os.name == "nt"
    if windows:
        launcher = R22 / "windows/play.py"
        pinned(launcher, "3c8ad5107bb9dba517ffdec35f09cddd520d0dcb2065bd44473b63294a3dda57")
        command, prefix = [sys.executable, launcher], "AW22-"
    elif sys.platform == "linux":
        launcher = R22 / "play.sh"
        pinned(launcher, "e38453761fde44d1b001804611e3ac9963e7fcd415735cd37624610af3670ffe")
        command, prefix = ["bash", launcher], "AIWorld-R2.2."
    else:
        raise SystemExit("Поддерживаются Linux и пробная сборка на Windows.")
    patch = pinned(GOD / "AIWorld-God-Pause.patch", "ced2185d0ca0aa55c6fd4bdcd47486b5b9e588f032a3929425841b1c5ee0e1f6")
    before = pinned(R22 / "SHA256SUMS.txt", "cf02e9a2b96259537df0b5815049596154de4aba592ac06fdfb2a1298207ee53")
    after = pinned(PREVIEW / "SHA256SUMS.txt", "f9e43a2ddacbf0dda6bd4b8a2e34f3acd017f823f070e0402ec68bc9c8c8dc11")
    if not args.r22:
        manifest = pinned(R3 / "SHA256SUMS.txt", R3_SUM)
        patches = [pinned(R3 / name, sha) for name, sha in LAYERS.items()]

    version = "R2.2 с паузой" if args.r22 else "R3"
    print(f"Собираем Desktop {version} в новой папке…", flush=True)
    home = Path.home().resolve()
    existing = set(home.glob(prefix + "*"))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    # Both pinned launchers print the unique new directory before doing any staging.
    result = subprocess.run(command + ["--build-only"], env=env, stdout=subprocess.PIPE)
    output = result.stdout.decode("utf-8", errors="replace")
    if result.returncode:
        print(output, file=sys.stderr)
        raise SystemExit(result.returncode)
    label = "Новая копия: "
    paths = [Path(line[len(label):]) for line in output.splitlines() if line.startswith(label)]
    if len(paths) != 1:
        raise SystemExit("Нет однозначного пути к новой сборке.")
    run = paths[0].resolve()
    if run.parent != home or run in existing or not run.name.startswith(prefix) or paths[0].is_symlink():
        raise SystemExit("Ожидалась новая изолированная копия.")
    game = run / "game"
    for key in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        env.pop(key, None)
    env["GIT_CEILING_DIRECTORIES"] = str(run)
    git = ["git", "-c", "core.autocrlf=false", "apply", "--whitespace=error-all"]
    # These two viewer files have identical relative paths in source/ and game/.
    copies = [(run / "source", False), (game, True)]
    for folder, staged in copies:
        verify(folder, before, staged)
        subprocess.run(git + ["--check", "-"], input=patch, cwd=folder, env=env, check=True)
    for folder, staged in copies:
        subprocess.run(git + ["-"], input=patch, cwd=folder, env=env, check=True)
        verify(folder, after, staged)
    if args.r22:
        print("Пауза добавлена. Совпали 51/51 файлов в исходниках и игре.", flush=True)
    else:
        install_r3(run, git, env, patches, manifest)
        new_name = ("AW3-" if windows else "AIWorld-R3.") + run.name[len(prefix):]
        new_run = run.with_name(new_name)
        if os.path.lexists(new_run):
            raise SystemExit(f"Папка уже занята: {new_run}. Новая копия осталась в {run}.")
        run.rename(new_run)
        run, game = new_run, new_run / "game"
    print(f"Новая копия: {run}", flush=True)
    restart = str(run / "start.cmd") if windows else "bash " + shlex.quote(str(run / "start.sh"))
    print(f"Повторный запуск: {restart}", flush=True)
    if not args.build_only:
        if windows:
            env["AIWORLD_HOME"] = str(game)
            subprocess.Popen([game / "AIWorld.exe", "--data", game / "UserData", "--port", "0"],
                             cwd=game, env=env)
        else:
            os.execlp("bash", "bash", str(run / "start.sh"))


if __name__ == "__main__":
    main()
