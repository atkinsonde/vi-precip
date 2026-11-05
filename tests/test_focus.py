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
