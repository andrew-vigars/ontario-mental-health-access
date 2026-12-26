# Ontario Mental Health, Addictions & Homelessness Access

A GIS-first, reproducible project for describing the geographic distribution of
mental health, addiction treatment, withdrawal management, crisis services and
homelessness supports across Ontario. The immediate objective is to identify
where services are recorded, which communities may have limited geographical
access, and where better information about service modalities and capacity is
needed.

This project is independent research and is not an official service directory,
clinical referral tool or government assessment.

## Current focus: Northern Ontario and the Barrie corridor

The initial northern foundation uses 2021 Statistics Canada census subdivisions
(CSDs), including incorporated municipalities, First Nations reserves and
unorganized areas. It covers all 11 northern census divisions, Muskoka and
Simcoe CSDs at or north of Barrie. A prior GTA foundation is retained separately.

| Initial northern foundation | Count |
|---|---:|
| Census subdivisions | 304 |
| Known 2021 population | 1,225,249 |
| Ontario MOH source records retained for audit | 1,634 |
| In-scope mental health and addiction organization records | 318 |
| Mental health services | 161 |
| Addiction services | 49 |
| Combined mental health and addiction services | 108 |

These are census and directory records from the initial build, not estimates of
current service capacity. Seven CSD population counts are unavailable.

The active inventory is limited to direct service functions for mental health,
addiction and homelessness. Generic healthcare and unrelated neighboring services
are excluded; program-specific and homelessness coverage remain unknown until
additional sources are acquired. See [core service scope](docs/service_scope.md).

## Research questions

- How are different service types distributed across municipalities?
- Which communities have local service records, and which depend on regional hubs?
- How does road-network travel time affect geographic accessibility?
- Where are service modality, operating hours, eligibility and staffed capacity
  insufficiently documented?

The present work is **descriptive spatial analysis, not optimization**. It does
not propose facility placements, infer clinical demand or allocate regional
homelessness counts to individual municipalities.

## Method and data

1. Harmonize census geographies and population observations.
2. Geocode and spatially join available facilities to CSDs while retaining
   original provider classifications.
3. Audit service modality and operation against program-level evidence.
4. Validate road connectivity, including communities without road access.
5. Report municipal accessibility and coverage, preserving unknown values.

Key sources include Statistics Canada Census 2021, Ontario Ministry of Health
Service Provider Locations, Ontario regional reporting datasets, and National
Road Network. The [source registry](registry/sources.csv) records source
locations, access conditions, intended use and provenance. The
[northern foundation notes](docs/northern_foundation.md) document the scope,
data lineage, validation and known limitations.

## Repository layout

| Path | Purpose |
|---|---|
| src/on_mentalhealth/ | Installable Python package and medallion build pipeline |
| scripts/ | Reproducible acquisition and GIS builds |
| registry/ | Source and geographic registries |
| docs/ | Methodology, data acquisition notes and scope |
| data/bronze/ | Project-owned raw snapshots and versioned source manifests (not tracked) |
| data/silver/ | Harmonized, validated GIS tables (not tracked) |
| data/gold/ | Descriptive analytical products (not tracked) |
| data/raw/, data/interim/, data/processed/ | Preserved legacy local data and builds (not tracked) |
| tests/ | Initial automated data-validation tests |

## Reproduce locally

Python 3.12 is the environment used for the initial builds.

```powershell
python -m venv .venv
.venv/Scripts/Activate.ps1
python -m pip install -e ".[dev]"
```

Acquire project-owned bronze snapshots directly from the registered public data
sources after reviewing the source registry and associated terms, then run the
northern build. This workflow does not need GeoCANOE to
be installed or available. Explicit acquisition may download large files; the
build itself never downloads. The road dataset is optional for the current
descriptive inventory:

```powershell
on-mha acquire
on-mha acquire --source nrn_ontario_2024  # Optional future road analysis
on-mha build
on-mha status
```

Generate initial diagnostic charts and a map from the completed gold inventory:

```powershell
uv sync --extra dev --extra plots
uv run on-mha plot
```

The plots and their provenance manifest are saved in `data/gold/plots/northern/`.

For the provisional North Bay pilot, see [scope and methodology](docs/north_bay_pilot.md).
After completing the northern build and reviewing the pilot's local access
inputs, build the program inventory, descriptive city map, point proximity and
regular-week schedule outputs with:

```powershell
uv run python scripts/build_north_bay_pilot.py
uv run on-mha plot-north-bay
uv run on-mha access-north-bay
uv run on-mha proximity-north-bay
uv run on-mha temporal-north-bay
```

The provisional North Bay inventory contains 32 core program/access-point
entries and 17 candidate service sites. The primary network map shows ordinary
street and path connectivity, local highway exclusions/crossings, and
set-valued addiction, mental health and homelessness service bubbles. Its
distance and location proxies are descriptive, not verified pedestrian access.

The temporal products are saved in `data/gold/temporal/north_bay/`.
Published program windows are separate from staffing, office-only hours,
referral requirements and live capacity; this is not a route optimization.

Existing local datasets can seed the independent source store without a
network request. See [bronze acquisition](docs/bronze_acquisition.md) for
the source registry, snapshot layout, one-time import and validation.

See [the medallion lakehouse design](docs/lakehouse.md) for stage boundaries,
versioning and QA. The legacy northern builder remains available at
`scripts/build_northern_foundation.py` for the earlier `data/interim/northern`
products; it is not required for new medallion runs.

The older GTA build is separately available:

```powershell
python scripts/build_gta_foundation.py
```

## Data publication policy

The public repository contains the reproducible workflow: source code, tests,
environment lockfile, documentation, public source references and project-curated
program/access classification registries. The registries record public institutional
facts and evidence links needed to reproduce the pilot, not downloaded source
tables, coordinates from the civic-address extract, or individual records.

All content under `data/` is local-only and ignored by default; only empty
`.gitkeep` files for the lakehouse directories are tracked. Raw acquisitions,
intermediate data, download manifests, geocoded layers, generated tables, plots,
credentials and local cache paths are excluded from version control. Individual
data sources retain their original licensing and access terms; local acquisition
or analysis does not imply redistribution rights. Review those terms before
sharing any generated product outside the local workflow.

## Current status

- [x] Initial census geography and population foundation
- [x] Initial municipal health-service directory inventory
- [x] Versioned bronze/silver/gold pipeline and basic QA tests
- [x] Independent bronze source acquisition and offline cache migration
- [ ] Verified program-level service classification
- [ ] Road-network accessibility and external referral destinations
- [ ] Municipal service-gap atlas

## Interpretation and limitations

A point in a provider directory is not necessarily an operating treatment
program. A zero record count does not establish an absence of care. Travel
time is not the same as effective access; waiting times, intake restrictions,
staffing, affordability, and transportation options can materially affect
access. This project uses public aggregate and institutional data, not
individual patient records.
