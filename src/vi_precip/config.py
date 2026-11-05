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


@dataclass(frozen=True)
class Period:
    """A period defined by month-day bounds, applied to any year."""

    name: str
    start_md: tuple[int, int]
    end_md: tuple[int, int]

    def bounds(self, year: int) -> tuple[dt.date, dt.date]:
        return dt.date(year, *self.start_md), dt.date(year, *self.end_md)

    def n_days(self, year: int) -> int:
        a, b = self.bounds(year)
        return (b - a).days + 1


@dataclass
class Config:
    raw: dict[str, Any]
    root: Path = PROJECT_ROOT

    # ---- analysis -------------------------------------------------------
    @property
    def target_year(self) -> int:
        return int(self.raw["analysis"]["target_year"])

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
        return dt.date.fromisoformat(str(self.raw["analysis"]["download_start"]))

    # ---- focus (headline) period ---------------------------------------
    # The headline period runs from analysis.focus_start (MM-DD, default 10-01) to the end date.
    # Internally it keeps the key "oct" (columns total_oct, tmax_oct, flow_oct ...) whatever its start;
    # labels shown to readers come from focus_label / focus_label_long.
    @property
    def focus_start_md(self) -> tuple[int, int]:
        return _md(str(self.raw["analysis"].get("focus_start", "10-01")))

    @property
    def focus_start(self) -> dt.date:
        return dt.date(self.target_year, *self.focus_start_md)

    @property
    def focus_label(self) -> str:
        """Short label, e.g. 'Oct 1–26' or 'Sep 20–Oct 26'."""
        a, e = self.focus_start, self.end_date
        return f"{a:%b} {a.day}–{e.day}" if a.month == e.month else f"{a:%b} {a.day}–{e:%b} {e.day}"

    @property
    def focus_label_long(self) -> str:
        """Long label, e.g. 'October 1–26'."""
        a, e = self.focus_start, self.end_date
        return f"{a:%B} {a.day}–{e.day}" if a.month == e.month else f"{a:%B} {a.day} to {e:%B} {e.day}"

    # ---- window and date labels ----------------------------------------
    # Every date shown anywhere (site, briefing page, figures) comes from these, so changing
    # analysis.end_date / window_start / focus_start in config.yaml (or --end-date / --focus-start)
    # changes every label as well as every calculation.
    @property
    def window_start_md(self) -> tuple[int, int]:
        return _md(self.raw["analysis"]["window_start"])

    @property
    def window_start(self) -> dt.date:
        return dt.date(self.target_year, *self.window_start_md)

    @property
    def end_label(self) -> str:
        """e.g. 'Oct 26'."""
        return f"{self.end_date:%b} {self.end_date.day}"

    @property
    def window_start_label(self) -> str:
        """e.g. 'Sep 1' (short) - used in axis titles such as 'mm since Sep 1'."""
        return f"{self.window_start:%b} {self.window_start.day}"

    @property
    def window_label(self) -> str:
        """e.g. 'Sep 1–Oct 26'."""
        a, e = self.window_start, self.end_date
        return f"{a:%b} {a.day}–{e.day}" if a.month == e.month else f"{a:%b} {a.day}–{e:%b} {e.day}"

    @property
    def window_label_long(self) -> str:
        """e.g. 'September 1 to October 26'."""
        a, e = self.window_start, self.end_date
        return f"{a:%B} {a.day}–{e.day}" if a.month == e.month else f"{a:%B} {a.day} to {e:%B} {e.day}"

    @property
    def periods(self) -> dict[str, Period]:
        a = self.raw["analysis"]
        end_md = (self.end_date.month, self.end_date.day)
        ws = _md(a["window_start"])
        es = _md(a["extended_start"])
        periods = {
            "window": Period("window", ws, end_md),
            "extended": Period("extended", es, end_md),
        }
        # Calendar sub-periods inside the window, clipped to the end date.
        if ws <= (9, 1) and end_md >= (9, 30):  # all of September, when the window contains it
            periods["sep"] = Period("sep", (9, 1), (9, 30))
        if end_md >= self.focus_start_md:
            periods["oct"] = Period("oct", self.focus_start_md, end_md)  # the focus period (see focus_start_md)
        return periods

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
    end = cfg.end_date
    if end.year != cfg.target_year:
        raise ValueError(f"end_date {end} is not in target_year {cfg.target_year}")
    ws = _md(cfg.raw["analysis"]["window_start"])
    if (end.month, end.day) < ws:
        raise ValueError("end_date falls before window_start")
    fs = cfg.focus_start_md
    if not (ws <= fs <= (end.month, end.day)):
        raise ValueError(f"analysis.focus_start {fs} must lie between window_start and end_date")
    if not cfg.wet_thresholds:
        raise ValueError("thresholds.wet_mm must list at least one value")


# ---------------------------------------------------------------- stage stamps
# Every stage that depends on the analysis dates records the dates it ran with in
# outputs/stage_stamps.json. The site builder compares them with the current configuration, so a
# dashboard can never silently mix results computed for different end dates (for example after the
# end date was changed in config.yaml but only some stages were rerun).
STAMP_KEYS = ("end_date", "focus_start", "window_start", "baseline", "target_year")


def date_settings(cfg: "Config") -> dict:
    return {"end_date": cfg.end_date.isoformat(), "focus_start": "%02d-%02d" % cfg.focus_start_md,
            "window_start": str(cfg.raw["analysis"]["window_start"]), "baseline": list(cfg.baseline),
            "target_year": cfg.target_year}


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
