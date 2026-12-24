"""Build first-pass GTA geography, demand, and service-source extracts.

This script creates research foundation layers only. It does not infer demand at
dissemination-area scale and does not treat MOHSERLO locations as verified
capacity records.
"""

from __future__ import annotations

import html
import json
import re
import tempfile
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"

CORE_UPPER_TIERS = {
    "REGIONAL MUNICIPALITY OF DURHAM",
    "REGIONAL MUNICIPALITY OF HALTON",
    "REGIONAL MUNICIPALITY OF PEEL",
    "REGIONAL MUNICIPALITY OF YORK",
}
CORE_SINGLE_TIERS = {"CITY OF TORONTO"}
COMPARISON_SINGLE_TIERS = {"CITY OF HAMILTON"}

PHU_SCOPE = {
    "Toronto Public Health": "core",
    "Peel Public Health": "core",
    "York Region Public Health": "core",
    "Durham Region Health Department": "core",
    "Halton Region Health Department": "core",
    "Hamilton Public Health Services": "comparison",
}

BNL_SCOPE = {
    "City of Toronto": "core",
    "Regional Municipality of Peel": "core",
    "Regional Municipality of York": "core",
    "Regional Municipality of Durham": "core",
    "Regional Municipality of Halton": "core",
    "City of Hamilton": "comparison",
}


def extract_shapefile(archive: Path, shapefile_name: str, destination: Path) -> Path:
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(destination)
    matches = list(destination.rglob(shapefile_name))
    if len(matches) != 1:
        raise ValueError(f"Expected one {shapefile_name} in {archive}, found {len(matches)}")
    return matches[0]


def clean_html(value: object) -> str:
    text = "" if pd.isna(value) else str(value)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def parse_fao_bnl(path: Path) -> pd.DataFrame:
    raw = pd.read_excel(path, sheet_name="BNL Data", header=None)

    counts = raw.iloc[3:, 0:7].copy()
    counts.columns = [
        "rank_2024_25",
        "service_manager",
        "count_2022_23",
        "count_2023_24",
        "count_2024_25",
        "count_change",
        "count_percent_change",
    ]
    rates = raw.iloc[3:, 9:16].copy()
    rates.columns = [
        "rate_rank_2024_25",
        "service_manager",
        "rate_2022_23_per_100k",
        "rate_2023_24_per_100k",
        "rate_2024_25_per_100k",
        "rate_change_per_100k",
        "rate_percent_change",
    ]

    counts = counts.loc[counts["service_manager"].isin(BNL_SCOPE)].copy()
    rates = rates.loc[rates["service_manager"].isin(BNL_SCOPE)].copy()
    result = counts.merge(rates, on="service_manager", how="left", validate="one_to_one")
    result["scope_class"] = result["service_manager"].map(BNL_SCOPE)
    result["source_measure"] = "known individuals on By-Name List during fiscal year"
    result["observed_or_modelled"] = "observed administrative count"
    return result.sort_values(["scope_class", "service_manager"]).reset_index(drop=True)


