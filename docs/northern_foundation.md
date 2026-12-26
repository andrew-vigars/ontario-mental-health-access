# Northern Ontario descriptive service foundation

> Historical foundation workflow. The active medallion build now uses
> independent local bronze snapshots; see [bronze acquisition](bronze_acquisition.md)
> and [lakehouse](lakehouse.md). The compatibility script below retains the
> original external-cache layout only for reproducing legacy outputs.
> The active service definition is documented in [core service scope](service_scope.md).

This separate, non-optimization study area leaves existing GTA work unchanged.
All inputs already exist locally; no external acquisition or cache modification
is required.

## Scope and geographic units

- All 11 northern Ontario Statistics Canada census divisions and all Muskoka CSDs.
- Simcoe CSDs whose population-weighted DA representative-point centre falls at
  or north of Barrie's centre (44.374680 N), plus Barrie itself.
- Whole CSDs are retained rather than clipped at the latitude. Other central and
  eastern Ontario census divisions (e.g. Haliburton and Renfrew) are excluded
  from this corridor definition.
- CSDs include municipalities, First Nations reserves, and unorganized territories.

2021 CSD geometry is reconstructed by dissolving DA polygons using the published
parent IDs in census table 98-10-0015 metadata. These are not independently
acquired official CSD boundaries. Population is the published CSD census count,
not an interpolated estimate; missing counts remain null. The origin is the
representative point of a populated DA closest to the population-weighted
centre. For areas without positive DA population, a geometric representative
point is flagged as a fallback. Neither is a verified settlement location.

## Borrowed GeoTEMOA cache sources (read-only)

Cache base: the external GeoTEMOA `data_files/cache/bronze` directory, supplied
by the researcher. This directory is not part of the public repository.

| Relative path | Use |
|---|---|
| residential/2021.0.0/98100015.csv | Published CSD and DA population |
| residential/2021.0.0/98100015_MetaData.csv | Published DA-to-CSD parent relationships |
| residential/2021.0.0/lda_000b21a_e.shp (and sidecars) | DA geometry, EPSG:3347 |
| nrn/2024.0.0/ON/NRN_ON_18_0_GPKG_en.gpkg | Road-network source, referenced for later analysis |

The source cache already has versioned manifests with file hashes. The 826 MB
Ontario road GeoPackage is referenced in place, not copied. Its road segment
layer includes class, speed and traffic direction. Network topology, impedance
and road/fly-in accessibility still require validation.

Existing project input: `data/raw/services/mohserlo/MOHSERLO.zip` (Ontario
Ministry of Health service locations). The spatial join uses `within` and keeps
the original types and details. Directory records are not independently
verified treatment modalities, beds, staffing, hours or guaranteed access.
A zero source-record count does not establish that no services exist.

## Rebuild

From the ON_MentalHealth project directory:

```powershell
python scripts/build_northern_foundation.py --cache "path/to/temoa_geospace/data_files/cache/bronze"
```

Alternatively set the `GEOTEMOA_BRONZE_CACHE` environment variable.
Dependencies: Python, geopandas, pandas, numpy, shapely and pyogrio.

## Products

All outputs under `data/interim/northern/`:

- `study_regions.gpkg`: CSD polygons and census attributes in EPSG:3347.
- `study_origins.gpkg`: one flagged origin proxy per CSD.
- `study_region_registry.csv`: CSD identifiers, scope classes and population.
- `service_locations.gpkg`: MOHSERLO records spatially joined to CSDs.
- `municipal_service_inventory.csv`: source-record counts by CSD/type.
- `foundation_summary.json`: scope, QA and source-path summary.

Initial build: 304 CSDs, 2,342 DAs, all region geometries valid, all origins
inside their own CSD, 1,225,249 known 2021 residents (seven CSD populations
unavailable), 1,634 MOHSERLO records, 318 mental-health/addiction organization
records and 57 hospital records. These are census and directory observations,
not current verified treatment capacity. A province-wide external service buffer
is needed before nearest-service routing to avoid truncating cross-boundary
referrals.

## Next steps (still descriptive)

1. Audit facility modality and hours with official program directories;
   distinguish unknown from absent.
2. Attach existing ON-Marg, BNL and administrative catchment observations at
   their native geographies. Do not allocate BNL counts as though observed at
   CSD scale.
3. Validate NRN connectivity and impedance; classify remote no-road communities
   separately and retain external referral destinations.
4. Calculate travel-time accessibility and build the municipal service-gap atlas.
