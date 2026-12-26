import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point

from on_mentalhealth.north_bay_plots import readiness, straight_line_separation


def test_readiness_distinguishes_pending_and_no_fixed_site():
    programs = pd.DataFrame({"facility_id": ["NB01", "NB02", ""],
                             "coordinate_available": [True, False, None]})
    assert readiness(programs).tolist() == ["coordinate_proxy", "geocode_pending", "no_fixed_site"]
    programs.loc[2, "coordinate_available"] = True
    with pytest.raises(ValueError, match="without a fixed site"):
        readiness(programs)


def test_separation_uses_projected_metres_and_excludes_origin():
    points = gpd.GeoDataFrame({"facility_id": ["NB08", "NB01", "NB02"],
                               "facility_name": ["origin", "near", "far"],
                               "coordinate_quality": ["proxy"] * 3},
                              geometry=[Point(0, 0), Point(300, 400), Point(1000, 0)], crs=3161)
    result = straight_line_separation(points)
    assert result.facility_id.tolist() == ["NB01", "NB02"]
    assert result.straight_line_distance_m.tolist() == [500, 1000]
    with pytest.raises(ValueError, match="projected metres"):
        straight_line_separation(points.to_crs(4326))
