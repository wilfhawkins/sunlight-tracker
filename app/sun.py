"""Sun position helpers using the `astral` library.

Returns altitude (degrees above horizon) and azimuth (degrees clockwise from
North) for a given lat/lng/time. All times are timezone-aware UTC.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from astral import Observer
from astral.sun import azimuth, elevation


@dataclass(frozen=True)
class SunPosition:
    altitude_deg: float
    azimuth_deg: float

    @property
    def is_up(self) -> bool:
        return self.altitude_deg > 0.0


def sun_position(lat: float, lng: float, when: datetime) -> SunPosition:
    """Compute sun altitude/azimuth at a location and instant.

    `when` must be timezone-aware. Naive datetimes are rejected to avoid
    silent timezone bugs.
    """
    if when.tzinfo is None:
        raise ValueError("`when` must be timezone-aware")
    when_utc = when.astimezone(UTC)
    observer = Observer(latitude=lat, longitude=lng)
    return SunPosition(
        altitude_deg=elevation(observer, when_utc),
        azimuth_deg=azimuth(observer, when_utc),
    )
