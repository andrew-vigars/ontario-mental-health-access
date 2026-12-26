"""Build a descriptive northern Ontario foundation from existing local sources.

No downloads, optimization or service-capacity inference. The external cache is
read only. The study units are 2021 CSDs, including reserves and unorganized
territories. Their geometry is reconstructed from the 2021 DA hierarchy.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import tempfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from .geo import extract_shapefile

DEFAULT_CACHE = os.environ.get("GEOTEMOA_BRONZE_CACHE")
NORTH_CDS = {"3548", "3549", "3551", "3552", "3553", "3554", "3556", "3557", "3558", "3559", "3560"}
CORRIDOR_CDS = {"3544", "3543"}  # Muskoka and Simcoe; Simcoe is cut at Barrie.
BARRIE = "3543042"
RELEVANT_TYPES = {
    "Mental Health and Addiction Organization",
    "Hospital",
    "Community Health Centre",
    "Indigenous Primary Health Care Organization",
    "Community Support Service",
    "Nursing Station",
}


def census_tables(cache: Path):
    """Compatibility adapter for the earlier external-cache build."""
    folder = cache / "residential/2021.0.0"
    return read_census(population_dir=folder, boundary_dir=folder)


def read_census(population_dir: Path, boundary_dir: Path):
    table = pd.read_csv(population_dir / "98100015.csv", dtype={"DGUID": str, "Coordinate": str})
    popcol = next(c for c in table if ": Population, 2021" in c)
    table = table.rename(columns={popcol: "population_2021"})
    table["population_2021"] = pd.to_numeric(table["population_2021"], errors="coerce")
    csd = table.loc[table.DGUID.str.startswith("2021A000535"), ["DGUID", "GEO", "population_2021"]].copy()
    csd["csduid"] = csd.DGUID.str[-7:]
    csd["cduid"] = csd.csduid.str[:4]
    csd = csd.rename(columns={"GEO": "csd_name", "DGUID": "csd_dguid"})
    cds = table.loc[table.DGUID.str.startswith("2021A000335"), ["DGUID", "GEO"]].copy()
    cds["cduid"] = cds.DGUID.str[-4:]
    csd = csd.merge(cds[["cduid","GEO"]].rename(columns={"GEO":"cd_name"}), on="cduid", validate="many_to_one")
    # Use published parent member IDs, not an assumed prefix of a DA number.
    geo_members = {}
    with (population_dir / "98100015_MetaData.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.reader(f):
            if len(r) == 10 and r[0] == "1" and r[3].isdigit() and r[2].startswith("[35"):
                geo_members[r[3]] = (r[2].strip("[]"), r[4])
    parents = {}
    for member, (code, parent) in geo_members.items():
        if len(code) == 8:
            parent_code = geo_members[parent][0]
            if len(parent_code) != 7:
                raise ValueError(f"Unexpected parent for DA {code}: {parent_code}")
            parents[code] = parent_code
    da = gpd.read_file(boundary_dir / "lda_000b21a_e.shp", where="PRUID = '35'")
    da["csduid"] = da.DAUID.map(parents)
    if da.csduid.isna().any():
        raise ValueError("DA geometry missing published CSD parent")
    if not da.DAUID.is_unique:
        raise ValueError("Duplicate DA geometries")
    da = da.merge(table[["DGUID", "population_2021"]], on="DGUID", how="left", validate="one_to_one")
    da.geometry = da.geometry.make_valid()
    # Keep source polygons; DA representative points are interior proxies,
    # not actual residential coordinates.
    da_points = da.geometry.representative_point()
    da["x"] = da_points.x
    da["y"] = da_points.y
    return csd, da, parents


def select_regions(csd, da):
    relevant = da.loc[da.csduid.str[:4].isin(NORTH_CDS | CORRIDOR_CDS)].copy()
    records = []
    for csduid, group in relevant.groupby("csduid"):
        valid = group.population_2021.notna() & (group.population_2021 > 0)
        if valid.any():
            weights = group.loc[valid, "population_2021"]
            x = np.average(group.loc[valid, "x"], weights=weights)
            y = np.average(group.loc[valid, "y"], weights=weights)
            # Choose a populated DA representative point nearest the weighted
            # centre so the access proxy remains within the CSD.
            chosen = ((group.loc[valid, "x"] - x)**2 + (group.loc[valid, "y"] - y)**2).idxmin()
            origin = Point(group.loc[chosen, "x"], group.loc[chosen, "y"])
            method = "populated_DA_nearest_weighted_centre"
        else:
            x = y = np.nan
            origin = group.geometry.union_all().representative_point()
            method = "geometric_representative_point_no_positive_DA_population"
        records.append({"csduid": csduid, "centre_x": x, "centre_y": y,
                        "origin_method": method, "origin": origin,
                        "da_count": len(group), "da_population_missing": int(group.population_2021.isna().sum()),
                        "da_population_sum": group.population_2021.sum(min_count=1)})
    origins = gpd.GeoDataFrame(records, geometry="origin", crs=da.crs)
    centres = gpd.GeoSeries([Point(x,y) if np.isfinite(x) and np.isfinite(y) else geom
                             for x,y,geom in zip(origins.centre_x,origins.centre_y,origins.origin)],
                            crs=da.crs).to_crs(4326)
    origins["scope_latitude"] = centres.y
    cutoff = float(origins.loc[origins.csduid.eq(BARRIE), "scope_latitude"].iloc[0])
    registry = csd.merge(origins.drop(columns="origin"), on="csduid", how="left", validate="one_to_one")
    included = registry.cduid.isin(NORTH_CDS | {"3544"}) | (
        registry.cduid.eq("3543") & ((registry.scope_latitude >= cutoff) | registry.csduid.eq(BARRIE))
    )
    # Simcoe CSDs with no geographic proxy require review, not inferred inclusion.
    selected = registry.loc[included].copy()
    selected["scope_class"] = np.where(selected.cduid.isin(NORTH_CDS), "northern_ontario",
                                      np.where(selected.cduid.eq("3544"), "muskoka", "simcoe_barrie_cutoff"))
    selected["geometry_available"] = selected.da_count.notna()
    selected["da_population_difference"] = selected.population_2021 - selected.da_population_sum
    da_selected = relevant.loc[relevant.csduid.isin(selected.csduid)].copy()
    polygons = da_selected[["csduid","geometry"]].dissolve(by="csduid", as_index=False)
    regions = gpd.GeoDataFrame(selected.merge(polygons, on="csduid", how="left", validate="one_to_one"),
                               geometry="geometry", crs=da.crs)
    region_origins = origins.loc[origins.csduid.isin(selected.csduid)].merge(
        selected[["csduid","csd_name","cduid","population_2021","scope_class"]],
        on="csduid", validate="one_to_one")
    return regions, region_origins, da_selected, cutoff


def prepare_services(regions, archive: Path):
    """Join the source directory's points to the study CSDs."""
    with tempfile.TemporaryDirectory(prefix="north_mha_") as temp:
        path = extract_shapefile(archive, "MOH_SERVICE_LOCATION.shp", Path(temp))
        all_sites = gpd.read_file(path).to_crs(regions.crs)
    regions_known = regions.loc[regions.geometry.notna(), ["csduid", "csd_name", "geometry"]]
    sites = gpd.sjoin(all_sites, regions_known, how="inner", predicate="within").drop(columns="index_right")
    if not sites.OGF_ID.is_unique:
        raise ValueError("Duplicate service source identifiers after spatial join")
    sites["planning_candidate"] = sites.SERV_TYPE.isin(RELEVANT_TYPES)
    return sites, sorted(all_sites.SERV_TYPE.dropna().unique())


