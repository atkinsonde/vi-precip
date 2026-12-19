"""Configuration loading and derived settings (periods, paths)."""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "config.yaml"


def _md(s: str) -> tuple[int, int]:
    m, d = s.split("-")
    return int(m), int(d)


def _on(year: int, md: tuple[int, int]) -> dt.date:
    """Month-day in a given year; Feb 29 becomes Feb 28 in common years."""
    m, d = md
    if (m, d) == (2, 29) and not (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)):
        d = 28
    return dt.date(year, m, d)


@dataclass(frozen=True)
class Period:
    """A period defined by month-day bounds, applied to any season year.

    Seasons are labelled by the calendar year of the analysis END date. Each bound carries a year
    offset from that season year: a period from Nov 1 to Feb 15 has start offset -1 (Nov 1, 2025 to
    Feb 15, 2026 is season 2026), and a December sub-period inside it has offsets -1 and -1."""

    name: str
    start_md: tuple[int, int]
    end_md: tuple[int, int]
    start_off: int | None = None  # None: -1 if start_md > end_md, else 0
    end_off: int = 0

    @property
    def _soff(self) -> int:
        if self.start_off is not None:
            return self.start_off
        return self.end_off - 1 if self.start_md > self.end_md else self.end_off

    @property
    def crosses_year(self) -> bool:
        return self._soff < self.end_off

    def bounds(self, year: int) -> tuple[dt.date, dt.date]:
        return _on(year + self._soff, self.start_md), _on(year + self.end_off, self.end_md)

    def n_days(self, year: int) -> int:
        a, b = self.bounds(year)
        return (b - a).days + 1

    @classmethod
    def between(cls, name: str, a: dt.date, b: dt.date, season_year: int) -> "Period":
        """The period from date a to date b, as offsets from the season year."""
        return cls(name, (a.month, a.day), (b.month, b.day), a.year - season_year, b.year - season_year)


