import json
import re

from buildall import build_all

from vi_precip import site


def _load(p):
    txt = p.read_text()
    m = re.match(r"window\.VIP=window\.VIP\|\|\{\};VIP\[\"(\w+)\"\]=(.*);\n$", txt, re.S)
    assert m, p
    return json.loads(m.group(2))


def test_site_build(cfg, tmp_path):
    build_all(cfg)
    out = tmp_path / "site"
    idx = site.run(cfg, out=out, synthetic=True)
    assert idx.exists() and (out / "assets" / "plotly.min.js").stat().st_size > 1_000_000
    meta = _load(out / "data" / "meta.js")
    assert all(meta["have"].values()) and meta["synthetic"]
    assert meta["headline"]["precip"]["n"] > 0 and "enso" in meta["headline"]
    pr = _load(out / "data" / "precip.js")
    assert "total_focus|1" in pr["values"] and len(pr["values"]["total_focus|1"]["value"]) == len(pr["units"]["unit_id"])
    st = list((out / "data" / "stations").glob("*.js"))
    assert len(st) == len(pr["units"]["unit_id"])
    one = _load(st[0])
    q = one["cumulative"]
    assert len(q["period"]["p50"]) == q["ndays"] and q["period_offset"] == 0 and "season" not in q  # Sep 1 = season start
    assert q["focus"] == [30, 55]  # Oct 1..Oct 26 shaded
    en = _load(out / "data" / "enso.js")
    assert en["grid"]["rho"] and en["summary"]["primary"]["short"]
    assert (out / "data" / "csv" / "enso_grid.csv").exists()
    assert "NaN" not in (out / "data" / "enso.js").read_text()


def test_composite_station_shows_member_temperatures(cfg, tmp_path):
    build_all(cfg)
    out = tmp_path / "site"
    site.run(cfg, out=out, synthetic=True)
    comp = _load(out / "data" / "stations" / "C_1021830.js")  # joined for precipitation, not for temperature
    assert "temp" not in comp and [m["id"] for m in comp["temp_members"]] == ["1021830", "1021831"]
    plain = _load(out / "data" / "stations" / "1018610.js")
    assert any(v is not None for v in plain["temp"]["focus"]["tmax"])


def test_unique_names():
    assert site.unique_names(["Cowichan Lake", "Tofino", "Cowichan Lake"], ["1012040", "1038205", "1012055"]) == \
        ["Cowichan Lake (1012040)", "Tofino", "Cowichan Lake (1012055)"]


def test_guide_markdown_and_help():
    html, helps = site.guide("# T\n\n## Words\n\n### Wet-day intensity {#sdii}\n\nThe **average** amount,\n"
                             "in `mm`.\n\nSecond paragraph.\n\n- one\n- two\n")
    assert '<h4 id=g-sdii>' in html and "<b>average</b>" in html and "<code>mm</code>" in html and "<li>two</li>" in html
    assert helps == {"sdii": "The average amount, in mm."}


def test_guide_covers_every_map_measure():
    from pathlib import Path

    _, helps = site.guide((Path(__file__).resolve().parents[1] / "docs" / "GUIDE.md").read_text())
    missing = [m for m, _, _ in site.PRECIP_MAP_METRICS if m not in helps]
    assert not missing, missing


def test_cross_year_period_end_to_end(cfg, tmp_path):
    """Nov 1 to Feb 15 with December highlighted: every stage runs and the page carries season data."""
    from vi_precip.cli import apply_dates

    c = apply_dates(cfg, "2025-11-01", "2026-02-15", "12-01", "12-31")
    paths = build_all(c)
    out = tmp_path / "site_x"
    site.run(c, out=out, synthetic=True)
    meta = _load(out / "data" / "meta.js")
    assert meta["crosses_year"] and meta["target_label"] == "2025–26" and meta["has_focus"]
    assert meta["headline"]["precip"]["focus_pct_median"] is not None
    one = _load(out / "data" / "stations" / "1018610.js")
    q = one["cumulative"]
    assert q["start"] == "2025-09-01" and q["period_offset"] == 61 and q["focus"] == [91, 121]
    assert len(q["season"]["p50"]) == q["ndays"] and len(q["period"]["p50"]) == q["ndays"] - 61
    en = _load(out / "data" / "enso.js")
    assert en["summary"]["primary"]["spec"]["preregistered"] is False
    assert "NDJ" in en["seasons"]
    import pandas as pd

    hr = pd.read_parquet(paths["hydro_ranks"])
    assert hr["focus_rank_base"].notna().all()
