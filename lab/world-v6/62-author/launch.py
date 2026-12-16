"""Launch a separate test profile. Never open or overwrite a normal game profile."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]


def profile(folder):
    marker = folder / ".author62"
    settings = folder / "settings.json"
    if not folder.exists():
        folder.mkdir(parents=True)
        marker.write_text("author62", encoding="utf-8")
        settings.write_text('{"check_updates":false,"mode":"mock"}', encoding="utf-8")
    if not marker.is_file() or marker.read_text(encoding="utf-8") != "author62":
        raise ValueError("Для первой пробы укажите новую папку, не каталог игры.")
    options = json.loads(settings.read_text(encoding="utf-8"))
    if options.get("mode") != "mock" or options.get("check_updates") is not False:
        raise ValueError("В этой папке изменены настройки. Нужен режим mock без обновлений.")
    return folder


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("game", type=Path)
    cli.add_argument("--folder", type=Path, required=True)
    cli.add_argument("--port", type=int, default=8962)
    cli.add_argument("--llama", type=Path)
    cli.add_argument("--gguf", type=Path)
    cli.add_argument("--off", action="store_true", help="reopen the same copy with the module disabled")
    args = cli.parse_args()
    if not args.game.is_file() or not 1024 <= args.port <= 65535:
        cli.error("Нужен собранный AIWorld и свободный порт 1024…65535.")
    if bool(args.llama) != bool(args.gguf):
        cli.error("Для выбора сцен моделью укажите оба файла или ни одного.")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", args.port))
    data = profile(args.folder.resolve())
    env = dict(os.environ, AIWORLD_HOME=str(ROOT))
    for key in ("AIWORLD_LOCAL_AUTHOR", "AIWORLD_AUTHOR_EXE", "AIWORLD_AUTHOR_GGUF"):
        env.pop(key, None)
    if not args.off:
        env["AIWORLD_LOCAL_AUTHOR"] = sys.executable
        if args.llama:
            env["AIWORLD_AUTHOR_EXE"] = str(args.llama.resolve(strict=True))
            env["AIWORLD_AUTHOR_GGUF"] = str(args.gguf.resolve(strict=True))
    print(f"http://127.0.0.1:{args.port}/menu/  ·  {data}", flush=True)
    return subprocess.call([str(args.game.resolve()), "--data", str(data), "--port", str(args.port)],
                           cwd=ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main())
