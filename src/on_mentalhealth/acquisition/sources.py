"""Acquire project-owned bronze snapshots independently of GeoCANOE.

Adapted from GeoCANOE's residential and NRN acquisition modules. Only the
Ontario road archive and required census / service data are supported here.
"""
from __future__ import annotations

import csv
import json
import shutil
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pyogrio

from ..provenance import fingerprint, utc_now, write_json
from .archives import extract_selected
from .download import download_file

CORE_SOURCES = ("statcan_population_2021", "statcan_da_2021", "mohserlo")
ROAD_SOURCE = "nrn_ontario_2024"
ALL_SOURCES = (*CORE_SOURCES, ROAD_SOURCE)
GEOCANOE_LAYOUT = {
    "statcan_population_2021": "residential/2021.0.0",
    "statcan_da_2021": "residential/2021.0.0",
    ROAD_SOURCE: "nrn/2024.0.0/ON",
}


@dataclass(frozen=True)
class BronzeInputs:
    population_dir: Path
    boundary_dir: Path
    services_archive: Path
    road_file: Path
    road_layer: str = "NRN_ON_18_0_ROADSEG"


def source_registry(root: Path) -> dict:
    with (root / "registry/bronze_sources.toml").open("rb") as stream:
        return tomllib.load(stream)["sources"]


def source_directory(root: Path, spec: dict) -> Path:
    base = (root / "data/bronze/sources").resolve()
    target = (base / spec["directory"]).resolve()
    if target == base or not target.is_relative_to(base):
        raise ValueError("Bronze source path escapes the local source store")
    for name in [spec["archive"], *spec["files"], *spec.get("optional_files", [])]:
        if Path(name).name != name or "/" in name or "\\" in name or name in {".", ".."}:
            raise ValueError(f"Invalid source filename: {name}")
    return target


def local_inputs(root: Path) -> BronzeInputs:
    specs = source_registry(root)
    paths = {source_id: source_directory(root, specs[source_id]) for source_id in ALL_SOURCES}
    return BronzeInputs(paths[CORE_SOURCES[0]], paths[CORE_SOURCES[1]],
                        paths["mohserlo"] / specs["mohserlo"]["archive"],
                        paths[ROAD_SOURCE] / specs[ROAD_SOURCE]["files"][0])


def validate_source(source_id: str, folder: Path) -> dict:
    if source_id == "statcan_population_2021":
        with (folder / "98100015.csv").open(encoding="utf-8-sig", newline="") as stream:
            header = set(next(csv.reader(stream)))
        required = {"REF_DATE", "GEO", "DGUID", "Coordinate",
                    "Population and dwelling counts (5): Population, 2021 [1]"}
        if not required.issubset(header):
            raise ValueError("Census table missing required population and geography columns")
        with (folder / "98100015_MetaData.csv").open(encoding="utf-8-sig", newline="") as stream:
            found = any({"Classification Code", "Member ID", "Parent Member ID"}.issubset(row)
                        for row in csv.reader(stream))
        if not found:
            raise ValueError("Census metadata lacks the DA-to-CSD hierarchy fields")
        return {"population_schema": True, "hierarchy_schema": True}
    if source_id == "statcan_da_2021":
        info = pyogrio.read_info(folder / "lda_000b21a_e.shp")
        if (info["crs"] != "EPSG:3347" or info["features"] != 57932 or
                info["geometry_type"] not in {"Polygon", "MultiPolygon"} or
                not {"DAUID", "DGUID", "LANDAREA", "PRUID"}.issubset(info["fields"])):
            raise ValueError("DA boundaries differ from the expected 2021 cartographic layer")
        return {"features": int(info["features"]), "crs": info["crs"], "schema_valid": True}
    if source_id == "mohserlo":
        files = [f"MOH_SERVICE_LOCATION.{ext}" for ext in ("shp", "shx", "dbf", "prj")]
        with tempfile.TemporaryDirectory(prefix="mohserlo_validation_") as temp:
            extract_selected(folder / "MOHSERLO.zip", Path(temp), files)
            info = pyogrio.read_info(Path(temp) / files[0])
        if (info["geometry_type"] not in {"Point", "MultiPoint"} or not info["crs"] or
                info["features"] <= 0 or not {"OGF_ID", "SERV_TYPE"}.issubset(info["fields"])):
            raise ValueError("MOHSERLO archive lacks the expected point layer or fields")
        return {"features": int(info["features"]), "crs": info["crs"], "schema_valid": True}
    if source_id == ROAD_SOURCE:
        info = pyogrio.read_info(folder / "NRN_ON_18_0_GPKG_en.gpkg", layer="NRN_ON_18_0_ROADSEG")
        if (info["geometry_type"] not in {"LineString", "MultiLineString"} or info["features"] <= 0 or
                not info["crs"] or not {"ROADCLASS", "SPEED", "TRAFFICDIR"}.issubset(info["fields"])):
            raise ValueError("Ontario NRN release 18.0 lacks the expected road segment schema")
        return {"features": int(info["features"]), "crs": info["crs"], "layer": "NRN_ON_18_0_ROADSEG"}
    raise ValueError(f"Unknown source: {source_id}")


