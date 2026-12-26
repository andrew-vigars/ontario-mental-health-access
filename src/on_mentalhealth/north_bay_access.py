"""Provisional North Bay pedestrian network diagnostics, never route advice.

OSM graph topology is based on shared node identifiers, not geometric crossing.
Two scenarios distinguish explicit pedestrian infrastructure from assumed street
access. Address and campus proxies are not verified entrances.
"""
from __future__ import annotations

import heapq
import json
import math
import re
import tomllib
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely.geometry import LineString, Point
from shapely.strtree import STRtree

from .lakehouse import new_run_id
from .north_bay_plots import _load, SHORT_NAMES
from .provenance import fingerprint, utc_now, write_json
from .plots import MAP_CRS, _setup, _save, _heading, INK, MUTED

BBOX = (-79.54, 46.23, -79.35, 46.37)
SNAP_LIMIT_M = 100.0
SENSITIVITY_SNAP_M = 150.0
WALK_KMH = 4.0  # sensitivity assumption, not measured walking speed
ROAD_RULE_VERSION = "north_bay_highway_corridors_v3"
DIRECT = {"site_intake", "emergency_department", "walk_in_or_phone", "drop_in",
          "walk_in_or_appointment", "walk_in", "site_access"}
CONDITIONAL = {"access_point", "referral_or_intake", "contact_intake", "clinic_intake",
               "appointment", "program_intake", "hybrid_referral", "referral",
               "referral_access_site"}
