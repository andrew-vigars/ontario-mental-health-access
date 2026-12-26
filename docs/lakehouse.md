# Local medallion lakehouse

The active Northern Ontario/Barrie study uses a **file-based** bronze, silver
and gold architecture. This is not a distributed database or a Delta/Iceberg
transactional lakehouse. It is deliberately small and can evolve to GeoParquet
and Parquet when useful; neither a database nor an optimization solver is
required for the initial work.

## Layout and responsibilities

```text
data/
  bronze/sources/
    statcan_population/2021.0.0/
    statcan_da/2021.0.0/
    mohserlo/initial/
    nrn/2024.0.0/ON/
  bronze/northern/<run_id>/
    manifest.json
  silver/northern/<run_id>/
    manifest.json
    study_regions.gpkg
    study_origins.gpkg
    dissemination_areas.gpkg
    service_directory_audit.gpkg  # All source rows, scope status and reason
    service_locations.gpkg        # Direct MHA scope only
  gold/northern/<run_id>/
    manifest.json
    municipal_service_inventory.csv
    foundation_summary.json
  gold/northern/latest.json
  raw/        # legacy project source files, unchanged
  interim/    # legacy spatial products, unchanged
  processed/  # legacy outputs, unchanged
```

| Layer | Responsibility | Initial format |
|---|---|---|
| Bronze | Project-owned source snapshots, identity, byte count, hash and provenance | Original ZIP/CSV/shapefile/GeoPackage and JSON manifests |
| Silver | Census geography and population, origin proxies, service directory spatial join, auditable core-service filter | GeoPackage (EPSG:3347) |
| Gold | CSD-level direct-service record counts and summary, read from persisted scoped silver table | CSV and JSON |

Bronze now holds **project-owned source snapshots** under `data/bronze/sources/`.
The source acquisition command uses independently registered public URLs or a
one-time offline import. The build no longer references the GeoCANOE repository
or its cache. Required source files are hashed before and after the silver build.
The optional NRN snapshot is validated on acquisition and cataloged as an unused
future reference, not a consumed input; its large file is not rehashed on each
analytical run. The existing raw source paths remain unchanged so legacy workflows
still work. See [bronze acquisition](bronze_acquisition.md).

Each build receives a unique run ID shared across all three layers. Existing
runs are never overwritten. The silver manifest links to the exact bronze
manifest and the gold manifest links to the exact silver manifest, including
SHA-256 digests. Output products have their own hashes, schema or row counts.
`latest.json` updates only after the gold validation succeeds; incomplete
directories are not published as the latest run. No historical run or cache
data is automatically deleted. Generated contents, including absolute source
paths, are ignored by Git.

## Local workflow

From the repository root, with the project installed into your Python environment:

```powershell
python -m pip install -e ".[dev]"
on-mha acquire
on-mha build
on-mha status
python -m pytest
```

Once snapshots have been acquired, rebuilds need only `on-mha build`. To work
directly from the checkout without installing:

```powershell
$env:PYTHONPATH = "src"
python -m on_mentalhealth acquire --offline
python -m on_mentalhealth build
python -m on_mentalhealth status
```

The optional `parquet` dependency is reserved for later GeoParquet support;
it does not change the current storage format. No new source download is
performed by a lakehouse build.

The [core service scope](service_scope.md) excludes unrelated and generic
healthcare records from active analysis. MOHSERLO detail classifications identify
mental health, addiction and combined MHA records. Other source records remain
in the silver audit, including review candidates. Missing homelessness and
specific treatment inventories are explicitly unknown, not zero.

## Initial descriptive plots

Install the optional plotting extra and render plots from the latest completed
gold run (or select one with `--run-id`):

```powershell
uv sync --extra dev --extra plots
uv run on-mha plot
```

Each plot suite is separately versioned under
`data/gold/plots/northern/<source_run_id>/<plot_run_id>/`. It reads the
municipal gold CSV and joins its CSD IDs to the linked silver geometries and
origin proxies; no source acquisition, analysis rebuild or in-place change to
the completed gold run is required. A manifest records input and output hashes.

- `01_service_type_inventory.png`: count of in-scope records by mutually exclusive MHA detail class.
- `02_mha_directory_coverage.png`: CSD and known-population shares by local
  mental health and addiction (MHA) organization directory-record presence.
- `03_mha_records_vs_population.png`: CSD population (log scale) versus MHA
  organization record counts; excludes unknown/zero population and unknown counts.
- `04_mha_municipality_map.png`: count-proportional symbols at CSD origins,
  with full study extent and southeastern detail (Ontario Lambert, EPSG:3161).
- `05_city_*.png`: maps of actual source-record coordinates (not CSD origins)
  for the five largest CSDs by known 2021 population: Greater Sudbury, Barrie,
  Thunder Bay, Sault Ste. Marie and North Bay. Municipal and detail panels
  include DA boundaries; coincident coordinates are grouped with class-coloured symbols.

Older pre-scope gold runs are preserved but cannot produce the scoped maps;
run `on-mha build` first to generate the new schema.

These figures count directory records, not staffed capacity, operating hours,
unique programmes, demand, or travel access. The coverage figure preserves
unknown counts and reports how many CSDs have missing census population.

## Validation and limitations

- Source files are fingerprinted and required files must exist.
- CSD, DA, origin and provider record identifiers are unique and their
  relationships are validated. Silver spatial outputs use EPSG:3347 and maps EPSG:3161.
- CSD region geometries must be valid; origins must lie within their own CSD.
- Gold counts must reconcile exactly to silver directory records. Counts are
  missing where a CSD has no mapped geometry, rather than inferred as zero.
- Population shortages or unavailable values remain null. A directory count
  is not treatment capacity, current operating status, or observed demand.
- Accessibility routing, verified program modalities and health/homelessness
  context remain future steps. No facility placement or optimization is used.
