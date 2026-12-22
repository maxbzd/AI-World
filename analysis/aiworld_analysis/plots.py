"""PNG-графики мира (matplotlib, без экрана)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from . import metrics  # noqa: E402
from .loader import World  # noqa: E402

BLUE, ORANGE, GREY = "#2a6fdb", "#e8833a", "#8a8f98"
PROV_COLORS = {"placeholder": ORANGE, "derived": "#3aa6a0", "real": BLUE, "llm_proposed": "#8f5fd1"}


def _save(fig, path: Path) -> Path:
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def wealth_plot(world: World, out: Path) -> Path:
    wp = metrics.wealth_percentiles(world)
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.fill_between(wp.index, wp["p10"], wp["p90"], color=BLUE, alpha=0.15, label="p10-p90")
    ax.fill_between(wp.index, wp["p25"], wp["p75"], color=BLUE, alpha=0.3, label="p25-p75")
    ax.plot(wp.index, wp["p50"], color=BLUE, lw=2, label="медиана")
    ax.axhline(0, color=GREY, lw=0.8, ls="--")
    ax.set_ylabel("деньги, грн")
    ax.set_title("Распределение денег живых жителей (цены и зарплаты пака: заглушки)")
    ax2 = ax.twinx()
    ax2.plot(wp.index, wp["share_in_debt"] * 100, color=ORANGE, lw=1.5, ls=":", label="доля в долгах, %")
    ax2.set_ylabel("в долгах, %")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", frameon=False)
    return _save(fig, out / "wealth.png")


def mood_plot(world: World, out: Path) -> Path:
    m = metrics.mood_series(world)
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.fill_between(m.index, m["p10"], m["p90"], color=BLUE, alpha=0.2, label="p10-p90")
    ax.plot(m.index, m["mean"], color=BLUE, lw=2, label="среднее")
    ax.set_ylim(0, 100)
    ax.set_ylabel("настроение (0-100)")
    ax.set_title("Настроение живых жителей")
    ax.legend(frameon=False)
    return _save(fig, out / "mood.png")


def event_mix_plot(world: World, out: Path) -> Path:
    mix = metrics.event_mix(world)
    fig, ax = plt.subplots(figsize=(9, 5))
    bottom = np.zeros(len(mix))
    cmap = plt.get_cmap("tab10")
    x = np.arange(len(mix))
    for i, c in enumerate(mix.columns):
        ax.bar(x, mix[c].to_numpy(), bottom=bottom, label=c, color=cmap(i % 10), width=0.85)
        bottom += mix[c].to_numpy()
    ax.set_xticks(x[:: max(1, len(x) // 12)])
    ax.set_xticklabels([d.strftime("%Y-%m") for d in mix.index[:: max(1, len(x) // 12)]], rotation=45, ha="right")
    ax.set_ylabel("событий в месяц")
    ax.set_title("Состав журнала событий")
    ax.legend(frameon=False, ncol=2, fontsize=8)
    return _save(fig, out / "event_mix.png")


def purchases_plot(world: World, out: Path) -> Path:
    p = metrics.purchases_by_category(world)
    fig, ax = plt.subplots(figsize=(9, 5))
    if p.empty:
        ax.text(0.5, 0.5, "покупок нет", ha="center")
    else:
        piv = p.pivot_table(index="category", columns="provenance", values="spent_uah", aggfunc="sum", fill_value=0)
        piv = piv.loc[piv.sum(axis=1).sort_values().index]
        left = np.zeros(len(piv))
        for prov in piv.columns:
            ax.barh(piv.index, piv[prov], left=left, label=str(prov), color=PROV_COLORS.get(prov, GREY))
            left += piv[prov].to_numpy()
        ax.set_xlabel("потрачено, грн (цвет = происхождение цены)")
        ax.legend(frameon=False, title="provenance")
    ax.set_title("Покупки по категориям")
    return _save(fig, out / "purchases.png")


def make_plots(world: World, outdir) -> list[Path]:
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    return [wealth_plot(world, out), mood_plot(world, out), event_mix_plot(world, out), purchases_plot(world, out)]