OVERRIDE_DIRECT = {"direct", "direct_or_phone", "direct_or_self_referral", "direct_or_appointment"}
OVERRIDE_CONDITIONAL = {"screened_self_referral", "conditional_intake", "appointment", "agency_referral"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def osm_snapshot(root):
    base = root / "data/bronze/sources/osm_north_bay"
    latest = read_json(base / "latest.json")
    path = (root / latest["manifest"]).resolve()
    if not path.is_relative_to(base.resolve()):
        raise ValueError("Unexpected OSM manifest path")
    manifest = read_json(path)
    obj = path.parent / "overpass.json"
    p = next(p for p in manifest["products"] if p["file"] == obj.name)
    if manifest["status"] != "complete" or fingerprint(obj) != {k:p[k] for k in ("bytes", "sha256")}:
        raise ValueError("Invalid OSM snapshot")
    value = read_json(obj)
    if value.get("remark"):
        raise ValueError("Incomplete Overpass response")
    return path, obj, value["elements"]


def norm(value):
    return " ".join(str(value).casefold().split())


def civic_match(features, number, street, street_types=("st", "street"), directions=("",)):
    """Only unique records for the exact public street/number within North Bay."""
    matches = [f for f in features if f["attributes"].get("ST_NUM") == number
               and norm(f["attributes"].get("ST_NAME")) == norm(street)
               and norm(f["attributes"].get("CITY")) == "north bay"
               and norm(f["attributes"].get("ST_TYPE")) in street_types
               and norm(f["attributes"].get("ST_DIR") or "") in directions]
    if len(matches) != 1:
        return None
    f = matches[0]
    return Point(f["geometry"]["x"], f["geometry"]["y"]), str(f["attributes"]["OBJECTID"])


def osm_address(elements, number, street):
    matches = []
    for e in elements:
        tags = e.get("tags", {})
        if tags.get("addr:housenumber") != str(number) or norm(tags.get("addr:street")) != norm(street):
            continue
        c = e.get("center", e)
        if "lon" in c and "lat" in c:
            matches.append((Point(c["lon"], c["lat"]), f"{e['type']}/{e['id']}"))
    return matches[0] if len(matches) == 1 else None


def road_range_proxy(roads, number, street):
    """Unique parity-matching civic range; midpoint, not assumed interpolation."""
    hits = {}
    for side in ("L", "R"):
        subset = roads.loc[roads[f"{side}_STNAME_C"].map(norm).eq(norm(street)) &
                           roads[f"{side}_PLACENAM"].map(norm).eq("city of north bay")]
        for _, r in subset.iterrows():
            a, b = r[f"{side}_HNUMF"], r[f"{side}_HNUML"]
            if a > 0 and b > 0 and min(a,b) <= number <= max(a,b) and a % 2 == b % 2 == number % 2:
                hits[r.NID] = r.geometry.interpolate(.5, normalized=True)
    return next(iter(hits.items())) if len(hits) == 1 else None


def resolved_sites(root, sites, points, elements, regions):
    original = points.set_index("facility_id")
    transform = Transformer.from_crs(4326, MAP_CRS, always_xy=True)
    civic_path = root / "data/bronze/north_bay_civic_targets.json"
    civic = read_json(civic_path) if civic_path.is_file() else {}
    if civic and (civic.get("error") or civic.get("spatialReference", {}).get("wkid") != 4326):
        raise ValueError("Civic response not in expected WGS84")
    validation_path=root/"data/bronze/north_bay_civic_validation.json"
    validation=read_json(validation_path) if validation_path.is_file() else {}
    if validation and (validation.get("error") or validation.get("spatialReference",{}).get("wkid")!=4326):
        raise ValueError("Civic validation response not in expected WGS84")
    nrn = root / "data/bronze/sources/nrn/2024.0.0/ON/NRN_ON_18_0_GPKG_en.gpkg"
    roads = gpd.read_file(nrn, layer="NRN_ON_18_0_ROADSEG", bbox=BBOX).to_crs(MAP_CRS)
    targets = {"NB05": (333, "Fraser Street"), "NB09": (1675, "Cassells Street"),
               "NB16": (200, "McIntyre Street East"), "NB18": (391, "Oak Street East"),
               "NB19": (981, "Cassells Street")}
    rows = []
    for _, r in sites.iterrows():
        fid = r.facility_id
        geom, method, source, restricted = None, "pending", "", False
        disagreement=None; prior_method=None; prior_source=None
        if fid in original.index:
            v = original.loc[fid]
            geom, method, source = v.geometry, v.coordinate_quality, f"MOHSERLO:{v.coordinate_source_ogf_id}"
        elif fid in targets:
            n, st = targets[fid]
            match = civic_match(civic.get("features", []), n, st.split(" Street")[0]) if fid in {"NB05", "NB09"} else None
            if match:
                p, key = match; geom = Point(*transform.transform(p.x,p.y))
                method, source, restricted = "municipal_civic_address_proxy", f"CivicAddress_Point:{key}", True
            else:
                match = osm_address(elements, n, st)
                if match:
                    p, key = match; geom = Point(*transform.transform(p.x,p.y))
                    method, source = "osm_address_center_proxy", f"OSM:{key}"
                else:
                    candidate = road_range_proxy(roads,n,st)
                    if candidate:
                        key, geom = candidate; method, source = "nrn_range_segment_midpoint_proxy", f"NRN:{key}"
        # Prefer an exact, unique civic point where the street type and suffix
        # agree. Preserve the earlier proxy and its displacement for QA.
        extra={"NB01":(50,"College",("dr","drive"),("",)),"NB08":(590,"Chippewa",("st","street"),("w","west")),
               "NB19":(981,"Cassells",("st","street"),("",))}
        if fid in extra:
            match=civic_match(validation.get("features",[]),*extra[fid])
            if match:
                p,key=match; updated=Point(*transform.transform(p.x,p.y))
                if geom is not None:disagreement=geom.distance(updated);prior_method=method;prior_source=source
                geom=updated;method="municipal_civic_address_proxy";source=f"CivicAddress_Point:{key}";restricted=True
        if geom is not None and not regions.geometry.iloc[0].buffer(100).covers(geom):
            raise ValueError(f"Site {fid} not within North Bay region")
        rows.append({"facility_id":fid, "facility_name":r.facility_name, "public_address":r.public_address,
                     "site_role":r.site_role, "coordinate_method":method,"source_ref":source,
                     "prior_coordinate_method":prior_method,"prior_source_ref":prior_source,"prior_proxy_displacement_m":disagreement,
                     "local_only_licence_unconfirmed":restricted,"entrance_verified":False,"geometry":geom})
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=MAP_CRS), nrn


