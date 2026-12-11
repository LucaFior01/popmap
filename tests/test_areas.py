"""Tests for the areas step (ADR 0039), on small hand-made inputs."""

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from popmap.areas import AreasError, areas_file, nuts_areas, wpp_land_areas
from popmap.world.natural_earth import MapUnitRule


def test_wpp_land_area_is_population_over_density_with_overseas_parts_added() -> None:
    indicators = pd.DataFrame(
        {
            "ISO3_code": ["FRA", "REU", "ITA", "ITA"],
            "LocTypeName": ["Country/Area"] * 4,
            "Time": [2023, 2023, 2023, 2022],
            "TPopulation1July": [60_000.0, 900.0, 59_000.0, 1.0],  # thousands
            "PopDensity": [100.0, 360.0, 200.0, 1.0],  # persons per km²
        }
    )
    rules = [MapUnitRule("population_into", "REU", "FRA", "drawn inside France")]
    areas = wpp_land_areas(indicators, rules)
    assert areas == pytest.approx({"FRA": 600_000 + 2_500, "ITA": 295_000})


def test_nuts_areas_sum_nuts3_into_nuts2_and_countries() -> None:
    nuts3 = gpd.GeoDataFrame(
        {"NUTS_ID": ["AT111", "AT112", "AT121"]},
        geometry=[box(0, 0, 1000, 1000), box(0, 0, 2000, 1000), box(0, 0, 1000, 3000)],
        crs=3035,
    )
    areas = nuts_areas(nuts3)
    assert areas["nuts3"] == {"AT111": 1.0, "AT112": 2.0, "AT121": 3.0}
    assert areas["nuts2"] == {"AT11": 3.0, "AT12": 3.0}
    assert areas["country"] == {"AT": 6.0}


def test_nuts_areas_refuse_a_crs_that_is_not_equal_area() -> None:
    nuts3 = gpd.GeoDataFrame({"NUTS_ID": ["AT111"]}, geometry=[box(0, 0, 1, 1)], crs=4326)
    with pytest.raises(AreasError):
        nuts_areas(nuts3)


def test_areas_file_keeps_exactly_the_map_units_and_refuses_gaps() -> None:
    areas = {"province": {"001": 1.234, "002": 5.0, "999": 7.0}}
    content = areas_file(areas, {"province": {"001", "002"}}, {"name": "test"})
    assert content["levels"] == {"province": {"001": 1.23, "002": 5.0}}
    with pytest.raises(AreasError, match="No area"):
        areas_file(areas, {"province": {"001", "003"}}, {"name": "test"})
    with pytest.raises(AreasError, match="Non-positive"):
        areas_file({"province": {"001": 0.0}}, {"province": {"001"}}, {"name": "test"})
