import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point

from on_mentalhealth.north_bay_proximity import point_distances, catchment_summary


def test_point_distances_and_catchment_count_unique_sites_excluding_origin():
    sites=gpd.GeoDataFrame({"facility_id":["NB08","NB09","NB10","NB11"],
                            "site_access_class":["direct_or_intake","direct_or_intake","conditional_access","not_public_endpoint"]},
                           geometry=[Point(0,0),Point(300,400),Point(1000,0),None],crs=3161)
    programs=pd.DataFrame({"facility_id":["NB08","NB09","NB09","NB10","NB11"],
                           "endpoint_class":["direct_or_intake","direct_or_intake","conditional_access","conditional_access","not_public_endpoint"]})
    d=point_distances(sites)
    result=catchment_summary(d,sites,programs,origins=("NB08",),radii=(500,1000))
    assert result.all_site_proxies.tolist()==[1,2]
    assert result.direct_or_intake_sites.tolist()==[1,1]
    assert result.conditional_only_sites.tolist()==[0,1]
    assert result.conditional_programs.tolist()==[1,2]
    assert result.unknown_other_site_distances.tolist()==[1,1]
    with pytest.raises(ValueError, match="projected metres"):
        point_distances(sites.to_crs(4326))
