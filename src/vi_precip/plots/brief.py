"""Figures for the briefing page: regional bars and cumulative-precipitation panels."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import style

SEP_C, WIN_C, OCT_C = "#b5b3ac", "#f08a85", "#c23a39"


def regional_bars(reg: pd.DataFrame, path: Path, end: dt.date, focus_label: str | None = None,
                  baseline: tuple[int, int] = (2000, 2025), window_label: str | None = None) -> Path:
    """reg: index region, columns window and focus (% of median), n. The focus bars are drawn only when
    focus_label is given (a real sub-period)."""
    style.apply()
    fig, ax = plt.subplots(figsize=(10, 4.2))
    x = np.arange(len(reg))
    series = [("window", window_label or "Period", WIN_C)] + ([("focus", focus_label, OCT_C)] if focus_label else [])
    w = 0.8 / len(series)
    for k, (col, lab, c) in enumerate(series):
        vals = reg[col].to_numpy(dtype=float)
        bars = ax.bar(x + (k - (len(series) - 1) / 2) * w, vals, width=w - 0.03, color=c, label=lab, zorder=3)
        for b, v in zip(bars, vals):
            if np.isfinite(v):
                ax.annotate(f"{v:.0f}", (b.get_x() + b.get_width() / 2, v), xytext=(0, 2), textcoords="offset points",
                            ha="center", fontsize=6.5, color=style.TEXT_2)
    ax.axhline(100, color=style.TEXT_2, lw=0.8, ls=(0, (4, 3)), zorder=2)
    ax.annotate(f"reference period ({baseline[0]}–{baseline[1]} median)", (len(reg) - 0.5, 100), xytext=(0, 3), textcoords="offset points",
                ha="right", fontsize=7, color=style.TEXT_2)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{r}\n({int(n)} station{'s' if int(n) != 1 else ''})" for r, n in zip(reg.index, reg["n"])],
                       fontsize=7.5)
    ax.set_ylabel("% of reference-period median")
    ax.set_ylim(0, max(120, np.nanmax(reg[[c for c, _, _ in series]].to_numpy()) * 1.12))
    ax.grid(axis="y", color=style.GRID, lw=0.6, zorder=0)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.legend(loc="upper left", ncol=3, frameon=False)
    ax.set_title("Precipitation as % of the reference-period median, median of stations in each region", loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path


def _cumulative(daily: pd.DataFrame, year: int, period) -> tuple[np.ndarray, int]:
    """Accumulated precipitation over `period` (a config.Period, may cross January 1) in season `year`,
    and the number of unknown days. Multi-day totals count on their reporting day."""
    lo, hi = (pd.Timestamp(x) for x in period.bounds(year))
    seg = daily.loc[lo:hi]
    known = seg["daily_valid"].to_numpy(dtype=bool) | (seg["acc_block"].to_numpy() >= 0)
    v = np.where(known, np.nan_to_num(seg["precip"].to_numpy(dtype=float), nan=0.0), 0.0)
    return np.cumsum(v), int((~known).sum())


def cumulative_panels(units: list[tuple[str, str]], daily: dict[str, pd.DataFrame], years: list[int], target: int,
                      end: dt.date, path: Path, max_missing: int = 2, period=None, focus=None) -> Path:
    """units: list of (unit_id, display name). Grey = reference years, black dashed = median, red = target.
    period: the config.Period accumulated over; focus: an optional sub-period, shaded."""
    style.apply()
    n = len(units)
    ncol = 4 if n > 4 else n
    nrow = int(np.ceil(n / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(3.4 * ncol, 2.7 * nrow), squeeze=False)
    start, stop = period.bounds(target)
    ndays = (stop - start).days + 1
    ticks, ticklabels = style.date_ticks(start, ndays)  # follows the actual window, never past its end
    for ax, (uid, name) in zip(axes.flat, units):
        d = daily[uid]
        curves = []
        for y in years:
            c, miss = _cumulative(d, y, period)
            if len(c) == ndays and miss <= max_missing:
                curves.append(c)
                ax.plot(c, color=style.MUTED, lw=0.5, alpha=0.45, zorder=2)
        if curves:
            med = np.median(np.vstack(curves), axis=0)
            ax.plot(med, color=style.TEXT, lw=1.1, ls=(0, (4, 2)), zorder=3)
            ax.annotate("median", (ndays - 1, med[-1]), xytext=(-2, 3), textcoords="offset points", ha="right",
                        fontsize=6.5, color=style.TEXT)
        c, miss = _cumulative(d, target, period)
        if len(c):
            ax.plot(c, color=OCT_C, lw=2.0, zorder=4)
            pct = f" ({100 * c[-1] / med[-1]:.0f}% of median)" if curves and med[-1] > 0 else ""
            ax.text(0.02, 0.95, f"{target}: {c[-1]:.0f} mm{pct}", transform=ax.transAxes, ha="left", va="top",
                    fontsize=7, color=OCT_C, fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.2", fc=style.SURFACE, ec="none", alpha=0.85), zorder=5)
        if focus is not None:  # shade the focus sub-period
            fa, fb = focus.bounds(target)
            ax.axvspan((fa - start).days, (fb - start).days, color=style.GRID, alpha=0.5, lw=0, zorder=0)
        ax.set_xticks([t for t in ticks if t < ndays])
        ax.set_xticklabels(ticklabels[: len([t for t in ticks if t < ndays])], fontsize=6.5)
        ax.set_title(name, loc="left", fontsize=8.5)
        ax.grid(axis="y", color=style.GRID, lw=0.5)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        ax.set_xlim(0, ndays - 1)
        ax.set_ylim(bottom=0)
    for ax in list(axes.flat)[n:]:
        ax.axis("off")
    for ax in axes[:, 0]:
        ax.set_ylabel(f"mm since {start:%b} {start.day}")
    fig.suptitle(f"Accumulated precipitation since {start:%B} {start.day}: {target} (red) against each year {years[0]}–{years[-1]} (grey)",
                 x=0.01, ha="left", fontsize=10, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path
