# Acquisition status — GTA foundation

Last updated: 2026-12-11

## Acquired and validated

| Source | Local artifact | Validation | Intended role |
|---|---|---|---|
| FAO By-Name List data by service manager | `data/raw/homelessness/fao/BNL-Data-by-Service-Manager-Area-EN.xlsx` | Workbook opens; GTA and Hamilton rows parsed | Regional homelessness demand evidence |
| Ontario service-manager list | `data/raw/ontario/service_managers/find_your_local_sm_english.csv` | Municipal lookup parsed and HTML cleaned | Municipality-to-service-manager crosswalk |
| 2021 ON-Marg | `data/raw/socioeconomic/on_marg/index-on-marg-2021.xlsx` | DA sheet contains 20,468 Ontario records | Contextual vulnerability and population weights |
| MOHSERLO | `data/raw/services/mohserlo/MOHSERLO.zip` | 11,625 Ontario point records; EPSG:4269 | Existing health-service location evidence |
| Ontario lower/single-tier municipal boundaries | `data/raw/geography/municipal/MUNICLOW.zip` | November 2026 release; EPSG:4269 | Initial network demand zones and crosswalks |
| Ontario PHU boundaries | `data/raw/geography/phu/MOHPHUB.zip` | 29 PHUs; July 2026 release; EPSG:4269 | Substance-use and public-health reporting geography |
| Statistics Canada 2021 DA boundaries | `data/raw/geography/statcan/lda_000b21a_e.zip` | Archive and shapefile open successfully | Population-weighted aggregation only |
| Statistics Canada 2021 population centres | `data/raw/geography/statcan/lpc_000b21a_e.zip` | Archive and shapefile open successfully | Urbanity and candidate-centre context |
| 2023 Ontario residential-treatment environmental scan | `data/raw/capacity/residential_treatment_scan_2023.pdf` | Valid PDF; open-access publisher copy | Regional bed and wait-time benchmark pending current ConnexOntario extract |

The Statistics Canada host rejected automated clients. The project therefore
uses an unmodified Source Cooperative mirror and records the official source URL
in `registry/sources.csv`. The downloaded archive SHA-256 hashes are retained in
`manifests/download_manifest.csv`.

## GTA interim products

| Product | Contents |
|---|---|
| `data/interim/geography/gta_municipalities.gpkg` | 25 core GTA municipalities and Hamilton as one comparison area |
| `data/interim/geography/gta_public_health_units.gpkg` | Five core GTA PHUs and Hamilton PHU |
| `data/interim/geography/gta_municipality_service_manager_lookup.csv` | Clean municipal-to-service-manager lookup |
| `data/interim/homelessness/gta_bnl_service_managers.csv` | Annual BNL counts and rates for five GTA service managers plus Hamilton |
| `data/interim/services/gta_mohserlo_all.gpkg` | 5,044 MOH service locations in the study footprint |
| `data/interim/services/gta_mohserlo_planning_subset.gpkg` | 974 locations in four broad planning-relevant service classes |
| `data/interim/socioeconomic/gta_da_on_marg_2021.gpkg` | 9,394 GTA/Hamilton DAs, all matched to ON-Marg |

## Initial GTA homelessness series

FAO By-Name List counts represent known individuals recorded during each fiscal
year. They are not point-in-time counts and do not measure all homelessness.

| Service manager | 2022–23 | 2023–24 | 2024–25 | 2024–25 per 100,000 |
|---|---:|---:|---:|---:|
| Toronto | 21,192 | 21,369 | 19,462 | 593.7 |
| Peel | 1,721 | 3,033 | 3,279 | 198.8 |
| York | 1,388 | 2,006 | 2,493 | 193.1 |
| Durham | 861 | 1,261 | 1,987 | 249.2 |
| Halton | 459 | 608 | 618 | 93.5 |
| Hamilton comparison | 3,716 | 3,674 | 3,744 | 589.6 |

## Important limitations of the service inventory

MOHSERLO verifies planning locations and high-level provider types. It does not
provide the bed, treatment-slot, staffing, utilization, wait-time, or referral
attributes required for a capacitated network model. Its broad categories also
include services that may not provide the required mental-health or addictions
modality. The 974-record planning subset is therefore a discovery inventory,
not a count of usable treatment centres.

## Highest-priority remaining acquisitions

1. **ConnexOntario structured extract:** program modality, eligibility,
   catchment, operating status, beds/slots, wait time, and validation date.
2. **PHO Substance Use and Harms exports:** GTA PHU ED visits,
   hospitalizations, deaths, and harm-reduction indicators.
3. **OCHPP OH Central local-area tables:** mental-health and addictions visits,
   ED visits, and hospital admissions, subject to acceptance of its non-profit
   use terms.
4. **Hospital and withdrawal-management capacity:** staffed psychiatric beds,
   withdrawal-management beds, residential treatment beds, and annual service
   volumes. MOHSERLO alone cannot supply these quantities.
5. **Committed capacity:** HART hubs and other funded/planned expansions should
   be separated from currently operating capacity.

The next data decision should be whether Ontario Health Central local areas or
municipalities will be the demand zones. The local areas offer better spatial
resolution for the dense GTA, while municipalities align more cleanly with
available homelessness reporting and policy accountability.