def access_audit(core, evidence):
    """Separate access rules from published hours; no inference of live opening."""
    e = pd.read_csv(evidence, dtype=str).fillna("")
    if not e.program_id.is_unique or not set(e.program_id) <= set(core.program_id):
        raise ValueError("Access evidence has invalid program IDs")
    cols = ["program_id", "facility_id", "provider", "program", "primary_subtype", "domain", "delivery_access",
            "eligibility_or_referral", "hours_summary", "reported_capacity", "capacity_unit", "source_url"]
    data = core[cols].merge(e.rename(columns={"source_url":"access_source_url"}),on="program_id",how="left")
    data["endpoint_class"] = data.delivery_access.map(lambda v: "direct_or_intake" if v in DIRECT else
                                                      "conditional_access" if v in CONDITIONAL else "not_public_endpoint")
    data.loc[data.access_class.isin(OVERRIDE_DIRECT), "endpoint_class"]="direct_or_intake"
    data.loc[data.access_class.isin(OVERRIDE_CONDITIONAL), "endpoint_class"]="conditional_access"
    data.loc[data.access_class.isin({"screened_residential", "referral_location_unconfirmed"}), "endpoint_class"]="not_public_endpoint"
    data.loc[data.facility_id.eq(""), "endpoint_class"]="not_public_endpoint"
    data["hours_evidence"] = data.hours_evidence.fillna(data.hours_summary).fillna("")
    data["schedule_kind"] = data.schedule_kind.fillna("legacy_summary_not_validated")
    data["entrance_verified"] = False
    return data


def highway_class(tags, scenario, urban_11=False):
    """Return usable edge class or None for a rough northern-community model.

    Mixed roads represent a corridor, not a literal sidewalk. The explicit
    scenario still requires evidence of pedestrian infrastructure/access.
    A provincially numbered route can also be an ordinary named urban street;
    classify by road function and name rather than excluding every route ref.
    """
    h = tags.get("highway", "")
    explicit = tags.get("foot") in {"yes", "designated", "permissive"}
    if tags.get("foot") in {"no", "private", "customers", "destination", "use_sidepath"} or tags.get("foot:conditional"):
        return None
    if tags.get("access") in {"no", "private", "customers", "destination", "military"} and not explicit:
        return None
    if tags.get("oneway:foot") in {"yes", "1", "-1"} or h in {"motorway","motorway_link","trunk_link","construction","proposed","escape","busway"}:
        return None
    if tags.get("area") == "yes" or tags.get("indoor") == "yes" or h == "corridor":
        return None
    if h in {"footway", "pedestrian", "steps"} or (h in {"path", "cycleway", "track"} and explicit):
        return "mapped_pedestrian"
    if h in {"path", "track"} and scenario == "mixed":
        return "assumed_path_access"
    # Local exception only: the explicitly selected Algonquin Avenue segments
    # retain their ordinary-street interpretation even when tagged trunk.
    urban_11 = urban_11 and h == "trunk" and tags.get("name") == "Algonquin Avenue" and tags.get("ref") == "11"
    refs = {r.strip() for r in re.split(r"[;,]", tags.get("ref", ""))}
    if (h == "trunk" or refs.intersection({"11", "17"})) and not urban_11:
        return None
    if urban_11:
        h = "primary"
    if h not in {"residential", "living_street", "unclassified", "service", "tertiary", "tertiary_link", "secondary", "secondary_link", "primary", "primary_link"}:
        return None
    if re.match(r"^(?:highway|hwy\.?)\s+\d", tags.get("name", "").strip(), flags=re.IGNORECASE):
        return None
    if tags.get("service") in {"driveway", "parking_aisle", "drive-through", "emergency_access"} and not explicit:
        return None
    if tags.get("sidewalk") == "separate" or tags.get("sidewalk:both") == "separate":
        # Mixed corridor proxy remains usable even if the separate sidewalk
        # graph is incomplete. Explicit sidepath restrictions above still apply.
        return "assumed_street_access" if scenario == "mixed" else None
    sidewalk = any(tags.get(k) in {"yes", "both", "left", "right"} for k in ("sidewalk", "sidewalk:both", "sidewalk:left", "sidewalk:right"))
    if sidewalk or h == "living_street" or explicit:
        return "tagged_pedestrian_access"
    if scenario == "mixed":
        return "assumed_street_access"
    return None