def municipal_inventory(regions, sites, service_types):
    """Count source directory records, not verified operational capacity."""
    counts = (sites.groupby(["csduid", "SERV_TYPE"]).size().unstack(fill_value=0)
              .reindex(columns=service_types, fill_value=0))
    counts.columns = ["locations_" + c.lower().replace(" ", "_").replace("-", "_") for c in counts.columns]
    stats = regions[["csduid", "csd_name", "cd_name", "scope_class", "population_2021", "geometry_available"]].merge(
        counts, on="csduid", how="left", validate="one_to_one")
    for c in counts.columns:
        stats[c] = stats[c].fillna(0).where(stats.geometry_available).astype("Int64")
    return stats


def build_services(regions, output: Path, archive: Path):
    """Legacy export retained for the pre-medallion workflow."""
    sites, service_types = prepare_services(regions, archive)
    sites.to_file(output / "service_locations.gpkg", layer="mohserlo_locations", driver="GPKG")
    municipal_inventory(regions, sites, service_types).to_csv(
        output / "municipal_service_inventory.csv", index=False)
    return sites



def legacy_main(project_root: Path):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE, help="GeoTEMOA bronze cache (read only); defaults to GEOTEMOA_BRONZE_CACHE")
    args = parser.parse_args()
    if args.cache is None:
        parser.error("Provide --cache or set GEOTEMOA_BRONZE_CACHE to the GeoTEMOA bronze cache directory")
    args.cache = Path(args.cache).expanduser().resolve()
    output = project_root / "data/interim/northern"
    output.mkdir(parents=True, exist_ok=True)
    csd, da, parents = census_tables(args.cache)
    regions, origins, selected_da, cutoff = select_regions(csd, da)
    regions.to_file(output / "study_regions.gpkg", layer="csd_regions", driver="GPKG")
    origins.to_file(output / "study_origins.gpkg", layer="csd_origins", driver="GPKG")
    regions.drop(columns="geometry").to_csv(output / "study_region_registry.csv", index=False)
    sites = build_services(regions, output, project_root / "data/raw/services/mohserlo/MOHSERLO.zip")
    road_path = args.cache / "nrn/2024.0.0/ON/NRN_ON_18_0_GPKG_en.gpkg"
    if not road_path.is_file():
        raise FileNotFoundError(road_path)
    summary = {
        "study_scope": "11 northern census divisions + Muskoka + Simcoe CSDs at/north of Barrie",
        "barrie_cutoff_latitude": cutoff,
        "csds": int(len(regions)),
        "csds_with_geometry": int(regions.geometry.notna().sum()),
        "csds_missing_population": int(regions.population_2021.isna().sum()),
        "csds_with_zero_population": int(regions.population_2021.eq(0).sum()),
        "population_2021_known_total": int(regions.population_2021.sum()),
        "da_geometry_count": int(len(selected_da)),
        "da_population_missing": int(selected_da.population_2021.isna().sum()),
        "csd_da_population_total_mismatches": int(regions.da_population_difference.fillna(0).ne(0).sum()),
        "service_location_records": int(len(sites)),
        "mental_health_addiction_organization_records": int(sites.SERV_TYPE.eq("Mental Health and Addiction Organization").sum()),
        "hospital_records": int(sites.SERV_TYPE.eq("Hospital").sum()),
        "planning_candidate_records": int(sites.planning_candidate.sum()),
        "scope_counts": regions.scope_class.value_counts().to_dict(),
        "source_cache": str(args.cache),
        "population_source": "residential/2021.0.0/98100015.csv",
        "hierarchy_source": "residential/2021.0.0/98100015_MetaData.csv",
        "geometry_source": "residential/2021.0.0/lda_000b21a_e.shp",
        "service_source": "data/raw/services/mohserlo/MOHSERLO.zip",
        "road_source": str(road_path),
        "road_layer": "NRN_ON_18_0_ROADSEG",
        "routing_status": "road source referenced; routing not performed",
    }
    (output / "foundation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
