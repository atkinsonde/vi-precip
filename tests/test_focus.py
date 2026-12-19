import datetime as dt

import pytest

from vi_precip import temperature


def test_focus_period_default_and_override(cfg):
    assert cfg.focus_start == dt.date(2026, 10, 1) and cfg.focus_label == "Oct 1–26" and cfg.has_focus
    assert cfg.periods["focus"].bounds(2020) == (dt.date(2020, 10, 1), dt.date(2020, 10, 26))
    c2 = cfg.with_overrides(focus_start="09-20")
    assert c2.focus_label == "Sep 20–Oct 26" and c2.focus_label_long == "September 20 to October 26"
    assert c2.periods["focus"].n_days(2020) == 37
    assert temperature.periods(c2)["focus"].start_md == (9, 20)
    c3 = cfg.with_overrides(focus_start="10-05", focus_end="10-15")
    assert c3.focus_label == "Oct 5–15" and c3.periods["focus"].bounds(2001) == (dt.date(2001, 10, 5), dt.date(2001, 10, 15))


def test_focus_validated(cfg):
    from vi_precip.config import _validate

    with pytest.raises(ValueError):
        _validate(cfg.with_overrides(focus_start="11-01"))  # after the end date


def test_labels_follow_config(cfg):
    c = cfg.with_overrides(end_date="2026-10-31")
    assert c.window_label == "Sep 1–Oct 31" and c.end_label == "Oct 31" and c.focus_label == "Oct 1–31"
    assert c.target_year == 2026 and c.period_label_years == "Sep 1 – Oct 31, 2026"


def test_stale_stage_detection(cfg):
    from vi_precip.config import stale_stages, write_stamp

    write_stamp(cfg, "metrics")
    assert stale_stages(cfg) == {}
    later = cfg.with_overrides(end_date="2026-10-31")
    assert stale_stages(later)["metrics"]["end_date"] == ("2026-10-26", "2026-10-31")


def test_cross_year_period(cfg):
    from vi_precip.cli import apply_dates

    c = apply_dates(cfg, "2025-11-01", "2026-02-15")
    assert c.crosses_year and c.target_year == 2026 and c.season_label(2026) == "2025–26"
    assert c.periods["window"].bounds(2001) == (dt.date(2000, 11, 1), dt.date(2001, 2, 15))
    assert c.periods["window"].n_days(2024) == 107  # includes Feb 29, 2024
    assert not c.has_focus  # the configured Oct 1 sub-period lies outside: dropped
    assert c.season_start == dt.date(2025, 9, 1) and c.season_period.bounds(2026)[0] == dt.date(2025, 9, 1)
    assert c.download_start <= dt.date(1999, 9, 1)
    c2 = apply_dates(cfg, "2025-11-01", "2026-02-15", "12-01", "12-31")
    assert c2.focus_start == dt.date(2025, 12, 1) and c2.focus_label == "Dec 1–31"


def test_date_switches(cfg):
    from vi_precip.cli import apply_dates

    c = apply_dates(cfg, None, "2026-12-15")  # end only: keeps the Sep 1 start, and the Oct 1 focus
    assert c.window_label == "Sep 1–Dec 15" and c.focus_label == "Oct 1–Dec 15"
    c = apply_dates(cfg, "2026-06-01", None, "none")
    assert c.window_label == "Jun 1–Oct 26" and not c.has_focus and c.season_start == dt.date(2026, 6, 1)
    with pytest.raises(SystemExit):
        apply_dates(cfg, "2026-11-01")  # after the end date
    with pytest.raises(SystemExit):
        apply_dates(cfg, "2024-09-01")  # longer than a year


def test_date_ticks_follow_the_range():
    import datetime as dt

    from vi_precip.plots.style import date_ticks

    pos, lab = date_ticks(dt.date(2026, 9, 1), 121)  # Sep 1 .. Dec 30
    assert lab[0] == "Sep 1" and lab[-1] == "Dec 15" and pos[-1] <= 120 - 7
    pos, lab = date_ticks(dt.date(2026, 9, 1), 61)  # Sep 1 .. Oct 31: Oct 31 itself would crowd the edge
    assert lab == ["Sep 1", "Sep 15", "Oct 1", "Oct 15"]


def test_subperiod_in_the_start_year(cfg):
    from vi_precip.cli import apply_dates

    c = apply_dates(cfg, "2025-11-01", "2026-02-15", "12-01", "12-31")
    assert c.periods["focus"].bounds(2026) == (dt.date(2025, 12, 1), dt.date(2025, 12, 31))
    assert c.periods["focus"].bounds(2001) == (dt.date(2000, 12, 1), dt.date(2000, 12, 31))
    assert c.periods["extended"].bounds(2026)[0] == dt.date(2025, 10, 1)
