from datetime import UTC, datetime

import pytest

from app.sun import SunPosition, sun_position


def test_sun_position_requires_tz():
    with pytest.raises(ValueError):
        sun_position(47.6, -122.3, datetime(2026, 6, 21, 12))


def test_sun_position_seattle_summer_noon_is_high():
    # Seattle solar noon on summer solstice is ~20:10 UTC (~1:10pm PDT)
    when = datetime(2026, 6, 21, 20, 10, tzinfo=UTC)
    sp = sun_position(47.6062, -122.3321, when)
    assert isinstance(sp, SunPosition)
    assert sp.is_up
    assert sp.altitude_deg > 60.0  # sun is high
    # azimuth should be roughly south (~180°) at solar noon
    assert 160.0 < sp.azimuth_deg < 200.0


def test_sun_position_midnight_is_below_horizon():
    when = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)  # 1 AM PST
    sp = sun_position(47.6062, -122.3321, when)
    assert not sp.is_up
    assert sp.altitude_deg < 0
