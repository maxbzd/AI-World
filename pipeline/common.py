"""Общие утилиты пайплайна: кэшируемый GET с вежливым User-Agent.

Прокси политики может блокировать хосты (403/407/сброс соединения) - мы НЕ обходим блокировку,
а фиксируем хост в BLOCKED_HOSTS.md (см. note_blocked) и идём дальше.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
OUT = ROOT / "out"
UA = "ai-world-data-pipeline/0.1 (research; deterministic life simulation; contact via repo)"
CACHE.mkdir(exist_ok=True)
OUT.mkdir(exist_ok=True)


class Blocked(Exception):
    pass


def cache_path(url: str, params: dict | None, data: str | None, suffix: str = "json") -> Path:
    key = json.dumps([url, params, data], sort_keys=True)
    return CACHE / (hashlib.sha1(key.encode()).hexdigest()[:16] + "." + suffix)


def get(url: str, params: dict | None = None, data: str | None = None, suffix: str = "json",
        timeout: int = 60, retries: int = 2) -> str:
    """GET (или POST при data) с дисковым кэшем. Бросает Blocked при 403/407/сбросе."""
    p = cache_path(url, params, data, suffix)
    if p.exists():
        return p.read_text(encoding="utf-8")
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            if data is None:
                r = requests.get(url, params=params, headers={"User-Agent": UA}, timeout=timeout)
            else:
                r = requests.post(url, data={"data": data}, headers={"User-Agent": UA}, timeout=timeout)
        except requests.exceptions.SSLError as e:
            raise Blocked(f"TLS-ошибка (не обходим): {e}") from e
        except requests.exceptions.RequestException as e:
            last = e
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code in (403, 407):
            raise Blocked(f"HTTP {r.status_code}")
        if r.status_code == 429:
            time.sleep(int(r.headers.get("retry-after", "10")))
            last = RuntimeError("HTTP 429")
            continue
        r.raise_for_status()
        p.write_text(r.text, encoding="utf-8")
        return r.text
    raise Blocked(f"недоступно после повторов: {last}")


def note_blocked(host: str, reason: str) -> None:
    path = ROOT / "BLOCKED_HOSTS.md"
    line = f"- `{host}`: {reason}\n"
    text = path.read_text(encoding="utf-8") if path.exists() else (
        "# Недоступные хосты\n\nХосты, до которых прокси не пропустил запросы. Обход не предпринимался.\n\n")
    if line not in text:
        path.write_text(text + line, encoding="utf-8")
