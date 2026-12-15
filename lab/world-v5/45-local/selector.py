"""Controlled narrative choice on a pinned local GGUF. No socket or API."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile
import time

from facts import parse, outline
from runtime import check, SHA05, SHA3
from sketches import MEMORIES, CHOICES
from studio import compact


class Selector:
    def __init__(self, executable, model, expected=SHA05, tmpfs=False, threads=3):
        self.exe, self.model, self.free = check(executable, model, expected, tmpfs)
        if self.exe.name.lower() not in {"llama-completion","llama-completion.exe"}:
            raise ValueError("Нужен llama-completion из комплекта llama.cpp b13331")
        self.threads = str(threads)

    def ask(self, prompt, seed):
        env = {k:v for k,v in os.environ.items() if not k.startswith(("LLAMA_", "HF_"))}
        env.update(LD_LIBRARY_PATH=str(self.exe.parent), HF_HUB_OFFLINE="1")
        cmd = [str(self.exe), "--offline", "--no-warmup", "--no-repack",
               "--no-display-prompt", "--no-conversation", "--no-context-shift",
               "--color", "off", "--no-escape", "-m", str(self.model), "-ngl", "0",
               "-t", self.threads, "-tb", self.threads, "-b", "128", "-ub", "64",
               "-c", "2048", "-n", "1", "--grammar", "root ::= [A-L]",
               "--temp", "0", "--seed", str(seed)]
        result = {"sha": hashlib.sha256(prompt.encode()).hexdigest()}
        began = time.monotonic()
        try:
            # Avoid passing the user's description on the process command line.
            with tempfile.TemporaryDirectory(prefix="author45_") as tmp:
                f = Path(tmp) / "prompt.txt"
                f.write_text(prompt, encoding="utf8", newline="\n")
                response = subprocess.run([*cmd, "-f", str(f)], env=env, stdin=subprocess.DEVNULL,
                                          timeout=240, capture_output=True)
            if response.returncode:
                result["error"] = f"Код выхода llama-completion: {response.returncode}. Проверьте RAM и версию."
            else:
                result["text"] = response.stdout.decode().strip()
                if os.name == "posix":
                    import resource
                    result["children_peak_mib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024
        except subprocess.TimeoutExpired:
            result["error"] = "Превышено время ожидания 240 с"
        except (UnicodeError, OSError):
            result["error"] = "Не удалось запустить локальный процесс или прочитать UTF-8"
        result["ms"] = round((time.monotonic() - began) * 1000)
        return result


def instruction(data, key, previous, order, retry):
    block = MEMORIES if key == "memory" else CHOICES
    task = ("Выбери главную внутреннюю потребность, которая объясняет цель человека."
            if key == "memory" else
            "Выбери сегодняшнее действие ради цели. Учти ограничение и мотив: " + MEMORIES[previous][0] + ".")
    menu = "\n".join(chr(65 + i) + ": " + block[n][0] for i,n in enumerate(order))
    if retry:
        task += " Без комментариев, ответь буквой."
    return ("<|im_start|>system\nСопоставь описание вымышленного героя с вариантами. "
            "Ответь только одной заглавной латинской буквой.<|im_end|>\n"
            "<|im_start|>user\n" + compact(data) + "\n" + task + "\n" + menu +
            "<|im_end|>\n<|im_start|>assistant\n")


def select(ask, data, seed, on_step=None):
    selected, log = {}, []
    for i, key in enumerate(("memory", "choice")):
        order = list(range(12))
        random.Random(seed + i * 10).shuffle(order)
        for attempt in (0, 1):
            prompt = instruction(data, key, selected.get("memory"), order, attempt)
            row = ask(prompt, seed + i * 10 + attempt)
            value = row.get("text")
            valid = not row.get("error") and isinstance(value, str) and re.fullmatch("[A-L]", value)
            record = dict(row, block=key, attempt=attempt,
                          problem="" if valid else row.get("error") or "Нужна одна буква от A до L")
            log.append(record)
            if on_step:
                on_step(record)
            if valid:
                selected[key] = order[ord(value) - 65]
                break
            if row.get("error"):
                break
        if key not in selected:
            break  # choice must see the actual, accepted motive
    return selected, log


def collect(a):
    from cases import HOLDOUT, prompt
    model = Selector(a.executable, a.weights, SHA3 if a.large else SHA05, a.tmpfs)
    with a.destination.open("x", encoding="utf8") as f:
        for i in range(20):
            for arm in (["C", "swap"] if a.controls else ["C"]):
                facts = parse(prompt(i))
                if arm == "swap":
                    facts["goal"] = HOLDOUT[(i + 9) % 20][5]
                t = time.monotonic()
                picks, calls = select(model.ask, outline(facts), 45000 + 100 * i)
                record = dict(index=i, arm=arm, calls=calls, picks=picks,
                              ms=round((time.monotonic() - t) * 1000))
                print(compact(record), file=f, flush=True)
                print(i, arm, picks, record["ms"], flush=True)
                if len(picks) != 2 and any(x.get("error") for x in calls):
                    raise RuntimeError(calls[-1]["error"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for x in ("executable", "weights", "destination"):
        parser.add_argument(x, type=Path)
    parser.add_argument("--large", action="store_true")
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--tmpfs", action="store_true", help="Research: weights already resident")
    collect(parser.parse_args())