@dataclass
class Config:
    raw: dict[str, Any]
    root: Path = PROJECT_ROOT

    # ---- analysis -------------------------------------------------------
    @property
    def target_year(self) -> int:
        """The season year of the analysis: the calendar year of the end date."""
        return self.end_date.year

    @property
    def end_date(self) -> dt.date:
        return dt.date.fromisoformat(str(self.raw["analysis"]["end_date"]))

    @property
    def baseline(self) -> tuple[int, int]:
        a, b = self.raw["analysis"]["baseline"]
        return int(a), int(b)

    @property
    def baseline_years(self) -> list[int]:
        a, b = self.baseline
        return [y for y in range(a, b + 1) if y != self.target_year]

    @property
    def analysis_years(self) -> list[int]:
        return sorted(set(self.baseline_years) | {self.target_year})

    @property
    def download_start(self) -> dt.date:
        """Configured download start, moved earlier if the first season (with its lead-in) needs it."""
        d = dt.date.fromisoformat(str(self.raw["analysis"]["download_start"]))
        first = min(self.analysis_years)
        need = min(self.periods["extended"].bounds(first)[0], self.season_period.bounds(first)[0])
        return min(d, need.replace(day=1))

    # ---- dates --------------------------------------------------------------
    # The analysis is defined by three dates (config.yaml `analysis`, overridden by --start-date,
    # --end-date, --focus-start, --focus-end):
    #   period  start_date .. end_date: everything is computed and ranked for this period
    #   focus   focus_start .. focus_end: an optional highlighted sub-period inside it (default: the
    #           whole period); also computed and ranked
    #   season  context for the accumulation charts: from the last season_start (MM-DD) on or before
    #           the period start, unless that would make the chart longer than a year
    # A period may cross January 1 (e.g. Nov 1 to Feb 15). Every year is a *season year*, labelled by
    # the year of its end date; target_year is the end date's year. Every label shown anywhere comes
    # from the properties below, so changing a date changes the labels as well as the calculations.
    @property
    def start_date(self) -> dt.date:
        a = self.raw["analysis"]
        if a.get("start_date"):
            return dt.date.fromisoformat(str(a["start_date"]))
        # older configs: window_start as MM-DD, in the end date's year
        return _on(self.end_date.year, _md(str(a.get("window_start", "09-01"))))

    @property
    def focus_start(self) -> dt.date:
        v = self.raw["analysis"].get("focus_start")
        return self._in_period(v) if v else self.start_date

    @property
    def focus_end(self) -> dt.date:
        v = self.raw["analysis"].get("focus_end")
        return self._in_period(v) if v else self.end_date

    def _in_period(self, v) -> dt.date:
        """A full date, or a month-day placed in the season that ends on end_date."""
        v = str(v)
        if len(v) > 5:
            return dt.date.fromisoformat(v)
        md = _md(v)
        d = _on(self.end_date.year, md)
        return d if d <= self.end_date else _on(self.end_date.year - 1, md)

    @property
    def has_focus(self) -> bool:
        """True when the focus is a real sub-period (not the whole period)."""
        return (self.focus_start, self.focus_end) != (self.start_date, self.end_date)

    @property
    def season_start(self) -> dt.date:
        """Start of the accumulation charts: the last season_start month-day on or before the period
        start, unless the chart would then exceed 366 days (then the period start)."""
        md = _md(str(self.raw["analysis"].get("season_start", "09-01")))
        s = self.start_date
        d = _on(s.year, md)
        if d > s:
            d = _on(s.year - 1, md)
        return d if (self.end_date - d).days < 366 else s

    @property
    def season_period(self) -> "Period":
        """Season start to end date: the span of the accumulation charts (context for the period)."""
        return Period.between("season", self.season_start, self.end_date, self.target_year)

    @staticmethod
    def _md_of(d: dt.date) -> tuple[int, int]:
        return d.month, d.day

    @property
    def window_start_md(self) -> tuple[int, int]:
        return self._md_of(self.start_date)

    @property
    def focus_start_md(self) -> tuple[int, int]:
        return self._md_of(self.focus_start)

    @property
    def crosses_year(self) -> bool:
        return self.start_date.year < self.end_date.year

    # aliases kept for older code
    @property
    def window_start(self) -> dt.date:
        return self.start_date

    # ---- labels -------------------------------------------------------------
    @staticmethod
    def span_label(a: dt.date, e: dt.date, long: bool = False, years: bool = False) -> str:
        """'Sep 1–Oct 26', 'Nov 1–Feb 15', 'October 1–26', with years: 'Nov 1, 2025–Feb 15, 2026'."""
        f = "%B" if long else "%b"
        if years:
            if a.year != e.year:
                return f"{a:{f}} {a.day}, {a.year} – {e:{f}} {e.day}, {e.year}"
            return f"{a:{f}} {a.day} – {e:{f}} {e.day}, {e.year}" if (a.month, a.day) != (e.month, e.day) else f"{a:{f}} {a.day}, {a.year}"
        if a.month == e.month and a.year == e.year:
            return f"{a:{f}} {a.day}–{e.day}"
        return f"{a:{f}} {a.day}–{e:{f}} {e.day}" if not long else f"{a:{f}} {a.day} to {e:{f}} {e.day}"

    @property
    def end_label(self) -> str:
        return f"{self.end_date:%b} {self.end_date.day}"

    @property
    def window_start_label(self) -> str:
        return f"{self.start_date:%b} {self.start_date.day}"

    @property
    def season_start_label(self) -> str:
        return f"{self.season_start:%b} {self.season_start.day}"

    @property
    def window_label(self) -> str:
        """The period, e.g. 'Sep 1–Oct 26'."""
        return self.span_label(self.start_date, self.end_date)

    @property
    def window_label_long(self) -> str:
        return self.span_label(self.start_date, self.end_date, long=True)

    @property
    def period_label_years(self) -> str:
        """e.g. 'Sep 1 – Oct 26, 2026' or 'Nov 1, 2025 – Feb 15, 2026'."""
        return self.span_label(self.start_date, self.end_date, years=True)

    @property
    def focus_label(self) -> str:
        return self.span_label(self.focus_start, self.focus_end)

    @property
    def focus_label_long(self) -> str:
        return self.span_label(self.focus_start, self.focus_end, long=True)

    def season_label(self, year: int) -> str:
        """How a season year is written: '2026', or '2025–26' for a period that crosses January 1."""
        return f"{year - 1}–{year % 100:02d}" if self.crosses_year else str(year)

    @property
    def periods(self) -> dict[str, Period]:
        a = self.raw["analysis"]
        Y = self.target_year
        # extended: a continuous lead-in before the period for spells and events (default 31 days)
        lead = int(a.get("extended_days", 31))
        return {
            "window": Period.between("window", self.start_date, self.end_date, Y),
            "extended": Period.between("extended", self.start_date - dt.timedelta(days=lead), self.end_date, Y),
            "focus": Period.between("focus", self.focus_start, self.focus_end, Y),
        }

    @property
    def wet_thresholds(self) -> list[float]:
        return [float(x) for x in self.raw["thresholds"]["wet_mm"]]

    # ---- sections -------------------------------------------------------
    @property
    def completeness(self) -> dict[str, Any]:
        return self.raw["completeness"]

    @property
    def qc(self) -> dict[str, Any]:
        return self.raw["qc"]

    @property
    def composites(self) -> dict[str, Any]:
        return self.raw["composites"]

    @property
    def domain(self) -> dict[str, Any]:
        return self.raw["domain"]

    @property
    def spatial(self):
        """The spatial Domain (preset or GeoJSON); see spatial.py."""
        if "_spatial" not in self.__dict__:
            from .spatial import get_domain

            spec = self.raw["domain"].get("spec", "south_coast")
            if spec and not spec in ("south_coast", "south_vi", "coastal_bc") and not Path(spec).is_absolute():
                spec = str(self.root / spec)
            self.__dict__["_spatial"] = get_domain(spec)
        return self.__dict__["_spatial"]

    @property
    def eccc(self) -> dict[str, Any]:
        return self.raw["eccc"]

    @property
    def basemap(self) -> dict[str, Any]:
        return self.raw.get("basemap", {"enabled": False})

    # ---- paths ----------------------------------------------------------
    def path(self, key: str) -> Path:
        p = Path(self.raw["paths"][key])
        return p if p.is_absolute() else self.root / p

    @property
    def data_dir(self) -> Path:
        return self.path("data")

    @property
    def out_dir(self) -> Path:
        return self.path("outputs")

    @property
    def tables_dir(self) -> Path:
        d = self.out_dir / "tables"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def figures_dir(self) -> Path:
        d = self.out_dir / "figures"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def diagnostics_dir(self) -> Path:
        d = self.out_dir / "diagnostics"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def with_overrides(self, **kw: Any) -> "Config":
        """Return a copy with selected analysis keys overridden (e.g. end_date)."""
        import copy

        raw = copy.deepcopy(self.raw)
        for k, v in kw.items():
            if v is None:
                continue
            raw["analysis"][k] = v
        return Config(raw=raw, root=self.root)

    def with_domain(self, spec: str | None) -> "Config":
        """Return a copy using another spatial domain; the station-query bbox follows it."""
        import copy

        if not spec:
            return self
        raw = copy.deepcopy(self.raw)
        raw["domain"]["spec"] = spec
        cfg = Config(raw=raw, root=self.root)
        if spec != "south_coast":
            cfg.raw["domain"]["bbox"] = cfg.spatial.bbox
        return cfg