def blocked_node(tags):
    if tags.get("foot") in {"no", "private"} or tags.get("access") in {"no", "private"}:
        return True
    return tags.get("barrier") not in {None, "kerb", "bollard", "cycle_barrier", "block"} and tags.get("foot") not in {"yes", "designated", "permissive"}


def load_local_road_rules(path, elements):
    """Fail closed if the snapshot-specific corridor IDs or junctions change."""
    rules = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    ways = {w["id"]: w for w in elements if w["type"] == "way" and w.get("nodes")}
    allow = set(rules["urban_11_way_ids"])
    exclude = set(rules["lakeshore_beyond_premier_way_ids"])
    if allow & exclude or not (allow | exclude | {rules["chippewa_bridge_way_id"]}) <= ways.keys():
        raise ValueError("North Bay corridor IDs changed; review local road rules")
    if any(not highway_class(ways[i].get("tags", {}), "mixed", urban_11=True)
           or ways[i]["tags"].get("name") != "Algonquin Avenue"
           or ways[i]["tags"].get("highway") != "trunk"
           or ways[i]["tags"].get("ref") != "11" for i in allow):
        raise ValueError("Unexpected or restricted urban Highway 11 way")
    if any(ways[i]["tags"].get("name") != "Lakeshore Drive" for i in exclude):
        raise ValueError("Unexpected Lakeshore cutoff way; review local rule")
    if not set(rules["mckeown_airport_node_ids"]) <= {n for i in allow for n in ways[i]["nodes"]}:
        raise ValueError("McKeown/Airport cutoff changed")
    if rules["premier_lakeshore_node_id"] not in {n for i in exclude for n in ways[i]["nodes"]}:
        raise ValueError("Premier/Lakeshore cutoff changed")
    bridge = ways[rules["chippewa_bridge_way_id"]]["tags"]
    if bridge.get("bridge") != "yes" or highway_class(bridge, "explicit") != "mapped_pedestrian":
        raise ValueError("Chippewa bridge evidence changed; review local rule")
    return rules


def corridor_layers(elements, rules):
    """Display excluded highway centerlines and audit mapped crossing candidates."""
    transform = Transformer.from_crs(4326, MAP_CRS, always_xy=True)
    nodes = {e["id"]: transform.transform(e["lon"], e["lat"]) for e in elements
             if e["type"] == "node" and "lon" in e}
    allow = set(rules["urban_11_way_ids"])
    exclude = set(rules["lakeshore_beyond_premier_way_ids"])
    rows = []; highway_nodes = set(); crossing_rows = []
    ways = [w for w in elements if w["type"] == "way" and len(w.get("nodes", [])) >= 2
            and all(n in nodes for n in w["nodes"])]
    for w in ways:
        t = w.get("tags", {}); refs = {v.strip() for v in re.split(r"[;,]", t.get("ref", ""))}
        if w["id"] in allow:
            kind = "urban_highway_11"
        elif w["id"] in exclude:
            kind = "beyond_premier"
        elif t.get("highway") in {"trunk", "motorway", "primary", "secondary"} and refs.intersection({"11", "17"}):
            kind = "excluded_highway_11_17"; highway_nodes.update(w["nodes"])
        elif w["id"] == rules["chippewa_bridge_way_id"]:
            kind = "chippewa_pedestrian_bridge"
        else:
            continue
        rows.append({"osm_way_id":w["id"], "corridor_class":kind, "name":t.get("name", ""),
                     "geometry":LineString([nodes[n] for n in w["nodes"]])})
    layer = gpd.GeoDataFrame(rows, geometry="geometry", crs=MAP_CRS)
    highway = layer.loc[layer.corridor_class.eq("excluded_highway_11_17"), "geometry"].union_all()
    for w in ways:
        i=w["id"]; t=w.get("tags", {})
        if i in exclude or not highway_class(t, "mixed", urban_11=i in allow): continue
        shared = set(w["nodes"]) & highway_nodes
        geom = LineString([nodes[n] for n in w["nodes"]])
        if i == rules["chippewa_bridge_way_id"]:
            kind = "designated_pedestrian_bridge"
        elif shared:
            kind = "mapped_shared_node_intersection"
        elif geom.intersects(highway) and (t.get("bridge") == "yes" or t.get("tunnel") == "yes" or t.get("crossing")):
            kind = "mapped_grade_separation_or_crossing_tag"
        else: continue
        crossing_rows.append({"osm_way_id":i, "street_or_path":t.get("name", ""), "crossing_evidence":kind,
                              "shared_highway_nodes":"|".join(map(str,sorted(shared))),
                              "notes":"Candidate geometry only; not a verified safe crossing."})
    return layer, pd.DataFrame(crossing_rows), nodes


