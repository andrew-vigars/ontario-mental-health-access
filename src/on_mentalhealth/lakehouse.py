"""Versioned, file-based medallion workflow for the northern study.

Bronze contains project-owned source snapshots and per-run catalogs; silver contains
validated geospatial tables and gold contains descriptive analytical products.
The latest pointer advances only after a successful complete build.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import geopandas as gpd

from . import __version__
from .provenance import utc_now, sha256_file, fingerprint, write_json
from .northern import read_census, select_regions, prepare_services
from .service_scope import SCOPE_ID, CLASS_COLUMNS, CLASS_LABELS, CORE_TOTAL, classify_directory, core_inventory
from .acquisition.sources import CORE_SOURCES, ROAD_SOURCE, local_inputs, source_directory, source_registry, verify_snapshot

SCOPE = "northern"
LAYERS = ("bronze", "silver", "gold")


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]


def run_dirs(root: Path, run_id: str) -> dict[str, Path]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", run_id) or run_id == "latest":
        raise ValueError("Invalid run ID; use a unique alphanumeric ID with hyphens/underscores")
    dirs = {layer: root / "data" / layer / SCOPE / run_id for layer in LAYERS}
    if any(path.exists() for path in dirs.values()):
        raise FileExistsError(f"Run already exists: {run_id}")
    return dirs


def catalog_sources(root: Path) -> list[dict]:
    specs = source_registry(root)
    sources = []
    for source_id in CORE_SOURCES:
        spec = specs[source_id]
        folder = source_directory(root, spec)
        manifest = verify_snapshot(root, source_id)
        manifest_digest = sha256_file(folder / "manifest.json")
        for name in [*spec["files"], *spec.get("optional_files", [])]:
            if name not in manifest["files"]:
                continue
            path = folder / name
            sources.append({"source_id": source_id, "path": str(path), "role": "input",
                            "acquisition_manifest": str((folder / "manifest.json").relative_to(root)),
                            "acquisition_manifest_sha256": manifest_digest,
                            **manifest["files"][name]})
    # The Ontario road network is acquired independently but not yet consumed.
    road = local_inputs(root).road_file
    road_manifest = road.parent / "manifest.json"
    if road_manifest.is_file():
        verify_snapshot(root, ROAD_SOURCE, hash_files=False)
    sources.append({"source_id": ROAD_SOURCE, "path": str(road),
                    "role": "future_reference", "available": road.is_file(),
                    "bytes": road.stat().st_size if road.is_file() else None,
                    "sha256": None, "layer": "NRN_ON_18_0_ROADSEG",
                    "acquisition_manifest_sha256": sha256_file(road_manifest) if road_manifest.is_file() else None})
    return sources


def manifest_base(run_id: str, layer: str, status: str) -> dict:
    return {"schema_version": 1, "package_version": __version__, "scope": SCOPE,
            "run_id": run_id, "layer": layer, "status": status, "timestamp_utc": utc_now()}


def validate_spatial(regions, origins, da, sites) -> dict:
    if not regions.csduid.is_unique or not origins.csduid.is_unique or not da.DAUID.is_unique:
        raise ValueError("Duplicate region, origin or DA identifiers")
    known = regions.loc[regions.geometry_available].set_index("csduid")
    expected = set(known.index)
    if not set(origins.csduid) == expected:
        raise ValueError("Origin coverage differs from regions with geometry")
    if not known.geometry.is_valid.all() or known.geometry.is_empty.any():
        raise ValueError("Invalid or empty study region geometry")
    if any(frame.crs is None or frame.crs.to_epsg() != 3347 for frame in (regions, origins, da, sites)):
        raise ValueError("All spatial tables must use EPSG:3347")
    points = origins.set_index("csduid").reindex(known.index)
    if not points.geometry.within(known.geometry, align=False).all():
        raise ValueError("At least one origin is outside its assigned region")
    if not set(sites.csduid).issubset(expected) or not set(da.csduid).issubset(expected):
        raise ValueError("Unexpected CSD foreign key in silver table")
    if not sites.OGF_ID.is_unique:
        raise ValueError("Duplicate health service source identifiers")
    return {"unique_region_ids": True, "unique_origin_ids": True,
            "unique_da_ids": True, "unique_service_ids": True,
            "valid_region_geometries": True, "origins_within_assigned_regions": True,
            "all_crs_epsg": 3347, "csd_foreign_keys_valid": True}


def spatial_product(path: Path, frame: gpd.GeoDataFrame, layer: str) -> dict:
    frame.to_file(path, layer=layer, driver="GPKG", index=False)
    return {"file": path.name, "layer": layer, "format": "GPKG", "rows": len(frame),
            "crs": str(frame.crs), "columns": list(frame.columns), **fingerprint(path)}


def build_northern(root: Path, run_id: str | None = None) -> dict:
    run_id = run_id or new_run_id()
    dirs = run_dirs(root, run_id)
    sources = catalog_sources(root)
    inputs = local_inputs(root)
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=False)
    bronze = {**manifest_base(run_id, "bronze", "complete"),
              "storage": "project_owned_bronze_snapshots",
              "sources": sources}
    write_json(dirs["bronze"] / "manifest.json", bronze)
    silver_path = dirs["silver"] / "manifest.json"
    gold_path = dirs["gold"] / "manifest.json"
    write_json(silver_path, manifest_base(run_id, "silver", "building"))
    write_json(gold_path, manifest_base(run_id, "gold", "pending"))

    # Silver: run the same validated spatial logic as the legacy build.
    csd, da, _ = read_census(inputs.population_dir, inputs.boundary_dir)
    regions, origins, selected_da, cutoff = select_regions(csd, da)
    sites, service_types = prepare_services(regions, inputs.services_archive)
    audit = classify_directory(sites)
    core = audit.loc[audit.core_scope_status.eq("included")].copy()
    qa = validate_spatial(regions, origins, selected_da, audit)
    silver_products = [
        spatial_product(dirs["silver"] / "study_regions.gpkg", regions, "csd_regions"),
        spatial_product(dirs["silver"] / "study_origins.gpkg", origins, "csd_origins"),
        spatial_product(dirs["silver"] / "dissemination_areas.gpkg", selected_da, "da_regions"),
        spatial_product(dirs["silver"] / "service_directory_audit.gpkg", audit, "mohserlo_audit"),
        spatial_product(dirs["silver"] / "service_locations.gpkg", core, "mohserlo_locations"),
    ]
    # Detect a source mutation during the build rather than advertise stale provenance.
    for source in sources:
        if source["role"] == "input" and fingerprint(Path(source["path"])) != {
                "bytes": source["bytes"], "sha256": source["sha256"]}:
            raise RuntimeError(f"Bronze source changed during build: {source['source_id']}")
    silver = {**manifest_base(run_id, "silver", "complete"),
              "upstream_manifest": str((dirs["bronze"] / "manifest.json").relative_to(root)),
              "upstream_sha256": sha256_file(dirs["bronze"] / "manifest.json"),
              "products": silver_products, "qa": qa, "source_service_types": service_types,
              "service_scope": SCOPE_ID, "core_service_classes": CLASS_LABELS,
              "scope_audit_counts": audit.core_scope_status.value_counts().to_dict(),
              "barrie_cutoff_latitude": cutoff}
    write_json(silver_path, silver)

    # Gold reads the persisted silver products, not in-memory bronze-derived data.
    write_json(gold_path, manifest_base(run_id, "gold", "building"))
    stored_regions = gpd.read_file(dirs["silver"] / "study_regions.gpkg", layer="csd_regions")
    stored_sites = gpd.read_file(dirs["silver"] / "service_locations.gpkg", layer="mohserlo_locations")
    inventory = core_inventory(stored_regions, stored_sites)
    if (len(inventory) != len(stored_regions) or int(inventory[list(CLASS_COLUMNS.values())].sum().sum()) != len(stored_sites)
            or int(inventory[CORE_TOTAL].sum()) != len(stored_sites)):
        raise ValueError("Gold inventory counts do not reconcile to silver tables")
    output = dirs["gold"] / "municipal_service_inventory.csv"
    inventory.to_csv(output, index=False)
    summary = {
        "scope": SCOPE, "run_id": run_id, "csds": int(len(stored_regions)),
        "csds_missing_population": int(stored_regions.population_2021.isna().sum()),
        "population_2021_known_total": int(stored_regions.population_2021.sum()),
        "service_scope": SCOPE_ID,
        "service_location_records": int(len(stored_sites)),
        "source_directory_records_before_scope": int(len(audit)),
        "mental_health_addiction_organization_records": int(stored_sites.SERV_TYPE.eq("Mental Health and Addiction Organization").sum()),
        "core_service_class_counts": {key: int(stored_sites.core_service_class.eq(key).sum()) for key in CLASS_LABELS},
        "scope_audit_counts": audit.core_scope_status.value_counts().to_dict(),
        "homelessness_inventory_status": "not_acquired_unknown",
        "program_modality_status": "withdrawal, residential, opioid agonist treatment, crisis and harm reduction not independently verified",
        "barrie_cutoff_latitude": cutoff,
        "scope_counts": stored_regions.scope_class.value_counts().to_dict(),
        "interpretation": "Direct MHA source classifications only; missing homelessness and modality inventories are unknown, not zero. Records are not verified operational capacity.",
    }
    summary_path = dirs["gold"] / "foundation_summary.json"
    write_json(summary_path, summary)
    gold = {**manifest_base(run_id, "gold", "complete"),
            "upstream_manifest": str(silver_path.relative_to(root)),
            "upstream_sha256": sha256_file(silver_path), "service_scope": SCOPE_ID,
            "products": [{"file": output.name, "format": "CSV", "rows": len(inventory), **fingerprint(output)},
                         {"file": summary_path.name, "format": "JSON", **fingerprint(summary_path)}],
            "qa": {"municipal_service_record_counts_reconcile": True}}
    write_json(gold_path, gold)
    latest = {"scope": SCOPE, "run_id": run_id, "completed_utc": utc_now(),
              "manifests": {layer: str((path / "manifest.json").relative_to(root)) for layer, path in dirs.items()}}
    write_json(root / "data/gold" / SCOPE / "latest.json", latest)
    return {**latest, "summary": summary}


def latest_run(root: Path) -> dict:
    pointer = root / "data/gold" / SCOPE / "latest.json"
    if not pointer.is_file():
        return {"scope": SCOPE, "status": "no_completed_run"}
    latest = json.loads(pointer.read_text(encoding="utf-8"))
    manifest = root / latest["manifests"]["gold"]
    if json.loads(manifest.read_text(encoding="utf-8"))["status"] != "complete":
        raise ValueError("Latest pointer does not reference a completed gold run")
    summary = json.loads((manifest.parent / "foundation_summary.json").read_text(encoding="utf-8"))
    return {**latest, "summary": summary}
