import datetime as dt

import pytest

from vi_precip import temperature


def test_focus_period_default_and_override(cfg):
    assert cfg.focus_start_md == (10, 1) and cfg.focus_label == "Oct 1–26"
    assert cfg.periods["oct"].bounds(2020) == (dt.date(2020, 10, 1), dt.date(2020, 10, 26))
    c2 = cfg.with_overrides(focus_start="09-20")
    assert c2.focus_label == "Sep 20–Oct 26" and c2.focus_label_long == "September 20 to October 26"
    assert c2.periods["oct"].n_days(2020) == 37
    assert temperature.periods(c2)["oct"][0] == (9, 20)


def test_focus_start_validated(cfg):
    from vi_precip.config import _validate

    with pytest.raises(ValueError):
        _validate(cfg.with_overrides(focus_start="11-01"))


def test_window_labels_follow_config(cfg):
    c = cfg.with_overrides(end_date="2026-10-31")
    assert c.window_label == "Sep 1–Oct 31" and c.end_label == "Oct 31" and c.focus_label == "Oct 1–31"
    assert temperature.periods(c)["window"] == ((9, 1), (10, 31))


def test_stale_stage_detection(cfg):
    from vi_precip.config import stale_stages, write_stamp

    write_stamp(cfg, "metrics")
    assert stale_stages(cfg) == {}
    later = cfg.with_overrides(end_date="2026-10-31")
    assert stale_stages(later)["metrics"]["end_date"] == ("2026-10-26", "2026-10-31")


def test_start_date_switch(cfg):
    from vi_precip.cli import apply_start_date

    c = apply_start_date(cfg.with_overrides(end_date="2026-12-15"), "2026-11-01")
    assert c.window_label == "Nov 1–Dec 15" and c.window_start_md == (11, 1)
    with pytest.raises(SystemExit):
        apply_start_date(cfg, "2025-11-01")  # other year
    with pytest.raises(SystemExit):
        apply_start_date(cfg, "2026-11-01")  # after the end date (Oct 26)


def test_date_ticks_follow_the_range():
    import datetime as dt

    from vi_precip.plots.style import date_ticks

    pos, lab = date_ticks(dt.date(2026, 9, 1), 121)  # Sep 1 .. Dec 30
    assert lab[0] == "Sep 1" and lab[-1] == "Dec 15" and pos[-1] <= 120 - 7
    pos, lab = date_ticks(dt.date(2026, 9, 1), 61)  # Sep 1 .. Oct 31: Oct 31 itself would crowd the edge
    assert lab == ["Sep 1", "Sep 15", "Oct 1", "Oct 15"]
