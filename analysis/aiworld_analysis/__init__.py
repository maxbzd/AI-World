"""Анализ экспериментов AI World. Читает файл мира (SQLite), ядро не трогает."""
from .loader import World, load_world, sim_time_to_ts, ts_to_sim_time
from . import metrics, compare, plots

__all__ = ["World", "load_world", "sim_time_to_ts", "ts_to_sim_time", "metrics", "compare", "plots"]
