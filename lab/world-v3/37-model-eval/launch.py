"""Optional local CPU runner. Uses existing llama.cpp and verified read-only files."""
import argparse
import hashlib
import os
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

from collect import MODELS, StopRedirect

WEIGHTS = {
    "qwen05": ("qwen2.5-0.5b-instruct-q4_k_m.gguf", "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"),
    "qwen15": ("qwen2.5-1.5b-instruct-q4_k_m.gguf", "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"),
}


def launch(folder, exe, job):
    with ExitStack() as resources:
        workers = []
        client = build_opener(ProxyHandler({}), StopRedirect())
        for alias, port in MODELS.items():
            filename, expected = WEIGHTS[alias]
            with (folder / filename).open("rb") as fp:
                if hashlib.file_digest(fp, "sha256").hexdigest() != expected:
                    raise SystemExit("Контрольная сумма не совпала: " + filename)
            env = dict(os.environ, LD_LIBRARY_PATH=str(exe.parent))
            proc = resources.enter_context(subprocess.Popen(
                [str(exe), "--offline", "--no-webui", "--host", "127.0.0.1", "--port", str(port),
                 "-m", str(folder/filename), "-a", alias, "-t", "4", "-tb", "4", "-np", "1",
                 "-c", "12288", "-cram", "384"], env=env, stdout=subprocess.DEVNULL))
            workers.append((proc, port))
            resources.callback(proc.terminate)
        for proc, port in workers:
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError("Не удалось запустить llama-server")
                try:
                    with client.open(f"http://127.0.0.1:{port}/health", timeout=1) as fd:
                        if fd.status == 200:
                            break
                except OSError:
                    pass
                time.sleep(0.5)
            else:
                raise RuntimeError("Нет готовности сервера")
        subprocess.run([sys.executable, *job], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("weights", type=Path)
    parser.add_argument("server", type=Path)
    parser.add_argument("job", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.job:
        parser.error("Укажите скрипт и аргументы")
    launch(args.weights.resolve(), args.server.resolve(), args.job)
