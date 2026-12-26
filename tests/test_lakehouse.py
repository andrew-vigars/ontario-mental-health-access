import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, box

from on_mentalhealth.lakehouse import run_dirs, validate_spatial, latest_run
from on_mentalhealth.northern import municipal_inventory


def test_run_id_safety(tmp_path):
    with pytest.raises(ValueError):
        run_dirs(tmp_path, "../unsafe")
    dirs = run_dirs(tmp_path, "example-run")
    dirs["silver"].mkdir(parents=True)
    with pytest.raises(FileExistsError):
        run_dirs(tmp_path, "example-run")
    assert latest_run(tmp_path)["status"] == "no_completed_run"


def test_municipal_inventory_preserves_unknown():
    regions = pd.DataFrame({
        "csduid": ["a", "b", "c"], "csd_name": ["A", "B", "C"],
        "cd_name": ["D"] * 3, "scope_class": ["northern"] * 3,
        "population_2021": [100, 200, None], "geometry_available": [True, True, False],
    })
    sites = pd.DataFrame({"csduid": ["a"], "SERV_TYPE": ["Hospital"]})
    inventory = municipal_inventory(regions, sites, ["Hospital", "Mental Health"])
    assert inventory.locations_hospital.iloc[0] == 1
    assert inventory.locations_hospital.iloc[1] == 0
    assert pd.isna(inventory.locations_hospital.iloc[2])
    assert pd.isna(inventory.population_2021.iloc[2])
    assert inventory.locations_mental_health.iloc[1] == 0


def test_spatial_validation_checks_origin_location():
    regions = gpd.GeoDataFrame({"csduid": ["a"], "geometry_available": [True]},
                               geometry=[box(0, 0, 10, 10)], crs=3347)
    origins = gpd.GeoDataFrame({"csduid": ["a"]}, geometry=[Point(5, 5)], crs=3347)
    da = gpd.GeoDataFrame({"csduid": ["a"], "DAUID": ["da"]}, geometry=[box(0, 0, 10, 10)], crs=3347)
    sites = gpd.GeoDataFrame({"csduid": ["a"], "OGF_ID": [1]}, geometry=[Point(5, 5)], crs=3347)
    assert validate_spatial(regions, origins, da, sites)["origins_within_assigned_regions"]
    origins.geometry = [Point(20, 20)]
    with pytest.raises(ValueError, match="outside"):
        validate_spatial(regions, origins, da, sites)
