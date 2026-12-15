"""No connection test, no keys: static project inventory; presence check is opt-in."""
import argparse
from collections import Counter
import hashlib
import os
from pathlib import Path
import tomllib
from urllib.parse import urlsplit

PIN = "f62735568887037326883912e13166bcab46df786188536931606890ec0289e1"


def inventory(path, presence=False):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("providers.toml изменился: не переносите доступность и цены между версиями")
    profiles = tomllib.loads(raw.decode("utf-8"))["mind"]
    groups = Counter((x["base_url"], x["model"], x.get("paid", False)) for x in profiles)
    if presence:
        # Deliberately do not read user settings, files, key contents or other accounts.
        print("Непустой слот окружения, профили:", sum(bool(os.environ.get(x["api_key_env"])) for x in profiles))
        print("SandBase, непустой слот окружения:", int(bool(os.environ.get("SANDBASE_API_KEY"))))
        return
    print("# Реестр проекта (не каталог реально опрошенных моделей)\n")
    print(f"Снимок {PIN}. {len(profiles)} строк, {len(groups)} групп URL/ID/платность.")
    print("Признак paid из файла; прочерк **не подтверждает** бесплатность, право доступа или доступность.")
    print("Возможности SandBase проверяются отдельно. Секреты, их имена и пользовательские профили не записаны.\n")
    print("| Хост | ID в файле | Строк | paid |")
    print("|---|---|---:|---|")
    for (url, model, paid), n in sorted(groups.items()):
        print(f"| {urlsplit(url).hostname} | \x60{model or '(пусто)'}\x60 | {n} | {'да' if paid else '—'} |")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("providers", type=Path)
    p.add_argument("--presence", action="store_true")
    args = p.parse_args()
    inventory(args.providers, args.presence)