def make_graph(elements, scenario, local_rules=None):
    t = Transformer.from_crs(4326, MAP_CRS, always_xy=True)
    nodes = {e["id"]: (t.transform(e["lon"],e["lat"]),e.get("tags",{})) for e in elements if e["type"]=="node" and "lon" in e}
    graph = defaultdict(dict); rows = []; missing = 0
    allow = set(local_rules["urban_11_way_ids"]) if local_rules else set()
    exclude = set(local_rules["lakeshore_beyond_premier_way_ids"]) if local_rules else set()
    for way in elements:
        if way["type"] != "way" or "nodes" not in way:
            continue
        if way["id"] in exclude: continue
        kind = highway_class(way.get("tags",{}),scenario, urban_11=way["id"] in allow)
        if not kind: continue
        for a,b in zip(way["nodes"],way["nodes"][1:]):
            if a not in nodes or b not in nodes:
                missing += 1; continue
            if blocked_node(nodes[a][1]) or blocked_node(nodes[b][1]): continue
            line = LineString([nodes[a][0],nodes[b][0]])
            length = line.length
            if length <= 0: continue
            graph[a][b] = min(length, graph[a].get(b,math.inf)); graph[b][a] = min(length,graph[b].get(a,math.inf))
            rows.append({"u":a,"v":b,"osm_way_id":way["id"],"edge_class":kind,"length_m":length,"geometry":line})
    if missing or not rows:
        raise ValueError(f"OSM graph missing {missing} referenced vertices or empty")
    edges = gpd.GeoDataFrame(rows,geometry="geometry",crs=MAP_CRS)
    return graph, edges


def snap_points(points, edges, limit=SNAP_LIMIT_M, forbidden_crossings=None):
    geoms = list(edges.geometry); tree = STRtree(geoms); result = {}
    for _,r in points.iterrows():
        if r.geometry is None or r.geometry.is_empty: continue
        nearest = int(tree.nearest(r.geometry))
        if geoms[nearest].distance(r.geometry) > limit: continue
        candidates = [nearest] if forbidden_crossings is None else sorted(
            (int(i) for i in tree.query(r.geometry, predicate="dwithin", distance=limit)),
            key=lambda i: (geoms[i].distance(r.geometry), i))
        for idx in candidates:
            line=geoms[idx]; gap=line.distance(r.geometry); offset=line.project(r.geometry)
            # The straight-line site connector must not cut across an excluded
            # highway. It does not replace mapped intersecting network edges.
            if forbidden_crossings is not None and gap > 0:
                connector=LineString([r.geometry,line.interpolate(offset)])
                if connector.crosses(forbidden_crossings): continue
            edge=edges.iloc[idx]
            result[r.facility_id] = (idx,int(edge.u),int(edge.v),offset,float(edge.length_m)-offset,gap)
            break
    return result


def dijkstra(graph, starts):
    dist = dict(starts); heap = [(w,n) for n,w in starts.items()]; heapq.heapify(heap)
    while heap:
        d,u=heapq.heappop(heap)
        if d != dist[u]: continue
        for v,w in graph[u].items():
            new = d+w
            if new < dist.get(v,math.inf):
                dist[v]=new; heapq.heappush(heap,(new,v))
    return dist


def components(graph):
    """Return node -> component size without forcing any geometry connections."""
    result={}; remaining=set(graph)
    while remaining:
        start=remaining.pop(); group=[start]; stack=[start]
        while stack:
            for other in graph[stack.pop()]:
                if other in remaining:
                    remaining.remove(other); group.append(other); stack.append(other)
        result.update({n:len(group) for n in group})
    return result