def main() -> None:
    geography_dir = INTERIM / "geography"
    homelessness_dir = INTERIM / "homelessness"
    services_dir = INTERIM / "services"
    socioeconomic_dir = INTERIM / "socioeconomic"
    for directory in (geography_dir, homelessness_dir, services_dir, socioeconomic_dir):
        directory.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="on_mha_foundation_") as temporary:
        temp = Path(temporary)
        municipal_path = extract_shapefile(
            RAW / "geography" / "municipal" / "MUNICLOW.zip",
            "MUNIC_BND_LOWER_AND_SINGLE.shp",
            temp / "municipal",
        )
        phu_path = extract_shapefile(
            RAW / "geography" / "phu" / "MOHPHUB.zip",
            "MOH_PHU_BOUNDARY_FT.shp",
            temp / "phu",
        )
        service_path = extract_shapefile(
            RAW / "services" / "mohserlo" / "MOHSERLO.zip",
            "MOH_SERVICE_LOCATION.shp",
            temp / "services",
        )
        da_path = extract_shapefile(
            RAW / "geography" / "statcan" / "lda_000b21a_e.zip",
            "lda_000b21a_e.shp",
            temp / "da",
        )

        municipalities = gpd.read_file(municipal_path)
        core_mask = municipalities["NAME_E"].isin(CORE_SINGLE_TIERS) | municipalities[
            "UPR_TIER_E"
        ].isin(CORE_UPPER_TIERS)
        comparison_mask = municipalities["NAME_E"].isin(COMPARISON_SINGLE_TIERS)
        gta_municipalities = municipalities.loc[core_mask | comparison_mask].copy()
        gta_municipalities["scope_class"] = "core"
        gta_municipalities.loc[comparison_mask.loc[gta_municipalities.index], "scope_class"] = (
            "comparison"
        )
        # The source contains separate mainland and island records. Treat each
        # municipality as one network demand area while preserving multipart geometry.
        gta_municipalities = gta_municipalities.dissolve(
            by=["NAME_E", "UPR_TIER_E", "scope_class"],
            as_index=False,
            dropna=False,
        )
        gta_municipalities.to_file(
            geography_dir / "gta_municipalities.gpkg",
            layer="municipalities",
            driver="GPKG",
        )

        phus = gpd.read_file(phu_path)
        gta_phus = phus.loc[phus["NAME_ENG"].isin(PHU_SCOPE)].copy()
        gta_phus["scope_class"] = gta_phus["NAME_ENG"].map(PHU_SCOPE)
        gta_phus.to_file(
            geography_dir / "gta_public_health_units.gpkg",
            layer="public_health_units",
            driver="GPKG",
        )

        scope_union = gta_municipalities[["scope_class", "geometry"]].dissolve(
            by="scope_class", as_index=False
        )
        services = gpd.read_file(service_path, bbox=tuple(gta_municipalities.total_bounds))
        service_join = gpd.sjoin(
            services,
            gta_municipalities[["NAME_E", "UPR_TIER_E", "scope_class", "geometry"]],
            how="inner",
            predicate="within",
        ).drop(columns="index_right")
        service_join.to_file(
            services_dir / "gta_mohserlo_all.gpkg",
            layer="service_locations",
            driver="GPKG",
        )
        relevant = service_join.loc[
            service_join["SERV_TYPE"].str.contains(
                r"mental health|addiction|hospital|community health|indigenous health",
                case=False,
                na=False,
            )
        ].copy()
        relevant.to_file(
            services_dir / "gta_mohserlo_planning_subset.gpkg",
            layer="service_locations",
            driver="GPKG",
        )

        da_scope = scope_union.to_crs(gpd.read_file(da_path, rows=1).crs)
        da_bbox = tuple(da_scope.total_bounds)
        dissemination_areas = gpd.read_file(da_path, bbox=da_bbox)
        scope_geometry = da_scope.geometry.union_all()
        dissemination_areas = dissemination_areas.loc[
            dissemination_areas.geometry.representative_point().within(scope_geometry)
        ].copy()
        on_marg = pd.read_excel(
            RAW / "socioeconomic" / "on_marg" / "index-on-marg-2021.xlsx",
            sheet_name="DA_2021",
            dtype={"DAUID": "string"},
        )
        dissemination_areas["DAUID"] = dissemination_areas["DAUID"].astype("string")
        da_on_marg = dissemination_areas.merge(
            on_marg,
            on="DAUID",
            how="left",
            validate="one_to_one",
            indicator=True,
        )
        da_on_marg.to_file(
            socioeconomic_dir / "gta_da_on_marg_2021.gpkg",
            layer="da_on_marg",
            driver="GPKG",
        )

    bnl = parse_fao_bnl(
        RAW / "homelessness" / "fao" / "BNL-Data-by-Service-Manager-Area-EN.xlsx"
    )
    bnl.to_csv(homelessness_dir / "gta_bnl_service_managers.csv", index=False)

    service_managers = pd.read_csv(
        RAW / "ontario" / "service_managers" / "find_your_local_sm_english.csv"
    )
    for column in service_managers.columns:
        service_managers[column] = service_managers[column].map(clean_html)
    scope_pattern = "Toronto|Peel|York|Durham|Halton|Hamilton"
    gta_service_managers = service_managers.loc[
        service_managers["Service manager"].str.contains(scope_pattern, case=False, na=False)
    ].copy()
    gta_service_managers.to_csv(
        geography_dir / "gta_municipality_service_manager_lookup.csv", index=False
    )

    summary = {
        "core_municipalities": int(
            (gta_municipalities["scope_class"] == "core").sum()
        ),
        "comparison_municipalities": int(
            (gta_municipalities["scope_class"] == "comparison").sum()
        ),
        "selected_phus": int(len(gta_phus)),
        "mohserlo_all_locations": int(len(service_join)),
        "mohserlo_planning_subset_locations": int(len(relevant)),
        "gta_dissemination_areas": int(len(da_on_marg)),
        "on_marg_matched": int((da_on_marg["_merge"] == "both").sum()),
        "on_marg_unmatched": int((da_on_marg["_merge"] != "both").sum()),
        "bnl_service_manager_rows": int(len(bnl)),
    }
    (INTERIM / "foundation_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

