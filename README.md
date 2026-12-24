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
| Ontario MOH service location records | 1,634 |
| Mental health and addiction organization records | 318 |
| Hospital records | 57 |

These are census and directory records from the initial build, not estimates of
current service capacity. Seven CSD population counts are unavailable.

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
| scripts/ | Reproducible acquisition and GIS builds |
| registry/ | Source and geographic registries |
| docs/ | Methodology, data acquisition notes and scope |
| data/raw/ | Local source datasets (not tracked) |
| data/interim/ | Generated GIS and tabular extracts (not tracked) |
| data/processed/ | Future analysis-ready outputs (not tracked) |

## Reproduce locally

Python 3.12 is the environment used for the initial builds.

```powershell
python -m venv .venv
.venv/Scripts/Activate.ps1
python -m pip install -r requirements.txt
```

For sources marked automatic, run the acquisition script only after reviewing
the source registry and associated terms:

```powershell
./scripts/download_sources.ps1
```

The northern build additionally requires the census population table
98-10-0015 and metadata, DA boundary files, and Ontario NRN GeoPackage in a
compatible GeoTEMOA bronze cache. Supply the local cache path:

```powershell
python scripts/build_northern_foundation.py --cache "path/to/temoa_geospace/data_files/cache/bronze"
```

The older GTA build is separately available:

```powershell
python scripts/build_gta_foundation.py
```

Raw datasets, credentials, local cache paths, download manifests and generated
spatial outputs are intentionally excluded from version control. Individual
data sources retain their original licensing and access terms. No redistribution
rights are asserted for third-party datasets.

## Current status

- [x] Initial census geography and population foundation
- [x] Initial municipal health-service directory inventory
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
