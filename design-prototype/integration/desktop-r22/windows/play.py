"""Prepare the signed-off R2.2 sources, then build locally on Windows. Python 3.12+."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

REV = "baf7050efa3c7a346de0c929912dfc392110dcfe"
KIT = Path(__file__).resolve().parents[1]
PIN = {
    "desktop-r2/AIWorld-Desktop-R2.patch": "b7f20b0c9e01a5d0dff27311d77fdf6a56a29d06aa4126420f9c6541ac6a55d4",
    "desktop-r2/SHA256SUMS.txt": "41b8a47f4101da09a2448f8aa3dbfc7395a4dc0d2c569937256a2ea59d1c8192",
    "desktop-r21/AIWorld-Desktop-R2.1-addon.patch": "760d91048bbd096f53c5a7cc00736cb8c3e0f5502324266c8b97078380b5b480",
    "desktop-r21/BEFORE-R2.txt": "4a8445baaac5b4d38fb7fb6a160de2e9533071b4696d87061c2b4d65c4ca9017",
    "desktop-r22/BEFORE-R21.txt": "41c33878544764c2cfaea58a34159656bdb28d83aebdf3137ee345363227f404",
    "desktop-r22/AIWorld-Desktop-R2.2-addon.patch": "1091f538d4daaa16e4e56049408bd2922f6d7c2a7932d65bb3ead31ac28573ba",
    "desktop-r22/SHA256SUMS.txt": "cf02e9a2b96259537df0b5815049596154de4aba592ac06fdfb2a1298207ee53",
}


def read_pinned(rel):
    body = (KIT.parent / rel).read_bytes()
    # Git for Windows may have converted line endings in the working tree.
    for data in (body, body.replace(b"\r\n", b"\n")):
        if hashlib.sha256(data).hexdigest() == PIN[rel]:
            return data
    raise SystemExit(f"Не совпала SHA-256: {rel}. Возьмите комплект без правок.")


def verify(root, raw, staged=False):
    rows = raw.decode().splitlines()
    for row in rows:
        sha, path = row.split()
        if staged and path.startswith("app/ui/"):
            path = "menu/" + path[7:]
        if hashlib.sha256((root / path).read_bytes()).hexdigest() != sha:
            raise SystemExit(f"Не совпала SHA-256: {path}. Установка остановлена.")
    print(f"Сверено файлов: {len(rows)}.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--prepare-only", action="store_true", help="Only extract, patch and verify")
    mode.add_argument("--build-only", action="store_true", help="Build without opening the app")
    args = cli.parse_args()
    if sys.version_info < (3, 12):
        raise SystemExit("Нужен Python 3.12 или новее.")
    if not args.prepare_only and os.name != "nt":
        raise SystemExit("Для Linux используйте play.sh. Здесь доступен только --prepare-only.")
    for command in (("git",) if args.prepare_only else ("git", "cargo", "rustc")):
        if not shutil.which(command):
            raise SystemExit(f"Не найдена команда: {command}")
    if subprocess.run(["git", "cat-file", "-e", REV + "^{commit}"], stderr=subprocess.DEVNULL).returncode:
        raise SystemExit("Запустите из корня полного клона AI-World. Не найден исходный коммит baf7050.")
    inputs = {key: read_pinned(key) for key in PIN}
    run = Path(tempfile.mkdtemp(prefix="AW22-", dir=Path.home()))
    source = run / "source"
    source.mkdir()
    print(f"Новая копия: {run}", flush=True)
    archive = ["git", "-c", "core.autocrlf=false", "archive", "--format=tar", REV]
    with subprocess.Popen(archive, stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            for item in tar:
                if not (item.isdir() or item.isfile()):
                    raise SystemExit("Неожиданный тип файла в исходниках.")
                tar.extract(item, source, filter="data")
        proc.stdout.close()
        if proc.wait():
            raise SystemExit("Не удалось извлечь исходники.")
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        env.pop(key, None)
    env["GIT_CEILING_DIRECTORIES"] = str(run)

    def apply(patch, option):
        git = ["git", "-c", "core.autocrlf=false", "apply", "--whitespace=" + option]
        for flags in (["--check"], []):
            subprocess.run(git + flags + ["-"], cwd=source, env=env, input=inputs[patch], check=True)

    apply("desktop-r2/AIWorld-Desktop-R2.patch", "nowarn")
    verify(source, inputs["desktop-r2/SHA256SUMS.txt"])
    verify(source, inputs["desktop-r21/BEFORE-R2.txt"])
    apply("desktop-r21/AIWorld-Desktop-R2.1-addon.patch", "error-all")
    verify(source, inputs["desktop-r22/BEFORE-R21.txt"])
    apply("desktop-r22/AIWorld-Desktop-R2.2-addon.patch", "error-all")
    verify(source, inputs["desktop-r22/SHA256SUMS.txt"])
    if args.prepare_only:
        print(f"Готовы только исходники: {source}")
        return

    target = run / "target"
    env["CARGO_PROFILE_RELEASE_LTO"] = "false"
    env["CARGO_PROFILE_RELEASE_CODEGEN_UNITS"] = "16"
    subprocess.run(["cargo", "build", "--locked", "--release", "-p", "aiworld-app", "--bin",
                    "AIWorld", "--target-dir", target], cwd=source, env=env, check=True)
    exe = target / "release" / "AIWorld.exe"
    game = run / "game"
    if not exe.is_file() or os.path.lexists(game):
        raise SystemExit("Проверьте результат сборки и свободный путь для игры.")
    subprocess.run([sys.executable, source / "scripts/stage_app.py", exe, game],
                   cwd=source, env=env, check=True)
    verify(game, inputs["desktop-r22/SHA256SUMS.txt"], staged=True)
    profile = game / "UserData"
    profile.mkdir()
    (game / "portable.flag").write_text("R2.2\n", encoding="ascii")
    settings = dict(mode="mock", keys={}, check_updates=False, paid_ok=False)
    (profile / "settings.json").write_text(json.dumps(settings), encoding="ascii")
    start = run / "start.cmd"
    start.write_bytes(b'@echo off\r\nsetlocal DisableDelayedExpansion\r\n'
                      b'set "AIWORLD_HOME=%~dp0game"\r\n'
                      b'"%~dp0game\\AIWorld.exe" --data "%~dp0game\\UserData" --port 0\r\n')
    print(f"Следующий запуск: {start}", flush=True)
    if not args.build_only:
        env["AIWORLD_HOME"] = str(game)
        subprocess.Popen([game / "AIWorld.exe", "--data", profile, "--port", "0"], cwd=game, env=env)


if __name__ == "__main__":
    main()
