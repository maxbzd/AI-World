"""Desktop R2.2 + pause. Use only from a trusted full checkout, not an existing game."""
import argparse
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys

HERE = Path(__file__).resolve().parent
R22 = HERE / "integration/desktop-r22"
GOD = HERE / "god/pause"
PREVIEW = HERE / "integration/preview"


def pinned(path, sha):
    data = path.read_bytes()
    if os.name == "nt":
        data = data.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != sha:
        raise SystemExit(f"Изменился файл: {path}. Нужен исходный комплект.")
    return data


def verify(directory, manifest, staged):
    for line in manifest.decode().splitlines():
        sha, rel = line.split()
        if staged and rel.startswith("app/ui/"):
            rel = "menu/" + rel[7:]
        if hashlib.sha256((directory / rel).read_bytes()).hexdigest() != sha:
            raise SystemExit(f"Не совпала контрольная сумма: {directory / rel}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-only", action="store_true", help="Не открывать игру после сборки")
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

    print("Собираем Desktop R2.2 в новой папке…", flush=True)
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
    print(f"Новая копия: {run}", flush=True)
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
    print("Пауза добавлена. Совпали 51/51 файлов в исходниках и игре.", flush=True)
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
