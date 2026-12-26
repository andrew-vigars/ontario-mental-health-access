import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import LineString, Point

from on_mentalhealth.north_bay_access import highway_class, snap_points, distances, make_graph, components


def test_highway_scenarios_do_not_imply_road_has_sidewalk():
    assert highway_class({"highway":"residential"},"explicit") is None
    assert highway_class({"highway":"residential"},"mixed") == "assumed_street_access"
    assert highway_class({"highway":"secondary","sidewalk":"no"},"mixed") == "assumed_street_access"
    assert highway_class({"highway":"primary","sidewalk":"separate"},"mixed") == "assumed_street_access"
    assert highway_class({"highway":"primary","sidewalk":"separate"},"explicit") is None
    assert highway_class({"highway":"primary","ref":"63","name":"Trout Lake Road"},"mixed") == "assumed_street_access"
    assert highway_class({"highway":"residential","sidewalk":"both"},"explicit") == "tagged_pedestrian_access"
    for tags in ({"highway":"motorway"}, {"highway":"footway","foot":"no"}, {"highway":"service","access":"private"},
                 {"highway":"primary","ref":"94","name":"Highway 94"}, {"highway":"secondary","name":"Highway 17B"},
                 {"highway":"primary","foot":"use_sidepath"}, {"highway":"footway","oneway:foot":"yes"}):
        assert highway_class(tags,"mixed") is None


def test_edges_only_connect_on_shared_node_ids():
    coords=[(-79.46,46.31),(-79.45,46.31),(-79.455,46.305),(-79.455,46.315)]
    elements=[{"type":"node","id":i,"lon":x,"lat":y} for i,(x,y) in enumerate(coords)]
    elements += [{"type":"way","id":100,"nodes":[0,1],"tags":{"highway":"footway"}},
                 {"type":"way","id":101,"nodes":[2,3],"tags":{"highway":"footway"}}]
    graph,edges=make_graph(elements,"explicit")
    assert len(edges)==2 and len(graph)==4
    assert set(components(graph).values())=={2}
    assert 2 not in graph[0]


def test_cross_highway_on_mapped_cross_street_without_walking_along_it():
    coords=[(-79.46,46.31),(-79.455,46.31),(-79.45,46.31),(-79.455,46.305),(-79.455,46.315)]
    elements=[{"type":"node","id":i,"lon":x,"lat":y} for i,(x,y) in enumerate(coords)]
    elements += [{"type":"way","id":100,"nodes":[0,1,2],"tags":{"highway":"trunk","name":"Highway 11 & 17"}},
                 {"type":"way","id":101,"nodes":[3,1,4],"tags":{"highway":"secondary","sidewalk":"no"}}]
    graph,edges=make_graph(elements,"mixed")
    assert set(graph)=={1,3,4}
    assert set(edges.osm_way_id)=={101}
    assert set(components(graph).values())=={3}


def test_local_urban_highway_exception_never_allows_bypass():
    algonquin={"highway":"trunk", "name":"Algonquin Avenue", "ref":"11"}
    assert highway_class(algonquin,"mixed") is None
    assert highway_class(algonquin,"mixed",urban_11=True)=="assumed_street_access"
    assert highway_class(algonquin,"explicit",urban_11=True) is None
    assert highway_class({**algonquin,"foot":"no"},"mixed",urban_11=True) is None
    for bypass in ({"highway":"trunk","name":"Highway 11 & 17","ref":"11;17"},
                   {"highway":"primary","name":"Unnamed Bypass","ref":"17"},
                   {"highway":"motorway","name":"Algonquin Avenue","ref":"11"}):
        assert highway_class(bypass,"mixed",urban_11=True) is None


def test_local_corridors_preserve_bridge_and_exclude_lakeshore_beyond_premier():
    coords=[(-79.46,46.31),(-79.455,46.31),(-79.45,46.31),(-79.46,46.32),(-79.45,46.32)]
    elements=[{"type":"node","id":i,"lon":x,"lat":y} for i,(x,y) in enumerate(coords)]
    elements += [{"type":"way","id":100,"nodes":[0,1],"tags":{"highway":"trunk","name":"Algonquin Avenue","ref":"11"}},
                 {"type":"way","id":101,"nodes":[1,2],"tags":{"highway":"secondary","name":"Lakeshore Drive"}},
                 {"type":"way","id":102,"nodes":[0,3],"tags":{"highway":"trunk","name":"Highway 17","ref":"17"}},
                 {"type":"way","id":103,"nodes":[3,4],"tags":{"highway":"cycleway","bridge":"yes","foot":"designated"}}]
    graph,edges=make_graph(elements,"mixed",{"urban_11_way_ids":[100],"lakeshore_beyond_premier_way_ids":[101]})
    assert set(edges.osm_way_id)=={100,103}


def test_snap_cannot_shortcut_across_highway():
    edges=gpd.GeoDataFrame({"u":[1,3],"v":[2,4],"length_m":[100.,100.]},
                           geometry=[LineString([(0,0),(100,0)]),LineString([(0,50),(100,50)])],crs=3161)
    sites=gpd.GeoDataFrame({"facility_id":["a"]},geometry=[Point(50,20)],crs=3161)
    blocker=LineString([(-10,10),(110,10)])
    assert snap_points(sites,edges)["a"][0]==0
    assert snap_points(sites,edges,forbidden_crossings=blocker)["a"][0]==1


def test_snap_same_edge_and_disconnection():
    edges=gpd.GeoDataFrame({"u":[1,3],"v":[2,4],"length_m":[100.,100.]},
                           geometry=[LineString([(0,0),(100,0)]),LineString([(0,200),(100,200)])],crs=3161)
    sites=gpd.GeoDataFrame({"facility_id":["a","b","c","d"]},
                           geometry=[Point(10,2),Point(30,3),Point(10,200),Point(10,500)],crs=3161)
    snaps=snap_points(sites,edges)
    result=distances({1:{2:100},2:{1:100},3:{4:100},4:{3:100}},snaps,["a","b","c","d"]).set_index(["origin_id","destination_id"])
    assert result.loc[("a","b"),"distance_m"]==pytest.approx(25)
    assert result.loc[("a","c"),"status"]=="disconnected"
    assert pd.isna(result.loc[("a","c"),"distance_m"])
    assert result.loc[("a","d"),"status"]=="snap_missing"
