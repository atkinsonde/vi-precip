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
    assert "total_oct|1" in pr["values"] and len(pr["values"]["total_oct|1"]["value"]) == len(pr["units"]["unit_id"])
    st = list((out / "data" / "stations").glob("*.js"))
    assert len(st) == len(pr["units"]["unit_id"])
    one = _load(st[0])
    assert "cumulative" in one and len(one["cumulative"]["p50"]) == one["cumulative"]["ndays"]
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
    assert any(v is not None for v in plain["temp"]["oct"]["tmax"])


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
