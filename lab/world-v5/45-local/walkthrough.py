"""Script only the player's inputs; real local CPU model + actual temporary R6."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
from unittest.mock import patch

from author import main
from smoke import desktop, verify_saved
from studio import post
from transfer import url


def walk(args):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        with desktop(args.app,home) as port:
            base = url(port)
            src = post(base,"/app/api/worlds",dict(name="Проверка №45",residents=5,
                                                studio=True,seed=45071,open=False))["id"]
            args.port = port
            args.description = None
            args.seed = 45071
            args.large = args.prose = False
            args.export = home / "report.json"
            answers = iter([
                "Лада Кипень, 30 лет. Она — помощница бутафора. Живёт в Киеве. "
                "Хочет украсить двор. Любит старые вывески. Не хочет открывать фирму.",
                "ДА", "Возраст: 29 или 35", "Возраст: 31", "", "Возраст: 32", "ЗАМЕНА", "",
                "ФАЙЛ", "МИР", src, "СТУДИЯ", "КОПИЯ",
            ])

            def answer(question):
                matched = re.search(r"Введите ([0-9a-f]{8}) или Enter",question)
                if matched:
                    return matched[1]
                return next(answers)

            stream = io.StringIO()
            with patch("builtins.input",answer), contextlib.redirect_stdout(stream):
                main(args)
            display = stream.getvalue()
            assert "Карточка не изменилась." in display
            assert "Предложение отброшено." in display
            assert "'status': 'saved'" in display
            report = json.loads(args.export.read_text(encoding="utf8"))
            assert report["changes"] == [["age",30,32]]
            assert "Не хочет открывать фирму" in report["card"]["portrait"]["essence"]
            worlds = post(base,"/app/api/worlds",None)
            new, = [w for w in worlds["worlds"] if w["id"]!=src]
            assert new["parent"]==src and worlds["current"]==new["id"]
            verify_saved(post(base,"/api/resident/6",None),report["card"])
            assert len(post(base,"/api/world",None)["residents"])==6
            print("OK: вымышленная Лада → реальная Qwen → отказ/отмена → 30→32 → R6, 5→6.")
            print(report["choices"],report["sha"])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Уберите -O")
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("app","exe","model"):
        p.add_argument(arg,type=Path)
    p.add_argument("--tmpfs",action="store_true")
    walk(p.parse_args())