def load_config(path: str | Path | None = None, root: str | Path | None = None) -> Config:
    path = Path(path) if path else DEFAULT_CONFIG
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    cfg = Config(raw=raw, root=Path(root) if root else PROJECT_ROOT)
    spec = raw.get("domain", {}).get("spec")
    if spec and spec != "south_coast":
        cfg.raw["domain"]["bbox"] = cfg.spatial.bbox
    _validate(cfg)
    return cfg


def _validate(cfg: Config) -> None:
    a = cfg.raw["analysis"]
    if "target_year" in a and int(a["target_year"]) != cfg.end_date.year:
        raise ValueError(f"analysis.target_year {a['target_year']} does not match end_date {cfg.end_date} "
                         "(target_year is now taken from end_date; remove it from config.yaml)")
    s, e = cfg.start_date, cfg.end_date
    if s >= e:
        raise ValueError(f"start date {s} must be before end date {e}")
    if (e - s).days >= 366:
        raise ValueError(f"period {s}..{e} is longer than a year")
    if not (s <= cfg.focus_start <= cfg.focus_end <= e):
        raise ValueError(f"focus period {cfg.focus_start}..{cfg.focus_end} must lie inside {s}..{e}")
    if not cfg.wet_thresholds:
        raise ValueError("thresholds.wet_mm must list at least one value")


# ---------------------------------------------------------------- stage stamps
# Every stage that depends on the analysis dates records the dates it ran with in
# outputs/stage_stamps.json. The site builder compares them with the current configuration, so a
# dashboard can never silently mix results computed for different end dates (for example after the
# end date was changed in config.yaml but only some stages were rerun).
STAMP_KEYS = ("start_date", "end_date", "focus_start", "focus_end", "baseline")


def date_settings(cfg: "Config") -> dict:
    return {"start_date": cfg.start_date.isoformat(), "end_date": cfg.end_date.isoformat(),
            "focus_start": cfg.focus_start.isoformat(), "focus_end": cfg.focus_end.isoformat(),
            "baseline": list(cfg.baseline)}


def write_stamp(cfg: "Config", stage: str) -> None:
    import json

    p = cfg.out_dir / "stage_stamps.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        st = json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        st = {}
    st[stage] = {**date_settings(cfg), "ran": dt.datetime.now().isoformat(timespec="seconds")}
    p.write_text(json.dumps(st, indent=2))


def stale_stages(cfg: "Config") -> dict[str, dict]:
    """Stages whose recorded dates differ from the current configuration: {stage: {key: (ran_with, now)}}."""
    import json

    p = cfg.out_dir / "stage_stamps.json"
    if not p.exists():
        return {}
    now = date_settings(cfg)
    out = {}
    for stage, rec in json.loads(p.read_text()).items():
        diff = {k: (rec.get(k), now[k]) for k in STAMP_KEYS if rec.get(k) != now[k]}
        if diff:
            out[stage] = diff
    return out