def verify_snapshot(root: Path, source_id: str, *, hash_files: bool = True) -> dict:
    spec = source_registry(root)[source_id]
    folder = source_directory(root, spec)
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Bronze source {source_id} is not acquired; run on-mha acquire")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("source_id") != source_id or manifest.get("status") != "complete":
        raise ValueError(f"Invalid source manifest: {source_id}")
    for name in spec["files"]:
        if name not in manifest["files"]:
            raise ValueError(f"Snapshot does not record required source file: {name}")
    allowed = set(spec["files"]) | set(spec.get("optional_files", [])) | {spec["archive"]}
    for name, expected in manifest["files"].items():
        if name not in allowed or not (folder / name).is_file():
            raise ValueError(f"Missing or unexpected snapshot file: {name}")
        if hash_files and fingerprint(folder / name) != expected:
            raise ValueError(f"Bronze snapshot hash mismatch: {source_id}/{name}")
    return manifest


def _import_geocanoe(source_id: str, spec: dict, cache: Path, staging: Path) -> bool:
    if source_id not in GEOCANOE_LAYOUT:
        return False
    source_folder = cache / GEOCANOE_LAYOUT[source_id]
    required = [source_folder / name for name in spec["files"]]
    if not all(path.is_file() for path in required):
        return False
    manifest_folder = source_folder.parent if source_id == ROAD_SOURCE else source_folder
    upstream_manifest = manifest_folder / "_bronze_cache_manifest.json"
    if not upstream_manifest.is_file():
        raise FileNotFoundError(f"Cannot verify cache import; missing {upstream_manifest}")
    expected = json.loads(upstream_manifest.read_text(encoding="utf-8"))["files"]
    optional = [source_folder / name for name in spec.get("optional_files", []) if (source_folder / name).is_file()]
    for path in required + optional:
        key = path.relative_to(manifest_folder).as_posix()
        shutil.copyfile(path, staging / path.name)
        if fingerprint(staging / path.name) != expected.get(key):
            raise ValueError(f"Imported cache file failed upstream hash verification: {path.name}")
    return True


def acquire_source(root: Path, source_id: str, *, import_cache: Path | None = None,
                   offline: bool = False) -> dict:
    spec = source_registry(root)[source_id]
    target = source_directory(root, spec)
    if target.exists():
        manifest = verify_snapshot(root, source_id)
        return {"source_id": source_id, "status": "reused", "directory": str(target), "files": manifest["files"]}
    legacy = root / spec["legacy_archive"] if spec.get("legacy_archive") else None
    cache_available = (import_cache is not None and source_id in GEOCANOE_LAYOUT and
                       all((import_cache / GEOCANOE_LAYOUT[source_id] / name).is_file()
                           for name in spec["files"]))
    if offline and not cache_available and not (legacy is not None and legacy.is_file()):
        raise FileNotFoundError(f"Offline acquisition lacks source {source_id}; no network request made")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Use sibling staging so a completed snapshot is published in one rename.
    staging = target.parent / f".stage-{uuid4().hex[:12]}"
    staging.mkdir()
    if import_cache is not None and _import_geocanoe(source_id, spec, import_cache, staging):
        method = "verified_cache_import"
    else:
        archive = staging / spec["archive"]
        if legacy is not None and legacy.is_file():
            shutil.copyfile(legacy, archive)
            method = "local_legacy_archive_import"
        elif offline:
            raise FileNotFoundError(f"Offline acquisition lacks source {source_id}; no network request made")
        else:
            download_file(spec["url"], archive)
            method = "publisher_download"
        if source_id != "mohserlo":
            extract_selected(archive, staging, spec["files"], spec.get("optional_files"))
    qa = validate_source(source_id, staging)
    files = {p.name: fingerprint(p) for p in sorted(staging.iterdir()) if p.is_file()}
    manifest = {"schema_version": 1, "source_id": source_id, "status": "complete",
                "captured_utc": utc_now(), "acquisition_method": method,
                "source_url": spec["url"], "official_url": spec.get("official_url", spec["url"]),
                "publisher": spec["publisher"], "licence": spec["licence"], "release": spec["release"],
                "files": files, "qa": qa}
    write_json(staging / "manifest.json", manifest)
    if target.exists():
        raise FileExistsError(target)
    staging.rename(target)
    return {"source_id": source_id, "status": "acquired", "directory": str(target), "files": files}


def acquire_sources(root: Path, ids: list[str], *, import_cache: Path | None = None,
                    offline: bool = False) -> list[dict]:
    return [acquire_source(root, source_id, import_cache=import_cache, offline=offline) for source_id in ids]
