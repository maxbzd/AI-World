"""One JSON line on stdin, one on stdout. No database, socket or cloud fallback."""
from pathlib import Path
import json
import os
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))
from author62 import build


def main():
    data = json.loads(sys.stdin.buffer.readline().decode("utf-8"))
    stopped = threading.Event()

    def watch():
        # The app holds stdin open until the response or a disconnected client.
        # Do not touch Python's buffered stdin from a daemon during shutdown.
        try:
            os.read(0, 1)
        finally:
            stopped.set()

    def check():
        if stopped.is_set():
            raise ValueError("Локальная подготовка отменена")

    threading.Thread(target=watch, daemon=True).start()
    try:
        model = None
        if data["mode"] == "model":
            model = (os.environ["AIWORLD_AUTHOR_EXE"], os.environ["AIWORLD_AUTHOR_GGUF"])
            if not all(Path(x).is_absolute() for x in model):
                raise ValueError("Нужны абсолютные пути к файлам модели")
        out = build(data, model, check)
    except (ValueError, MemoryError) as error:
        out = {"error": str(error)}
    except (OSError, KeyError):
        out = {"error": "Файлы модели недоступны. Проверьте локальную установку. Замены не было."}
    if not stopped.is_set():
        sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False, allow_nan=False).encode("utf-8"))


if __name__ == "__main__":
    main()
