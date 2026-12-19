"""Static dashboard: one folder that can be uploaded as is (e.g. with Cyberduck) to any web server,
or opened straight from disk.

    outputs/site/
      index.html            page shell (tabs: Summary, Maps, Stations, Coherence, ENSO, Water, Methods)
      assets/app.js         all interaction (no build step, no frameworks)
      assets/style.css
      assets/plotly.min.js  copied from the installed Python plotly package (no CDN)
      data/*.js             precomputed data, one global (window.VIP) per file
      data/stations/*.js    per-station series, loaded on demand
      data/csv/*.csv        the main tables, for download
      figures/*.png         the static figures (newspaper maps etc.)

Data are written as small JavaScript files instead of JSON so the page also works from file://
(browsers block fetch() of local files). Nothing is computed in the browser except selection,
sorting and a one-predictor least-squares line.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import shutil
from importlib import resources
from pathlib import Path

import numpy as np
import pandas as pd

from . import indices as idx_mod
from .config import Config
from .domain import VI_REGIONS

log = logging.getLogger(__name__)

PRECIP_MAP_METRICS = [  # metric, label, unit, family
    ("total_focus", "{f} total", "mm"), ("total_window", "{w} total", "mm"),
    ("driest30_mm", "Driest 30 days", "mm"),
    ("driest45_mm", "Driest 45 days", "mm"), ("n_wet_scaled", "Wet days", "days"),
    ("sdii", "Wet-day intensity", "mm/day"), ("spell_max_win", "Longest dry spell", "days"),
    ("frac_dry", "Fraction of days dry", ""), ("n_spells_ge7", "Dry spells ≥ 7 days", ""),
    ("half_days", "Days to half the typical total", "days"), ("max_daily", "Wettest day", "mm"),
    ("n_heavy_p95", "Heavy-precipitation days", "days"), ("a_N", "Log anomaly: frequency", ""),
    ("a_I", "Log anomaly: intensity", ""),
]
STATION_SERIES = ["total_window", "total_focus", "driest30_mm", "n_wet_scaled", "sdii", "spell_max_win"]
TEMP_VARS = {"tmax": "Daily maximum", "tmin": "Daily minimum", "dtr": "Diurnal range"}
WATER_CATS = ["Lowest since {b}", "2nd or 3rd lowest", "Among the lowest quarter", "Near typical (middle half)",
              "Higher than usual"]
ENSO_METRIC_LABELS = {
    "total_window": "{w} precipitation", "total_focus": "{f} precipitation",
    "n_wet_scaled": "Wet days", "sdii": "Wet-day intensity", "spell_max_win": "Longest dry spell",
    "driest30_mm": "Driest 30-day total", "tmax_focus": "{f} Tmax", "tmin_focus": "{f} Tmin", "dtr_focus": "{f} diurnal range",
    "tmax_window": "{w} Tmax", "tmin_window": "{w} Tmin", "dtr_window": "{w} diurnal range",
    "flow_focus": "{f} river flow", "flow_window": "{w} river flow",
}


# ------------------------------------------------------------------ helpers
def _clean(o):
    """Recursively replace NaN/inf with None, numpy scalars with Python, round floats."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return [_clean(v) for v in o.tolist()]
    if isinstance(o, (np.bool_, bool)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        f = float(o)
        if not math.isfinite(f):
            return None
        return round(f, 4) if abs(f) < 1e4 else round(f, 1)
    if isinstance(o, (pd.Timestamp, dt.date)):
        return o.isoformat()[:10]
    if o is pd.NA or o is pd.NaT:
        return None
    return o


def _write_js(path: Path, key: str, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    txt = f"window.VIP=window.VIP||{{}};VIP[{json.dumps(key)}]=" + \
        json.dumps(_clean(obj), separators=(",", ":"), ensure_ascii=False, allow_nan=False) + ";\n"
    path.write_text(txt, encoding="utf-8")
    return len(txt)


def _cols(df: pd.DataFrame, cols: list[str]) -> dict:
    """Column-oriented export (compact)."""
    return {c: df[c].tolist() if c in df else [None] * len(df) for c in cols}


def _simplify(lines: list, tol: float = 0.006, nd: int = 3) -> list:
    out = []
    for ln in lines or []:
        pts = np.asarray(ln, float)
        if len(pts) < 3:
            continue
        keep = [0]
        for i in range(1, len(pts) - 1):
            if abs(pts[i, 0] - pts[keep[-1], 0]) + abs(pts[i, 1] - pts[keep[-1], 1]) >= tol:
                keep.append(i)
        keep.append(len(pts) - 1)
        p = np.round(pts[keep], nd)
        if len(p) >= 3:
            out.append(p.tolist())
    return out


def _basemap(cfg: Config, bbox) -> dict:
    from .geo import load_basemap

    try:
        bm = load_basemap(cfg, bbox=list(bbox), pad=0.3)
    except Exception as ex:
        log.warning("basemap unavailable (%s)", ex)
        bm = None
    if not bm:
        return {"land": [], "coast": [], "bbox": list(bbox)}
    return {"land": _simplify(bm.get("land")), "coast": _simplify(bm.get("coast")), "bbox": list(bbox)}


def _water_cat(rank, n) -> int | None:
    if rank is None or not np.isfinite(rank):
        return None
    if rank <= 1:
        return 0
    if rank <= 3.5:
        return 1
    p = (rank - 0.5) / n
    return 2 if p <= 0.25 else 3 if p < 0.75 else 4


def unique_names(names, ids, what: str = "stations") -> list[str]:
    """Display names that are unique within one list. Different stations can share a name
    (e.g. two COWICHAN LAKE gauges or a station and its replacement); a shared name gets the
    station ID appended, so drop-downs, bar charts (which merge equal labels) and tables can
    tell them apart. Logged so the clash is visible."""
    names, ids = [str(n) for n in names], [str(i) for i in ids]
    count: dict[str, int] = {}
    for n in names:
        count[n] = count.get(n, 0) + 1
    out = [f"{n} ({i})" if count[n] > 1 else n for n, i in zip(names, ids)]
    dup = sorted({n for n in names if count[n] > 1})
    if dup:
        log.info("%s with the same name, ID appended: %s", what, "; ".join(dup))
    return out


# ------------------------------------------------------------------ guide (docs/GUIDE.md)
def _inline(t: str) -> str:
    import html as H
    import re

    t = H.escape(t, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![*\w])\*([^*]+)\*(?!\w)", r"<i>\1</i>", t)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', t)


def guide(md: str) -> tuple[str, dict[str, str]]:
    """Minimal Markdown -> HTML for docs/GUIDE.md (headings, paragraphs, '-' lists, **bold**, *italic*,
    `code`, [links](https://...)). Returns (html, help) where help maps each '{#key}' heading to the
    plain text of its first paragraph (the short explanations shown next to measures)."""
    import re

    out, helps, para, items = [], {}, [], []
    key_wait = None

    def flush():
        nonlocal para, items, key_wait
        if para:
            text = " ".join(para)
            out.append(f"<p>{_inline(text)}</p>")
            if key_wait:
                helps[key_wait] = re.sub(r"[`*]", "", text)
                key_wait = None
            para = []
        if items:
            out.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>")
            items = []

    for line in md.splitlines():
        m = re.match(r"^(#{1,4})\s+(.*?)\s*(?:\{#([\w-]+)\})?\s*$", line)
        if m:
            flush()
            lvl, title, key = len(m.group(1)), m.group(2), m.group(3)
            lvl = min(lvl + 1, 4)  # page h1 is the site title
            out.append(f'<h{lvl}{f" id=g-{key}" if key else ""}>{_inline(title)}</h{lvl}>')
            key_wait = key
        elif re.match(r"^\s*-\s+", line):
            if para:
                flush()
            items.append(re.sub(r"^\s*-\s+", "", line))
        elif line.strip() == "":
            flush()
        elif items and line.startswith("  "):
            items[-1] += " " + line.strip()
        else:
            para.append(line.strip())
    flush()
    return "\n".join(out), helps


def _read(p: Path, **kw) -> pd.DataFrame | None:
    if not p.exists():
        return None
    return pd.read_parquet(p) if p.suffix == ".parquet" else pd.read_csv(p, **kw)


# ------------------------------------------------------------------ builders
class SiteBuilder:
    def __init__(self, cfg: Config, out: Path | None = None, synthetic: bool = False):
        self.cfg, self.synthetic = cfg, synthetic
        self.out = Path(out) if out else cfg.out_dir / "site"
        self.t, self.pdir = cfg.tables_dir, cfg.data_dir / "processed"
        e = cfg.end_date
        self.fmt = {"d": e.day, "e": cfg.end_label, "f": cfg.focus_label, "w": cfg.window_label}  # {f} focus, {w} window
        self.sizes: dict[str, int] = {}
        # appended to every data/asset URL (?v=...) so browsers and web caches fetch the new files after a rebuild
        self.build_id = dt.datetime.now().strftime("%Y%m%d%H%M%S")
        self.stale: dict = {}
        self.have: dict[str, bool] = {}

    def lab(self, s: str) -> str:
        return s.format(**self.fmt)

    def js(self, name: str, key: str, obj) -> None:
        self.sizes[name] = _write_js(self.out / "data" / name, key, obj)

    # ---- precipitation
    def precip(self) -> dict | None:
        an = _read(self.t / f"anomalies_{self.cfg.target_year}_long.parquet")
        units = _read(self.t / "units.parquet")
        if an is None or units is None:
            return None
        units = units[units["tier"].isin([1, 2])].copy()
        units["region"] = units["region"].astype(str)
        units = units.sort_values(["region", "name"])
        units["name"] = units["name"].str.replace(" (composite)", "", regex=False).str.title()
        units["name"] = unique_names(units["name"], units["unit_id"], "precipitation stations")
        ids = units["unit_id"].tolist()
        pos = {u: i for i, u in enumerate(ids)}
        vals = {}
        for (metric, thr), g in an.groupby(["metric", "threshold"]):
            g = g[g["unit_id"].isin(pos)].set_index("unit_id").reindex(ids)
            vals[f"{metric}|{thr:g}"] = _cols(g.reset_index(), ["value", "baseline_median", "pct_of_median",
                                                                 "diff_from_median", "rank_dry", "n_years", "pctl",
                                                                 "spi", "rp_emp", "rp_fit", "record_dry", "lower_bound"])
        dd = an.drop_duplicates("metric").set_index("metric")
        metrics = [{"key": m, "label": self.lab(lbl), "unit": u,
                    "dry": str(dd.loc[m, "dry_direction"]) if m in dd.index else "low",
                    "family": str(dd.loc[m, "family"]) if m in dd.index else ""}
                   for m, lbl, u in PRECIP_MAP_METRICS if m in dd.index]
        out = {"units": _cols(units, ["unit_id", "name", "region", "lon", "lat", "elev_m", "tier", "status", "kind",
                                      "members", "first_valid_year"]),
               "metrics": metrics, "values": vals, "thresholds": self.cfg.wet_thresholds}
        self.js("precip.js", "precip", out)
        self._csv(an, "precip_anomalies_long.csv")
        return out

    # ---- temperature
    def temperature(self) -> dict | None:
        an = _read(self.t / f"temperature_anomalies_{self.cfg.target_year}.csv", dtype={"unit_id": str})
        if an is None or an.empty:
            return None
        u = an.drop_duplicates("unit_id")[["unit_id", "name", "region", "lon", "lat", "elev_m", "kind"]].copy()
        u["name"] = u["name"].str.replace(" (composite)", "", regex=False).str.title()
        u["name"] = unique_names(u["name"], u["unit_id"], "temperature stations")
        u = u.sort_values(["region", "name"])
        ids = u["unit_id"].tolist()
        vals = {}
        for (v, per), g in an.groupby(["var", "period"]):
            g = g.set_index("unit_id").reindex(ids).reset_index()
            vals[f"{v}|{per}"] = _cols(g, ["value", "base_mean", "anom", "z", "rank_high", "rank_low", "n_years", "pctl",
                                           "record_high", "record_low", "tier"])
        out = {"units": _cols(u, ["unit_id", "name", "region", "lon", "lat", "elev_m", "kind"]), "values": vals,
               "vars": TEMP_VARS}
        self.js("temp.js", "temp", out)
        self._csv(an, "temperature_anomalies.csv")
        return out

    # ---- water
    def water(self) -> dict | None:
        r = _read(self.pdir / "hydro_ranks.parquet")
        if r is None or r.empty:
            return None
        r = r.copy()
        b0 = int(r["baseline_start"].iloc[0]) if "baseline_start" in r else 1985
        r["cat"] = [_water_cat(a, b) for a, b in zip(r["focus_rank_base"], r["focus_n_base"])]
        r["regulated"] = ~r["regulation"].astype(str).str.startswith("natural")
        from .plots.water_map import short_name

        r["short"] = unique_names(r["name"].map(short_name), r["station"], "gauges")
        r = r.sort_values("lat", ascending=False)
        cols = ["station", "name", "short", "lon", "lat", "param", "regulated", "regulation", "regulation_note", "rhbn",
                "area_km2", "first_year", "cat", "focus_provisional_days"]
        for per in ("focus", "window", "last7"):
            cols += [f"{per}_value", f"{per}_rank_base", f"{per}_n_base", f"{per}_median_base", f"{per}_pct_median_base",
                     f"{per}_diff_median_base", f"{per}_rank_rec", f"{per}_n_rec", f"{per}_last_lower_year"]
        out = {"baseline_start": b0, "cats": [c.format(b=b0) for c in WATER_CATS], "rows": _cols(r, cols)}
        self.js("water.js", "water", out)
        self._csv(r.drop(columns=["short"]), "water_ranks.csv")
        return out

    # ---- ENSO
    def enso(self) -> dict | None:
        d = self.pdir / "enso"
        if not (d / "summary.json").exists():
            return None
        summ = json.loads((d / "summary.json").read_text())
        seas = _read(self.pdir / "indices_seasonal.parquet")
        series = {}
        if seas is not None:
            for (name, s), g in seas.groupby(["index", "season"]):
                g = g[g["year"] >= 1950].sort_values("year")
                series[f"{name}|{s}"] = {"years": g["year"].tolist(), "values": g["value"].round(3).tolist()}
        reg = _read(d / "regional_series.parquet")
        regional = {}
        if reg is not None:
            for (rec, region, m), g in reg.groupby(["record", "region", "metric"]):
                g = g.sort_values("year")
                regional[f"{rec}|{region}|{m}"] = {"years": g["year"].tolist(), "z": g["z"].round(3).tolist(),
                                                   "n_units": g["n_units"].tolist()}
        grid = _read(d / "grid.parquet")
        regr = _read(d / "regressions.parquet")
        comp = _read(d / "composites.parquet")
        smap = _read(d / "station_maps.parquet")
        if smap is not None and len(smap):
            smap = smap.copy()
            smap["name"] = smap["name"].fillna(smap["unit_id"]).astype(str).str.title()
            for rec, g in smap.groupby("record"):  # unique within each record's map
                st = g.drop_duplicates("unit_id")
                m = dict(zip(st["unit_id"], unique_names(st["name"], st["unit_id"], f"ENSO {rec} stations")))
                smap.loc[g.index, "name"] = g["unit_id"].map(m)
        an = _read(d / "analogs.parquet")
        ah = _read(d / "ahccd_check.parquet")
        metrics = sorted(set(reg["metric"])) if reg is not None else []
        out = {
            "summary": summ, "index_series": series, "regional": regional,
            "index_labels": {k: idx_mod.LABELS.get(k, k) for k in idx_mod.ENSO_INDICES + ["pdo", "pna"]},
            "metric_labels": {m: self.lab(ENSO_METRIC_LABELS.get(m, m)) for m in metrics},
            "seasons": [x for x in idx_mod.seasons_for(self.cfg) if seas is None or x in set(seas["season"])],
            "grid": _cols(grid, ["record", "region", "metric", "index", "season", "n", "rho", "rho_lo", "rho_hi",
                                 "p_two", "p_neg", "q_bh", "family", "year_first", "year_last"]) if grid is not None else None,
            "regressions": regr.to_dict("records") if regr is not None else [],
            "composites": comp.to_dict("records") if comp is not None else [],
            "station_maps": _cols(smap, ["record", "unit_id", "metric", "name", "lon", "lat", "rho", "p_two", "fdr_sig",
                                         "p_fdr_threshold", "field_significant", "n", "z_target"]) if smap is not None else None,
            "analogs": an.to_dict("records") if an is not None else [],
            "ahccd": ah.to_dict("records") if ah is not None else [],
            "class_rule": (lambda S: f"{S['class_index'].upper()} {S['class_season']} ± {S['class_threshold']:g} °C")(
                __import__("vi_precip.enso_stats", fromlist=["settings"]).settings(self.cfg)),
        }
        self.js("enso.js", "enso", out)
        for k, df in (("enso_grid.csv", grid), ("enso_regressions.csv", regr), ("enso_composites.csv", comp),
                      ("enso_station_correlations.csv", smap), ("enso_analogs.csv", an), ("enso_regional_series.csv", reg)):
            if df is not None:
                self._csv(df, k)
        if seas is not None:
            self._csv(seas, "climate_indices_seasonal.csv")
        return out

    # ---- per-station files
    def stations(self, precip: dict | None) -> int:
        if not precip:
            return 0
        from .plots.brief import _cumulative

        met = _read(self.t / "metrics_unit_year.parquet")
        tst = _read(self.t / "temperature_unit_year.csv", dtype={"unit_id": str})
        y, end = self.cfg.target_year, self.cfg.end_date
        base = self.cfg.baseline_years
        proc = self.pdir / "daily"
        n = 0
        for uid in precip["units"]["unit_id"]:
            m = met[met["unit_id"] == uid]
            rec: dict = {"unit_id": uid, "series": {}}
            for thr, g in m.groupby("threshold"):
                g = g.sort_values("year")
                s = {"years": g["year"].tolist()}
                for c in STATION_SERIES:
                    if c not in g:
                        continue
                    vcol = {"total_window": "valid_total_window", "total_focus": "valid_total_focus",
                            "driest30_mm": "valid_driest30"}.get(c, "valid_daily")
                    v = g[c].where(g[vcol].astype(bool)) if vcol in g else g[c]
                    s[c] = v.round(2).tolist()
                for nd in (30, 45):  # dates of each year's driest N-day stretch (for hover text)
                    if f"driest{nd}_start" in g:
                        s[f"driest{nd}_dates"] = [f"{a[5:]}–{b[5:]}" if isinstance(a, str) and isinstance(b, str) else None
                                                  for a, b in zip(g[f"driest{nd}_start"], g[f"driest{nd}_end"])]
                rec["series"][f"{thr:g}"] = s
            if tst is not None:
                def tser(tid):
                    tg = tst[tst["unit_id"] == tid]
                    if tg.empty:
                        return None
                    ts = {}
                    for per in ("focus", "window"):
                        q = tg[tg["period"] == per].sort_values("year")
                        ts[per] = {"years": q["year"].tolist(),
                                   **{v: q[f"{v}_mean"].where(q[f"{v}_valid"].astype(bool)).round(2).tolist()
                                      for v in TEMP_VARS}}
                    return ts if any(x is not None for x in ts["focus"]["tmax"]) else None

                ts = tser(uid)
                if ts:
                    rec["temp"] = ts
                elif uid.startswith("C_"):
                    # A precipitation composite that is not joined for temperature (instrument step at the ID
                    # change): show each member's own record separately instead of one spliced series.
                    mem = str(precip["units"]["members"][precip["units"]["unit_id"].index(uid)] or "").split(";")
                    parts = [{"id": m, **t} for m in mem if (t := tser(m))]
                    if parts:
                        rec["temp_members"] = parts
            p = proc / f"{uid}.parquet"
            if p.exists():
                rec["cumulative"] = self._curves(pd.read_parquet(p), _cumulative)
            _write_js(self.out / "data" / "stations" / f"{uid}.js", f"st_{uid}", rec)
            n += 1
        return n

    def _curves(self, d: pd.DataFrame, cumulative) -> dict:
        """Accumulation curves for one station (option B): from the season start (context, when it is
        earlier than the period start) and from the period start, each with the reference-year
        percentiles and the target year; plus the daily values over the whole span. Day offsets of the
        period and focus starts let the page shade them."""
        cfg, y = self.cfg, self.cfg.target_year
        season, period = cfg.season_period, cfg.periods["window"]
        s0, e0 = season.bounds(y)
        out = {"start": s0.isoformat(), "ndays": (e0 - s0).days + 1,
               "period_offset": (cfg.start_date - s0).days,
               "focus": [(cfg.focus_start - s0).days, (cfg.focus_end - s0).days] if cfg.has_focus else None}
        for key, P in (("season", season), ("period", period)):
            if key == "season" and out["period_offset"] == 0:
                continue  # no context before the period: one set of curves
            a, b = P.bounds(y)
            nd = (b - a).days + 1
            curves = []
            for yy in cfg.baseline_years:
                c, miss = cumulative(d, yy, P)
                if len(c) == nd and miss <= 2:
                    curves.append(c)
            c, miss = cumulative(d, y, P)
            q: dict = {"n_years": len(curves)}
            if curves:
                A = np.vstack(curves)
                q |= {"p10": np.percentile(A, 10, axis=0).round(1), "p50": np.median(A, axis=0).round(1),
                      "p90": np.percentile(A, 90, axis=0).round(1), "min": A.min(axis=0).round(1),
                      "max": A.max(axis=0).round(1)}
            if len(c):
                q["target"] = np.round(c, 1)
                q["target_missing"] = int(miss)
            out[key] = q
        dd = d.loc[pd.Timestamp(s0):pd.Timestamp(e0)]
        out["daily"] = dd["precip"].round(1).tolist()
        out["daily_status"] = dd["status"].astype(str).tolist() if "status" in dd else []
        return out

    # ---- headline numbers (public summary)
    def headline(self, precip, temp, water, enso) -> dict:
        h: dict = {}
        if precip:
            st = pd.DataFrame(precip["units"])
            fin = (st["status"] == "final").to_numpy()
            thr = f"{self.cfg.wet_thresholds[0]:g}"

            def arr(metric, field):  # values for final stations (NaN where the measure is missing)
                v = precip["values"].get(f"{metric}|{thr}", {}).get(field)
                a = np.array([np.nan if x is None else x for x in v], float) if v else np.full(len(fin), np.nan)
                return a[fin]

            o, orank, on = arr("total_focus", "pct_of_median"), arr("total_focus", "rank_dry"), arr("total_focus", "n_years")
            w, wrank, nw = arr("total_window", "pct_of_median"), arr("total_window", "rank_dry"), arr("total_window", "n_years")
            rp = arr("total_window", "rp_fit")
            isvi = st["region"].isin(VI_REGIONS).to_numpy()[fin]
            h["precip"] = {
                "n": int(fin.sum()), "n_years": int(np.nanmax(nw)) if np.isfinite(nw).any() else None,
                "focus_pct_median": float(np.nanmedian(o)) if len(o) else None,
                "focus_pct_median_vi": float(np.nanmedian(o[isvi])) if isvi.any() else None,
                "focus_top3": int(np.nansum(orank <= 3)), "focus_driest": int(np.nansum(orank <= 1)),
                "window_pct_median_vi": float(np.nanmedian(w[isvi])) if isvi.any() and len(w) else None,
                "window_pct_median": float(np.nanmedian(w)) if len(w) else None,
                "window_rank_median": float(np.nanmedian(wrank)) if len(wrank) else None,
                "window_top3": int(np.nansum(wrank <= 3)),
                "window_rp_median": float(np.nanmedian(rp)) if np.isfinite(rp).any() else None,
                "wet_days": float(np.nanmedian(arr("n_wet_scaled", "value"))) if len(arr("n_wet_scaled", "value")) else None,
                "wet_days_typical": float(np.nanmedian(arr("n_wet_scaled", "baseline_median"))) if len(arr("n_wet_scaled", "value")) else None,
            }
        if temp:
            v = temp["values"].get("tmax|focus")
            if v:
                a = np.array([np.nan if x is None else x for x in v["anom"]], float)
                r = np.array([np.nan if x is None else x for x in v["rank_high"]], float)
                pc = np.array([np.nan if x is None else x for x in v.get("pctl", [])], float)
                h["temp"] = {"n": int(np.isfinite(a).sum()), "tmax_anom": float(np.nanmedian(a)),
                             "tmax_above_median": int(np.nansum(pc > 50)) if len(pc) else None,
                             "tmax_warmer": int(np.nansum(a > 0)), "tmax_top3": int(np.nansum(r <= 3))}
                t2 = temp["values"].get("tmin|focus")
                if t2:
                    h["temp"]["tmin_anom"] = float(np.nanmedian([np.nan if x is None else x for x in t2["anom"]]))
        if water:
            rr = pd.DataFrame(water["rows"])
            fl = rr[rr["param"] == "flow"]
            h["water"] = {"n": len(rr), "n_lowest": int((rr["cat"] == 0).sum()), "n_top3": int((rr["cat"] <= 1).sum()),
                          "n_low_quarter": int((rr["cat"] <= 2).sum()),
                          "flow_pct_median": float(fl["focus_pct_median_base"].median()) if len(fl) else None,
                          "baseline_start": water["baseline_start"]}
        if enso:
            s = enso["summary"]
            h["enso"] = {"index": s["target_index"], "primary": s["primary"], "state": self.enso_state()}
            rg = [r for r in enso["regressions"] if r.get("model") == "enso" and r.get("region") in ("island",)
                  and r.get("metric") == "total_window"]
            h["enso"]["expected"] = {r["record"]: {k: r.get(k) for k in ("target_expected", "target_lo90", "target_hi90",
                                                                           "target_observed", "target_rp_cond",
                                                                           "target_rp_uncond", "r2")} for r in rg}
        return h

    def enso_state(self) -> dict | None:
        """Strength from the latest 3-month mean Nino 3.4 (ONI-style thresholds) and the 3-month change."""
        m = _read(self.pdir / "indices_monthly.parquet")
        if m is None:
            return None
        g = m[m["index"] == "nino34"].sort_values(["year", "month"])
        if len(g) < 6:
            return None
        v = g["value"].to_numpy(float)
        last3, prev = float(v[-3:].mean()), float(v[-4])
        y, mo = int(g["year"].iloc[-1]), int(g["month"].iloc[-1])
        a = abs(last3)
        phase = "El Niño" if last3 >= 0.5 else "La Niña" if last3 <= -0.5 else "Neutral"
        strength = None if phase == "Neutral" else \
            "very strong" if a >= 2.0 else "strong" if a >= 1.5 else "moderate" if a >= 1.0 else "weak"
        d = float(v[-1] - prev)  # latest month minus three months earlier
        towards = d if last3 >= 0 else -d  # positive = moving away from zero
        if phase == "Neutral":
            trend = "warming" if d >= 0.3 else "cooling" if d <= -0.3 else "steady"
        else:
            trend = "strengthening" if towards >= 0.3 else "weakening" if towards <= -0.3 else "steady"
        mon = dt.date(y, mo, 1).strftime("%b")
        return {"phase": phase, "strength": strength, "trend": trend, "last3": last3, "latest": float(v[-1]),
                "change3": d, "latest_month": f"{mon} {y}",
                "months3": "–".join(dt.date(int(r.year), int(r.month), 1).strftime("%b") for r in g.tail(3).itertuples()),
                "rule": "strength from the latest 3-month mean Niño 3.4 (weak 0.5, moderate 1.0, strong 1.5, very strong "
                        "2.0 °C); trend from the latest month minus three months earlier (±0.3 °C)"}

    def regions(self, bm: dict) -> dict:
        """Region of every land cell on a 0.025° grid (exact: uses the same assignment as the analysis)."""
        from matplotlib.path import Path as MplPath

        dom = self.cfg.spatial
        x0, y0, x1, y1 = dom.bbox
        step = 0.025
        xs = np.round(np.arange(x0, x1 + step / 2, step), 4)
        ys = np.round(np.arange(y0, y1 + step / 2, step), 4)
        X, Y = np.meshgrid(xs, ys)
        names = np.asarray(dom.assign(X.ravel(), Y.ravel()), dtype=object)
        if bm.get("land"):
            land = np.zeros(X.size, bool)
            pts = np.column_stack([X.ravel(), Y.ravel()])
            for ring in bm["land"]:
                r = np.asarray(ring)
                if len(r) < 3 or r[:, 0].max() < x0 or r[:, 0].min() > x1 or r[:, 1].max() < y0 or r[:, 1].min() > y1:
                    continue
                land |= MplPath(r).contains_points(pts)
            names[~land] = None
        regs = dom.region_names
        # label placement: defaults for the south-coast regions, overridable in config site.region_labels
        label_pos = {"Gulf Islands": {"lon": -123.33, "lat": 49.06, "angle": 38},
                     "Sea-to-Sky": {"lon": -122.98, "lat": 50.02}} if dom.name == "south_coast" else {}
        label_pos |= (self.cfg.raw.get("site") or {}).get("region_labels") or {}
        code = {r: i for i, r in enumerate(regs)}
        z = np.array([code.get(n, -1) if n is not None else -1 for n in names]).reshape(X.shape)
        labels = []
        for i, r in enumerate(regs):
            hit = z == i
            if hit.any():
                lab = {"region": r, "lon": float(np.median(X[hit])), "lat": float(np.median(Y[hit])), "angle": 0,
                       "n_cells": int(hit.sum())}
                lab |= {k: v for k, v in (label_pos.get(r) or {}).items() if k in ("lon", "lat", "angle")}
                labels.append(lab)
        zz = [[None if v < 0 else int(v) for v in row] for row in z]
        return {"x": xs.tolist(), "y": ys.tolist(), "z": zz, "names": regs, "labels": labels,
                "land_masked": bool(bm.get("land"))}

    def _csv(self, df: pd.DataFrame, name: str) -> None:
        p = self.out / "data" / "csv" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(p, index=False)

    def assets(self) -> None:
        a = self.out / "assets"
        a.mkdir(parents=True, exist_ok=True)
        src = resources.files("vi_precip") / "site_assets"
        for f in ("app.js", "style.css"):
            (a / f).write_text((src / f).read_text(encoding="utf-8"), encoding="utf-8")
        for f in ("logo_uvic_geog_navy.png", "logo_uvic_geog_blue.png"):
            if (src / f).is_file():
                (a / f).write_bytes((src / f).read_bytes())
        html = (src / "index.html").read_text(encoding="utf-8")
        S = self.site_text()
        for k, v in {"TITLE": self.title(), "MAIN": S["title"], "TAGLINE": S["tagline"], "FEATURE": S["feature"],
                     "AUTHOR": S["author"], "AFFIL": S["affiliation"], "EMAIL": S["email"], "V": self.build_id}.items():
            html = html.replace("{{" + k + "}}", v)
        (self.out / "index.html").write_text(html, encoding="utf-8")
        pj = a / "plotly.min.js"
        if not pj.exists() or pj.stat().st_size < 1_000_000:
            try:
                import plotly

                shutil.copy(Path(plotly.__file__).parent / "package_data" / "plotly.min.js", pj)
            except Exception as ex:
                raise SystemExit("The dashboard needs plotly.min.js: `pip install plotly` (it is copied from the "
                                 f"package; nothing is loaded from a CDN). ({ex})")
        figs = self.out / "figures"
        figs.mkdir(exist_ok=True)
        for p in list(self.cfg.figures_dir.glob("water_ranks_*.png")) + list((self.cfg.out_dir / "brief" / "figures").glob("*.png")):
            shutil.copy(p, figs / p.name)

    def site_text(self) -> dict:
        import html as H

        d = {"title": "South Coast Climate Explorer",
             "tagline": "Temperature, precipitation and river flow in coastal British Columbia, with ENSO",
             # the heading over the Summary page; placeholders: {start} {end} {period} {focus} {year}
             "feature": "Southwest BC temperature and precipitation: amounts, trends and rankings, {period}",
             "author": "David E Atkinson",
             "affiliation": "Dept of Geography, University of Victoria", "email": "datkinso@uvic.ca"}
        d |= {k: str(v) for k, v in (self.cfg.raw.get("site") or {}).items() if k in d}
        c = self.cfg
        lab = lambda x: f"{x:%b} {x.day}, {x.year}"
        d["feature"] = d["feature"].format(year=c.season_label(c.target_year), start=lab(c.start_date),
                                           end=lab(c.end_date), period=c.period_label_years, focus=c.focus_label)
        return {k: H.escape(v) for k, v in d.items()}

    def title(self) -> str:
        S = self.site_text()
        return f"{S['title']} · {S['feature']}"

    def build(self) -> Path:
        # Refuse to mix dates: every stage's recorded end date / focus start / baseline must match
        # the current configuration (config.yaml, then any --end-date / --focus-start switches).
        from .config import stale_stages

        stale = stale_stages(self.cfg)
        if stale:
            lines = [f"  {st}: " + ", ".join(f"{k} {a} (now {b})" for k, (a, b) in d.items()) for st, d in stale.items()]
            msg = ("These stages were last run with different dates than the current configuration:\n" + "\n".join(lines) +
                   "\nRerun them (python run.py all, or the stages listed) before building the site.")
            if not self.cfg.raw.get("site", {}).get("allow_stale", False):
                raise SystemExit(msg)
            log.warning(msg)
        self.stale = stale
        self.out.mkdir(parents=True, exist_ok=True)
        for sub in ("data/stations", "data/csv"):
            shutil.rmtree(self.out / sub, ignore_errors=True)
        precip = self.precip()
        temp = self.temperature()
        water = self.water()
        enso = self.enso()
        n_st = self.stations(precip)
        vint = {}
        vp = self.cfg.out_dir / "data_vintage.json"
        if vp.exists():
            vint = json.loads(vp.read_text())
        e = self.cfg.end_date
        sc_bbox = self.cfg.raw["domain"]["bbox"] if self.cfg.raw["domain"].get("spec", "south_coast") == "south_coast" \
            else self.cfg.spatial.bbox
        bms = {"precip": _basemap(self.cfg, sc_bbox)}
        if water:
            rr = pd.DataFrame(water["rows"])
            bms["water"] = _basemap(self.cfg, [rr["lon"].min() - 0.3, rr["lat"].min() - 0.15,
                                               rr["lon"].max() + 0.3, rr["lat"].max() + 0.15])
        if enso and enso.get("station_maps"):
            sm = pd.DataFrame(enso["station_maps"])
            bms["enso"] = _basemap(self.cfg, [sm["lon"].min() - 0.5, sm["lat"].min() - 0.3,
                                              sm["lon"].max() + 0.5, sm["lat"].max() + 0.3])
        meta = {
            "title": self.title(), "regions_grid": self.regions(bms["precip"]), "stale": self.stale, "build_id": self.build_id,
            "domain_desc": (self.cfg.raw.get("site") or {}).get("domain_desc",
                "Vancouver Island, the Gulf Islands, the Sunshine Coast, Sea-to-Sky to Whistler and the Lower Mainland to Hope"),
            "water_desc": (self.cfg.raw.get("site") or {}).get("water_desc",
                "south and central Vancouver Island (south of 49.8° N)"), "target_year": self.cfg.target_year, "end_date": e.isoformat(),
            # all date labels come from Config (config.yaml, then --start-date / --end-date / --focus-*)
            "end_label": self.cfg.end_label, "focus_label": self.cfg.focus_label, "focus_label_long": self.cfg.focus_label_long,
            "window_label": self.cfg.window_label, "window_label_long": self.cfg.window_label_long,
            "period_label_years": self.cfg.period_label_years,
            "window_start": self.cfg.start_date.isoformat(), "window_start_label": self.cfg.window_start_label,
            "season_start": self.cfg.season_start.isoformat(), "season_start_label": self.cfg.season_start_label,
            "focus_start": self.cfg.focus_start.isoformat(), "focus_end": self.cfg.focus_end.isoformat(),
            "has_focus": self.cfg.has_focus, "crosses_year": self.cfg.crosses_year,
            "season_labels": {str(y): self.cfg.season_label(y) for y in range(1950, self.cfg.target_year + 1)},
            "target_label": self.cfg.season_label(self.cfg.target_year),
            "baseline": list(self.cfg.baseline), "thresholds": self.cfg.wet_thresholds,
            "regions": self.cfg.spatial.region_names, "vi_regions": VI_REGIONS,
            "built": dt.datetime.now().isoformat(timespec="minutes"), "vintage": vint, "synthetic": self.synthetic,
            "have": {"precip": bool(precip), "temp": bool(temp), "water": bool(water), "enso": bool(enso)},
            "n_station_files": n_st, "headline": self.headline(precip, temp, water, enso), "basemaps": bms,
            "figures": sorted(p.name for p in (self.out / "figures").glob("*.png")) if (self.out / "figures").exists() else [],
            "csv": sorted(p.name for p in (self.out / "data" / "csv").glob("*.csv")),
        }
        gp = self.cfg.root / "docs" / "GUIDE.md"
        if gp.exists():
            meta["guide_html"], meta["help"] = guide(gp.read_text(encoding="utf-8"))
        else:
            meta["guide_html"], meta["help"] = "", {}
        self.assets()
        meta["figures"] = sorted(p.name for p in (self.out / "figures").glob("*.png"))
        self.js("meta.js", "meta", meta)
        tot = sum(self.sizes.values())
        print(f"\nDashboard: {self.out / 'index.html'}  ({n_st} station files; data {tot / 1e6:.1f} MB; "
              f"components: {', '.join(k for k, v in meta['have'].items() if v) or 'none'})")
        return self.out / "index.html"


def run(cfg: Config, out: Path | None = None, synthetic: bool = False) -> Path:
    return SiteBuilder(cfg, out, synthetic).build()
