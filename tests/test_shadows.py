from app.shadows import Building, BuildingIndex, _parse_height, is_in_sun, latlng_to_xy


def test_latlng_to_xy_origin_is_zero():
    x, y = latlng_to_xy(47.6, -122.3, 47.6, -122.3)
    assert abs(x) < 1e-6
    assert abs(y) < 1e-6


def test_latlng_to_xy_east_is_positive_x():
    x, _ = latlng_to_xy(47.6, -122.29, 47.6, -122.3)
    assert x > 0


def test_parse_height_explicit():
    assert _parse_height({"height": "42"}) == 42.0


def test_parse_height_with_unit_suffix():
    assert _parse_height({"height": "42 m"}) == 42.0


def test_parse_height_levels_fallback():
    assert _parse_height({"building:levels": "5"}) == 15.0


def test_parse_height_default_when_missing():
    from app.shadows import DEFAULT_BUILDING_HEIGHT_M

    assert _parse_height({}) == DEFAULT_BUILDING_HEIGHT_M
    assert _parse_height({"height": "tall"}) == DEFAULT_BUILDING_HEIGHT_M
    assert _parse_height({"height": "tall", "building:levels": "2"}) == 6.0
    assert _parse_height({"building:levels": "many"}) == DEFAULT_BUILDING_HEIGHT_M


def _square(cx: float, cy: float, half: float):
    return (
        (cx - half, cy - half),
        (cx + half, cy - half),
        (cx + half, cy + half),
        (cx - half, cy + half),
    )


def _index(buildings):
    return BuildingIndex.build(47.6, -122.3, buildings)


def test_sun_below_horizon_is_not_sunny():
    assert not is_in_sun(47.6, -122.3, -5.0, 180.0, _index([]))


def test_zero_altitude_is_not_sunny():
    assert not is_in_sun(47.6, -122.3, 0.0, 180.0, _index([]))


def test_no_buildings_means_sunny():
    assert is_in_sun(47.6, -122.3, 30.0, 180.0, _index([]))


def test_tall_building_in_sun_direction_blocks():
    # azimuth 180° = sun due south → ray points -y. Building 30m south, 50m tall.
    blocker = Building(height_m=50.0, polygon_xy=_square(0.0, -30.0, 5.0))
    assert not is_in_sun(47.6, -122.3, 30.0, 180.0, _index([blocker]))


def test_building_behind_venue_does_not_block():
    blocker = Building(height_m=50.0, polygon_xy=_square(0.0, 30.0, 5.0))
    assert is_in_sun(47.6, -122.3, 30.0, 180.0, _index([blocker]))


def test_short_building_does_not_block_high_sun():
    blocker = Building(height_m=3.0, polygon_xy=_square(0.0, -50.0, 5.0))
    assert is_in_sun(47.6, -122.3, 60.0, 180.0, _index([blocker]))


def test_index_skips_invalid_polygons():
    bad = Building(height_m=10.0, polygon_xy=((0.0, 0.0), (1.0, 1.0)))  # < 3 pts
    idx = _index([bad])
    assert idx.polygons == []
    assert idx.max_height == 0.0
