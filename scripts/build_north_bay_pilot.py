"""Join manually curated North Bay program evidence to local directory coordinates.

No geocoding, downloading or change to the regional gold inventory. Missing
coordinates remain null. The map-ready subset is provisional until entrances
and access modalities are confirmed.
"""
from pathlib import Path
import json

import geopandas as gpd
import pandas as pd

from on_mentalhealth.lakehouse import latest_run, new_run_id
from on_mentalhealth.provenance import fingerprint, write_json, utc_now

ROOT = Path(__file__).resolve().parents[1]
CSD = "3548044"
EVIDENCE_CHECKED = "2026-12-24"


def main():
    latest = latest_run(ROOT)
    run = latest["run_id"]
    silver = (ROOT / latest["manifests"]["silver"]).parent
    manifest = json.loads((silver / "manifest.json").read_text(encoding="utf-8"))
    products = {p["file"]: p for p in manifest["products"]}
    for name in ("service_directory_audit.gpkg", "service_locations.gpkg"):
        if fingerprint(silver / name) != {k: products[name][k] for k in ("bytes", "sha256")}:
            raise ValueError(f"Silver product does not match manifest: {name}")
    audit = gpd.read_file(silver / "service_directory_audit.gpkg", layer="mohserlo_audit").to_crs(4326)
    audit = audit.loc[audit.csduid.astype(str).eq(CSD)].copy()
    audit["OGF_ID"] = audit.OGF_ID.astype(str)
    audit["latitude"] = audit.geometry.y
    audit["longitude"] = audit.geometry.x
    registry = ROOT / "registry/north_bay"
    facilities = pd.read_csv(registry / "facilities.csv", dtype=str).fillna("")
    programs = pd.read_csv(registry / "programs.csv", dtype=str).fillna("")
    review = pd.read_csv(registry / "seed_review.csv", dtype=str).fillna("")
    if not facilities.facility_id.is_unique or not programs.program_id.is_unique or not review.ogf_id.is_unique:
        raise ValueError("Duplicate facility, program or seed ID")
    if not set(programs.facility_id) - {""} <= set(facilities.facility_id):
        raise ValueError("Orphan program facility ID")
    core_ids = set(audit.loc[audit.core_scope_status.eq("included"), "OGF_ID"])
    if set(review.ogf_id) != core_ids:
        raise ValueError("Seed review differs from the current North Bay core source IDs; update review manually")
    requested = set(facilities.coordinate_source_ogf_id) - {""}
    if not requested <= set(audit.OGF_ID):
        raise ValueError("Coordinate source ID missing in North Bay audit")
    coords = audit[["OGF_ID", "ADDRESS_1", "latitude", "longitude", "SERV_TYPE"]].rename(
        columns={"OGF_ID": "coordinate_source_ogf_id", "ADDRESS_1": "coordinate_source_address",
                 "SERV_TYPE": "coordinate_source_type"})
    enriched = facilities.merge(coords, on="coordinate_source_ogf_id", how="left", validate="many_to_one")
    enriched["csduid"] = CSD
    enriched["evidence_checked_date"] = EVIDENCE_CHECKED
    enriched["coordinate_available"] = enriched.latitude.notna() & enriched.longitude.notna()
    if not enriched.coordinate_available.eq(enriched.coordinate_source_ogf_id.ne("")).all():
        raise ValueError("Unexpected missing or invented coordinate")
    # An address/campus proxy is suitable for reconnaissance, not exact walking routing.
    enriched["walking_entrance_verified"] = False
    detailed = programs.merge(enriched[["facility_id", "facility_name", "site_role", "public_address",
                                        "coordinate_available", "coordinate_quality", "latitude", "longitude"]],
                              on="facility_id", how="left", validate="many_to_one")
    detailed["evidence_checked_date"] = EVIDENCE_CHECKED
    detailed["included_in_core_inventory"] = detailed.primary_subtype.ne("basic_needs_context")
    detailed["fixed_site_documented"] = detailed.facility_id.ne("")
    detailed["walking_entrance_verified"] = False
    detailed["potential_pedestrian_endpoint"] = detailed.delivery_access.isin({
        "site_intake", "emergency_department", "walk_in_or_phone", "access_point", "drop_in",
        "referral_or_intake", "contact_intake", "clinic_intake", "appointment", "walk_in",
        "walk_in_or_appointment", "site_access", "program_intake", "hybrid_referral", "referral"})
    context = enriched.site_role.eq("context_only")
    core = detailed.included_in_core_inventory
    metrics = {"seed_records": len(core_ids), "seed_dispositions": review.disposition.value_counts().to_dict(),
               "documented_program_rows": int(core.sum()), "context_program_rows": int((~core).sum()),
               "core_fixed_sites": int((~context).sum()), "context_sites": int(context.sum()),
               "core_sites_with_coordinate_proxy": int((~context & enriched.coordinate_available).sum()),
               "core_sites_geocode_pending": int((~context & ~enriched.coordinate_available).sum()),
               "core_program_rows_without_fixed_site": int((core & ~detailed.fixed_site_documented).sum()),
               "core_program_subtypes": detailed.loc[core, "primary_subtype"].value_counts().to_dict(),
               "walking_entrances_verified": 0}
    destination = ROOT / "data/silver/pilots/north_bay" / run / new_run_id()
    destination.mkdir(parents=True, exist_ok=False)
    enriched.to_csv(destination / "facilities.csv", index=False)
    detailed.to_csv(destination / "program_inventory.csv", index=False)
    review.to_csv(destination / "seed_review.csv", index=False)
    geo = enriched.loc[enriched.coordinate_available].copy()
    gpd.GeoDataFrame(geo, geometry=gpd.points_from_xy(geo.longitude, geo.latitude), crs=4326).to_file(
        destination / "facility_proxies.gpkg", layer="facility_proxies", driver="GPKG", index=False)
    result = {"status": "provisional", "source_run_id": run, "created_utc": utc_now(),
              "evidence_checked_date": EVIDENCE_CHECKED, "directory": str(destination), "metrics": metrics,
              "inputs": [{"path": str(p.relative_to(ROOT)), **fingerprint(p)} for p in
                         [registry / "facilities.csv", registry / "programs.csv", registry / "seed_review.csv", silver / "manifest.json"]],
              "products": [{"file": p.name, **fingerprint(p)} for p in sorted(destination.iterdir())],
              "limitations": "Manual primary/secondary evidence scan, not complete registry. Address proxies (including campus) are not verified pedestrian entrances. Capacities have mixed units and dates; do not sum across programs. No live availability or routing."}
    write_json(destination / "manifest.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