def distances(graph, snaps, ids):
    rows = []
    for a in ids:
        sa=snaps.get(a); dist=dijkstra(graph,{sa[1]:sa[3],sa[2]:sa[4]}) if sa else {}
        for b in ids:
            sb=snaps.get(b); d=math.inf
            if sa and sb:
                d=min(dist.get(sb[1],math.inf)+sb[3],dist.get(sb[2],math.inf)+sb[4])
                if sa[0]==sb[0]: d=min(d,abs(sa[3]-sb[3]))
                if math.isfinite(d): d += sa[5]+sb[5]
                if a==b: d=0.
            reason = "connected_proxy" if math.isfinite(d) else ("snap_missing" if not sa or not sb else "disconnected")
            rows.append({"origin_id":a,"destination_id":b,"distance_m":d if math.isfinite(d) else None,"status":reason,
                         "origin_connector_m":sa[5] if sa else None,"destination_connector_m":sb[5] if sb else None})
    return pd.DataFrame(rows)


def build_access(root: Path, pilot_run_id=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _setup(plt)
    pilot, manifest, silver, core, sites, points, regions, da = _load(root,pilot_run_id)
    osm_manifest, osm_file, elements = osm_snapshot(root)
    rules_path=root / "registry/north_bay/road_corridors.toml"
    local_rules=load_local_road_rules(rules_path,elements)
    corridors,crossing_audit,road_nodes=corridor_layers(elements,local_rules)
    forbidden_crossings=corridors.loc[corridors.corridor_class.isin({"excluded_highway_11_17", "beyond_premier"}),"geometry"].union_all()
    enriched, nrn = resolved_sites(root,sites,points,elements,regions)
    evidence = root / "registry/north_bay/access_evidence.csv"
    audit = access_audit(core,evidence)
    ids = sorted(set(audit.loc[audit.endpoint_class.ne("not_public_endpoint"),"facility_id"]) - {""})
    endpoint = enriched.loc[enriched.facility_id.isin(ids) & enriched.geometry.notna()].copy()
    folder = root / "data/gold/access/north_bay" / pilot.parent.name / new_run_id()
    folder.mkdir(parents=True,exist_ok=False)
    corridors.to_file(folder/"local_highway_corridors.gpkg",layer="corridors",index=False)
    crossing_audit.to_csv(folder/"highway_crossing_candidates.csv",index=False)
    audit.to_csv(folder/"program_access_audit.csv",index=False)
    enriched["potential_endpoint"] = enriched.facility_id.isin(ids)
    enriched.to_file(folder/"resolved_site_proxies.gpkg",layer="site_proxies",index=False)
    coord = enriched.to_crs(4326)
    coord["longitude"] = coord.geometry.x; coord["latitude"] = coord.geometry.y
    pd.DataFrame(coord.drop(columns="geometry")).to_csv(folder/"site_geocode_audit.csv",index=False)
    all_d=[]; metrics={}; mixed_edges=None; snap_records=[]
    for scenario in ("explicit", "mixed"):
        graph,edges=make_graph(elements,scenario,local_rules)
        if local_rules["chippewa_bridge_way_id"] not in set(edges.osm_way_id):
            raise ValueError("Designated Chippewa bridge is missing from the network")
        snaps=snap_points(endpoint,edges,forbidden_crossings=forbidden_crossings)
        table=distances(graph,snaps,ids); table["scenario"]=scenario
        all_d.append(table)
        edges.to_file(folder/f"network_{scenario}.gpkg",layer="network_edges",index=False)
        off=table.origin_id.ne(table.destination_id)
        metrics[scenario]={"nodes":len(graph),"edges":len(edges),"edge_km":float(edges.length_m.sum()/1000),
                           "snapped_endpoints":len(snaps),"connected_ordered_pairs":int((off & table.distance_m.notna()).sum()),
                           "total_ordered_pairs":int(off.sum()),"edge_classes":edges.edge_class.value_counts().to_dict()}
        if scenario=="mixed":mixed_edges=edges
        component=components(graph)
        largest=max(component.values())
        main_edges=edges.loc[edges.u.map(component).eq(largest)].reset_index(drop=True)
        main_tree=STRtree(list(main_edges.geometry))
        for _,site in endpoint.iterrows():
            fid=site.facility_id; snap=snaps.get(fid)
            idx=int(main_tree.nearest(site.geometry))
            snap_records.append({"scenario":scenario,"facility_id":fid,"nearest_snap_m":snap[5] if snap else None,
                                 "snapped_component_nodes":component[snap[1]] if snap else None,
                                 "nearest_largest_component_m":main_edges.geometry.iloc[idx].distance(site.geometry),
                                 "largest_component_nodes":largest,"snap_limit_m":SNAP_LIMIT_M})
        if scenario=="mixed":
            # Explicit sensitivity only: nearest edge in the largest component,
            # with a longer unverified connector. Do not repair graph topology.
            key="mixed_main_component_150m"
            alt=snap_points(endpoint,main_edges,SENSITIVITY_SNAP_M,forbidden_crossings=forbidden_crossings)
            alt_table=distances(graph,alt,ids);alt_table["scenario"]=key;all_d.append(alt_table)
            off=alt_table.origin_id.ne(alt_table.destination_id)
            metrics[key]={"snapped_endpoints":len(alt),"connected_ordered_pairs":int((off & alt_table.distance_m.notna()).sum()),
                          "total_ordered_pairs":int(off.sum()),"snap_limit_m":SENSITIVITY_SNAP_M,"largest_component_nodes":largest}
    pd.DataFrame(snap_records).to_csv(folder/"site_network_snap_audit.csv",index=False)
    table=pd.concat(all_d,ignore_index=True)
    table["proxy_minutes_at_4_kmh"]=table.distance_m/(WALK_KMH*1000/60)
    table.to_csv(folder/"inter_site_distance_matrix_long.csv",index=False)
    for scenario in metrics:
        wide=table.loc[table.scenario.eq(scenario)].pivot(index="origin_id",columns="destination_id",values="distance_m")
        wide.to_csv(folder/f"distance_matrix_{scenario}_m.csv")
    origins = [fid for fid in ("NB08","NB09") if fid in ids]
    catch=[]
    for s in metrics:
        for origin in origins:
            subset=table.loc[table.scenario.eq(s)&table.origin_id.eq(origin)&table.destination_id.ne(origin)]
            for mins in (5,10,15,30):
                reach=set(subset.loc[subset.proxy_minutes_at_4_kmh.le(mins),"destination_id"])
                eligible=audit.loc[audit.facility_id.isin(reach)&audit.endpoint_class.ne("not_public_endpoint")]
                connected=int(subset.distance_m.notna().sum())
                catch.append({"scenario":s,"origin_id":origin,"minutes_assumed":mins,"distance_limit_m":mins*WALK_KMH*1000/60,
                              "connected_other_sites":connected,"unresolved_other_sites":len(subset)-connected,
                              "reachable_site_proxies":len(reach) if connected else None,
                              "reachable_direct_or_intake_program_entries":int(eligible.endpoint_class.eq("direct_or_intake").sum()) if connected else None,
                              "reachable_conditional_program_entries":int(eligible.endpoint_class.eq("conditional_access").sum()) if connected else None})
    pd.DataFrame(catch).to_csv(folder/"shelter_network_catchments.csv",index=False)
    # Descriptive centralization: median distance to other *connected* public or
    # conditional access sites; always report denominator, not a siting objective.
    off=table.loc[table.origin_id.ne(table.destination_id)]
    diag=off.groupby(["scenario","origin_id"]).distance_m.agg(["count","median","min"]).reset_index()
    diag.rename(columns={"count":"connected_other_sites","median":"median_connected_distance_m","min":"nearest_connected_site_m"}).to_csv(folder/"site_connectivity_summary.csv",index=False)
    fig,axes=plt.subplots(1,3,figsize=(19,8)); fig.subplots_adjust(left=.16,right=.94,top=.81,bottom=.21,wspace=.25)
    labels=[f"{x[2:]} {SHORT_NAMES.get(x,x)}" for x in ids]
    vmax=max(1,table.distance_m.max()/1000)
    for ax,s in zip(axes,metrics):
        wide=table.loc[table.scenario.eq(s)].pivot(index="origin_id",columns="destination_id",values="distance_m").reindex(index=ids,columns=ids)/1000
        cmap=plt.get_cmap("viridis").copy();cmap.set_bad("#E4E8EB")
        im=ax.imshow(wide,cmap=cmap,vmin=0,vmax=vmax)
        ax.set_xticks(range(len(ids)),[x[2:] for x in ids],rotation=90); ax.set_yticks(range(len(ids)),labels if s=="explicit" else [x[2:] for x in ids],fontsize=8)
        ax.set_title({"explicit":"Explicit pedestrian tags","mixed":"Mixed street/path assumptions","mixed_main_component_150m":"Sensitivity: 150 m main-component snap"}[s],fontsize=11,loc="left")
    fig.colorbar(im,ax=axes,shrink=.7,label="Proxy network separation (km)")
    _heading(fig,"North Bay | Inter-site network separation","Gray: no representable route. Right panel intentionally relaxes the unverified connector assumption.",
             "© OpenStreetMap contributors (ODbL). Address-to-network connectors assumed; no entrance verification or guarantee of safe walking.")
    _save(plt,fig,folder,"01_network_distance_matrices.png")
    # Municipal candidate map: set-valued service bubbles on the mixed graph.
    # The former evidence-only street map is no longer rendered.
    from .north_bay_candidate_map import service_domain_sets, render_candidate_map
    membership_path=root / "registry/north_bay/program_domain_membership.csv"
    membership=pd.read_csv(membership_path,dtype=str).fillna("")
    program_domains,site_sets=service_domain_sets(audit,membership)
    program_domains.to_csv(folder/"program_domain_membership.csv",index=False)
    site_sets.to_csv(folder/"site_domain_membership.csv",index=False)
    render_candidate_map(plt,folder,endpoint,site_sets,mixed_edges,corridors,road_nodes,local_rules)
    inputs=[pilot,silver,osm_manifest,osm_file,evidence,nrn,rules_path,membership_path]
    for name in ("north_bay_civic_metadata.json","north_bay_civic_item.json","north_bay_civic_targets.json","north_bay_civic_validation.json"):
        p=root/"data/bronze"/name
        if p.exists():inputs.append(p)
    result={"status":"complete_provisional_local_only","directory":str(folder),"created_utc":utc_now(),"pilot_run_id":pilot.parent.name,
            "road_rule_version":ROAD_RULE_VERSION,
            "road_rules":{"mixed_ordinary_street":"Assume roadside walking possible regardless of missing/no/separate sidewalk tags; respect explicit pedestrian/access restrictions.",
                          "highways":"Exclude longitudinal Highway 17/11 bypass and approach roads; precise exception for urban Algonquin Avenue (ref 11) ending at McKeown/Airport. Lakeshore corridor beyond Premier is excluded; other ordinary roads retain mixed rule.",
                          "crossings":"Allow mapped intersecting roads and paths, including designated Chippewa-area pedestrian bridge. Shared OSM nodes define graph connections. No arbitrary crossings or straight site connectors crossing excluded corridors."},
            "metrics":{"core_sites":len(enriched),"site_proxies":int(enriched.geometry.notna().sum()),"verified_entrances":0,"candidate_endpoints":len(ids),"site_domain_sets":site_sets.domain_set.replace("","undetermined").value_counts().to_dict(),"scenarios":metrics},
            "inputs":[{"path":str(p.relative_to(root)),**fingerprint(p)} for p in inputs],
            "products":[{"file":p.name,**fingerprint(p)} for p in sorted(folder.iterdir())],
            "limitations":"Local-only pending municipal reuse terms. OSM ODbL attribution required. Graph topology and straight connectors are provisional; no verified entrances, pedestrian safety, winter accessibility, opening times, live capacity, or demand coverage. Distances and 4 km/h times are scenario proxies, not trip guidance."}
    write_json(folder/"manifest.json",result)
    write_json(folder.parent.parent/"latest.json",{"directory":str(folder.relative_to(root)),"manifest":str((folder/"manifest.json").relative_to(root))})
    return result
