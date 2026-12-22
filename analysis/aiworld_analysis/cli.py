from __future__ import annotations

import argparse
import sys

from . import compare as cmp
from . import metrics, plots
from .loader import load_world


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m aiworld_analysis", description="Анализ экспериментов AI World")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("summary", help="сводка по одному миру")
    s.add_argument("world")
    s.add_argument("--pack", help="каталог пака (по умолчанию data/world/<имя пака>)")
    c = sub.add_parser("compare", help="сравнить два и более мира (форки)")
    c.add_argument("worlds", nargs="+")
    c.add_argument("--at", help="дата ГГГГ-ММ-ДД (по умолчанию общий конец)")
    p = sub.add_parser("plots", help="PNG-графики")
    p.add_argument("world")
    p.add_argument("outdir")
    f = sub.add_parser("forks", help="каталог с *.db или список файлов: расхождение, судьбы, удача против характера")
    f.add_argument("paths", nargs="+")
    f.add_argument("--at", help="дата ГГГГ-ММ-ДД")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "summary":
            print(metrics.summarize(load_world(a.world), a.pack))
        elif a.cmd in ("compare", "forks"):
            paths = a.worlds if a.cmd == "compare" else a.paths
            worlds = cmp.collect_worlds(paths)
            if len(worlds) < 2:
                print("нужно минимум два мира", file=sys.stderr)
                return 2
            print(cmp.compare_report(worlds, a.at))
        elif a.cmd == "plots":
            for path in plots.make_plots(load_world(a.world), a.outdir):
                print(path)
    except FileNotFoundError as e:
        print(f"нет файла: {e}", file=sys.stderr)
        return 1
    return 0
