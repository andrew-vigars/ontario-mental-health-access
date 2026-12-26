# North Bay program-level pilot

Evidence reviewed 2026-12-24. Study unit: North Bay, Ontario, 2021 CSD 3548044.
This is a manual first-pass inventory of public program evidence, not a complete
service directory, live availability tool, or assessment of treatment quality.
The regional gold inventory is intentionally unchanged.

## Curated inputs and repeatable build

- `registry/north_bay/facilities.csv`: public program/access-site addresses,
  coordinate-source IDs and location quality. Sensitive or unconfirmed
  residential addresses are not promoted to walking destinations.
- `registry/north_bay/programs.csv`: program or access-point evidence, primary
  and optional secondary subtype tags, access modality, eligibility, selected
  reported capacities and source URLs. Primary tags are mutually exclusive;
  secondary tags are not additional program counts.
- `registry/north_bay/seed_review.csv`: disposition of the original 18 source
  MHA records, including unresolved rows and the non-public admin office.

```powershell
$env:PYTHONPATH = "src"
python scripts/build_north_bay_pilot.py
```

The script reads the current run's independently acquired silver directory
audit, verifies its product fingerprints and builds a new provisional output
under `data/silver/pilots/north_bay/<source_run_id>/<pilot_run_id>/`. Outputs:
`facilities.csv`, `program_inventory.csv`, `seed_review.csv`,
`facility_proxies.gpkg` (EPSG:4326), and a manifest. It does not use the network.

## First-pass readiness

| Metric | Count |
|---|---:|
| Seed MHA organization records reviewed | 18 |
| Core program/access-point entries | 32 |
| Additional contextual basic-needs entry (not counted as core) | 1 |
| Core sites with documented public addresses | 18 |
| Core sites with local directory address/campus coordinate proxy | 13 |
| Core sites pending geocoding | 5 |
| Core entries without a fixed public service-site address | 6 |
| Verified walking entrances | 0 |

The 18 seed rows include six documented sites, one address-only reuse, one
non-public administration exclusion, one candidate needing verification and
nine unresolved entries. Seed rows are not individual program records.

The pilot identifies four documented OAT clinics, two shelter programs, one
withdrawal-management program, residential addiction treatment and residential
supportive recovery, mental health programs, harm reduction, transitional and
supportive housing. These are a lower bound on documented entries, not a
complete enumeration or counts of physical facilities by service.

## Conflicts and exclusions

- NBRHC's current withdrawal-management page locates the program at 50 College
  Drive. Historical listings point to the King Street site, which the hospital
  now lists for outpatient MHA and RAAM. Do not duplicate detox across sites.
- CMHA's 176 Main Street West is explicitly non-public administration; replace
  organization-level assumptions with program evidence, not the nearest address.
- Northern Pines' current service-manager documentation reports up to 20 people
  in the 24/7 integrated shelter and 60 transitional units across phases. Older
  operator pages describe 21 overnight beds and different phase descriptions.
  Keep definitions/dates separate and do not assume live beds or sum units with
  beds. The shelter shares an address with an NBRHC seed entry; coordinates are
  reused by address, not as proof of the original mental health program.
- Explicit clinical OAT or harm-reduction programs inside pharmacies/public
  health offices may qualify; the general pharmacy or office does not.
- Residential and mobile programs may be valuable to the study but are not
  assumed to be walk-in destinations. Site and access-point geometry are
  distinct concepts; non-public residences must not be exposed as endpoints.
- Reported beds, units, bedrooms and people are heterogeneous measures, not a
  shared capacity variable. All program-level figures need operator confirmation.

## Missing information before walking-network analysis

1. Geocode the five pending core addresses; verify all public entrances including
   the NBRHC campus (directory points for the same civic address differ).
2. Refine the unresolved seed rows and check missing programs with providers.
3. Obtain walking-network data (sidewalks, crossings, paths and barriers). The
   [City GIS portal](https://northbay.ca/city-services/streets-sidewalks/maps-engineering-drawings/)
   is a starting point, but a machine-readable pedestrian graph has not yet been
   identified/acquired; NRN alone does not establish pedestrian access.
4. Separate public/appointment-based endpoints from intake/referral offices,
   mobile services and residential programs. Only run routes eligible for the
   specific scenario; do not treat all program locations as walk-in.
5. The [DNSSAB housing and homelessness portal](https://dnssab.ca/en/data-portal/housing-and-homelessness-data/)
   provides district-level context. Its October 2025 administrative enumeration
   reported 452 people experiencing homelessness across Nipissing District,
   excluding hidden homelessness. This is **not** the city count; obtain an
   authorized, appropriately aggregated North Bay-specific denominator if
   population-weighted homelessness access is required. No individual locations
   or patient records are necessary for the first-pass spatial network.

## Source hierarchy

Provider and service-manager pages are preferred. Independently maintained
health and social service directories provide additional program/address clues
and are explicitly marked as directory evidence. No bulk directory scraping,
new data archive download or third-party geocoding was performed. Registry
entries are manually summarized facts with source URLs; source terms apply.

## Gold plots

With the plotting extra installed, run from the repository root:

```powershell
uv run on-mha plot-north-bay
$latest = Get-Content data/gold/plots/north_bay/latest.json -Raw | ConvertFrom-Json
Invoke-Item $latest.directory
```

The command uses the most recent completed provisional silver pilot (or specify
`--pilot-run-id` to reproduce a particular pilot). Outputs are versioned under
`data/gold/plots/north_bay/<pilot-run-id>/<plot-run-id>/`:

- `01_program_subtype_inventory.png`: documented program counts by subtype and
  geographic readiness.
- `02_facility_program_matrix.png`: program subtype counts at each documented
  site, with unlocated programs retained separately.
- `03_north_bay_service_map.png`: municipal overview and central-cluster detail.
- `04_northern_pines_straight_line_separation.png`: distances from the Northern
  Pines address proxy to other mapped sites, not pedestrian distances.

The run includes the tabular figure data and a provenance manifest. The current
pilot maps 13 of 18 sites and retains five pending geocodes. Counts do not measure
capacity; co-location does not imply integrated delivery or walk-in eligibility.

## Phase 3: access validation and candidate pedestrian network

The baseline remains immutable. `registry/north_bay/access_evidence.csv` is a
separate program-level evidence overlay; `additional_program_review.csv` lists
candidate programs that need reconciliation before changing inventory counts.
The new access build resolves public site address proxies using a bounded OSM
snapshot, targeted municipal civic points, and the local NRN street range
as a fallback (midpoint, not building or entrance). A second targeted civic
query validates the Northern Pines, NBRHC College Drive and Suswin addresses;
prior location displacement is retained as QA. The civic endpoint is
public but published reuse terms are unspecified, so keep derived outputs local
until City GIS confirms permission. OSM data are © OpenStreetMap contributors,
ODbL 1.0 (https://www.openstreetmap.org/copyright). Do not commit raw or derived
geospatial data to the public repository without reviewing their source terms.

Acquire only when explicitly desired:

```powershell
uv run python scripts/acquire_north_bay_osm.py
```

With the local OSM snapshot and existing municipal target responses in bronze:

```powershell
uv run on-mha access-north-bay
$latest = Get-Content data/gold/access/north_bay/latest.json -Raw | ConvertFrom-Json
Invoke-Item $latest.directory
```

For a fresh checkout, acquire the NRN with `uv run on-mha acquire --source
nrn_ontario_2024` and use the bounded OSM acquisition above. The targeted City
civic-address responses are optional local geocoding inputs. They are not
included in Git and the published reuse terms are unspecified. If authorized to
retrieve and use them, the two small queries below reproduce the acquisition
method using the public ArcGIS layer (only the five institutional target
addresses; no citywide address download). Save the results under ignored
`data/bronze/`; do not redistribute them or the resulting coordinates.

```powershell
$layer = 'https://services5.arcgis.com/ItUGraUlQOjvSGOV/arcgis/rest/services/CivicAddress_Point/FeatureServer/0'
$fields = 'OBJECTID,ST_NUM,ST_NAME,ST_TYPE,ST_DIR,CITY'
$targets = "CITY = 'NORTH BAY' AND ((ST_NUM = 333 AND ST_NAME = 'FRASER') OR (ST_NUM = 1675 AND ST_NAME = 'CASSELLS'))"
$validation = "CITY = 'NORTH BAY' AND ((ST_NUM = 590 AND ST_NAME = 'CHIPPEWA') OR (ST_NUM = 50 AND ST_NAME = 'COLLEGE') OR (ST_NUM = 981 AND ST_NAME = 'CASSELLS'))"
function Save-CivicQuery($where, $file) {
    $q = [uri]::EscapeDataString($where)
    $f = [uri]::EscapeDataString($fields)
    Invoke-WebRequest -Uri "$layer/query?where=$q&outFields=$f&returnGeometry=true&outSR=4326&f=json" -OutFile $file
}
Save-CivicQuery $targets 'data/bronze/north_bay_civic_targets.json'
Save-CivicQuery $validation 'data/bronze/north_bay_civic_validation.json'
```

The public [layer item](https://www.arcgis.com/home/item.html?id=6b3b08ec1c3f492bb4743786abd59c3e)
is the licensing/release reference to review before use. If a query is blocked,
omitted, or returns changed records, use the available OSM/NRN proxy evidence and
retain unresolved locations as unknown. A new source snapshot cannot guarantee
bit-for-bit reproduction of a prior local output. Snapshot-specific road way IDs
must also be reviewed when the OSM source changes.

Three scenario outputs: explicit mapped pedestrian/sidewalk-access tags;
mixed street/path assumptions (both use nearest eligible edge within 100 m);
and a deliberately optimistic sensitivity snapping to the largest mixed graph
component within 150 m. The latter is not a verified physical connection. OSM
shared node IDs define intersections; geometric line crossings are not joined.
Motorways/trunks, explicitly restricted paths and uncertain gates are excluded.
For the mixed northern-community corridor scenario, ordinary residential,
service, collector and arterial roads may be used even if a sidewalk is
missing, explicitly tagged `no`, or mapped separately. Gravel strips and road
shoulders are not individually mapped or verified. Motorway/trunk links and
numbered highway-named road segments cannot carry longitudinal walking traffic;
an ordinary named urban street carrying a route number can remain eligible if
not excluded by its road class or access restrictions. Highway crossings are
allowed via mapped eligible intersecting roads or paths, not arbitrary straight
links across highway geometry. North Bay has explicit local overrides in
`registry/north_bay/road_corridors.toml`: Highway 17 and the shared Highway 11/17
bypass are excluded from longitudinal walking; the urban Highway 11 exception
allows the named Algonquin Avenue trunk segments up to the McKeown/Airport
junction in the mixed scenario only. Lakeshore Drive is the OSM street meeting
Premier Road (the southern urban corridor limit supplied by the user); its
segments east of that junction toward the highway are excluded. Other local
roads are not excluded merely because they are outside these limits. The mapped
designated cycle/pedestrian bridge near Chippewa (OSM way 159326555) is retained
as an independent crossing link in both scenarios, with mapped endpoint
connections. Its user-described Meighen Avenue approach name is not established
by this snapshot. Other mapped shared-node junctions and tagged crossings are
reported as candidates, not certified safe crossings. Site-to-network connector
shortcuts crossing excluded highway centerlines are rejected. Local way IDs
must be reviewed on OSM snapshot refresh. Sidewalk-tagged road centerlines do not establish
sidewalk side/crossing access.
All connectors are straight-line assumptions and no entrance is verified.

Gold outputs include site and program access audits, graph GeoPackages, snap
QA, distance matrices, shelter threshold counts (4 km/h assumed), a descriptive
connectivity summary, two plots and a manifest. Disconnected or unsnapped pairs
remain missing, never zero; catchment counts omit unresolved destinations and
are not estimates of actual walkable service access. Published service/staffing
hours and appointment/referral restrictions remain separate from live capacity.
Confirm the actual Northern Pines entrance and path connection, other public
entrances, sidewalk/crossing continuity and winter maintenance before
interpreting the distances as walking routes. No optimization is implemented.

For municipal service-access communication, use
`03_assumed_pedestrian_street_network.png` as the single candidate network map.
The older `02_candidate_pedestrian_network.png` is no longer generated; the
explicit scenario remains only as an internal diagnostic. Ordinary roads and
pedestrian paths in the mixed scenario share one network color, and excluded
highways and restricted links remain excluded. Dashed red marks excluded
corridors and purple marks the pedestrian bridge. Both cutoff junctions are
marked in the overview. The crossing-candidate audit and local corridor
GeoPackage accompany the map. The purpose is relative service accessibility,
not sidewalk construction or an assessment of safety or legal pedestrian access.

Site markers represent the powerset of the three core service domains:
addiction (A), mental health (M), and homelessness/housing (H). The reviewed
program-level membership registry `registry/north_bay/program_domain_membership.csv`
records each program's supported domains and classification rationale. A site's
membership is the union of its documented direct/intake or conditional fixed
access programs (not all residential or unlocated programs). Every site has a
constant-size circle divided into equal sectors for its represented domains;
the sectors indicate presence, not number of programs, relative capacity, or
independent clinical modalities. A gray bubble denotes an unresolved domain,
not evidence of no services. The numeric identifiers match a facility key on
the figure. Overlapping markers can be offset in display space with leader
lines; stored coordinates and all distance calculations are unchanged. The
gold `program_domain_membership.csv` and `site_domain_membership.csv` retain
the underlying program classifications, access classes and set membership.

## Minimal proximity baseline (preferred for the current scope)

For initial geographic diagnostics, use the existing civic/address site
proxies as points, not individual entrances or a pedestrian graph. The prior
network experiment remains available but is not the primary analytical method.
Project into Ontario Lambert (EPSG:3161); compute all pairwise Euclidean
distances and circular 0.5/1/2/3 km buffers from the two emergency shelters.
The point analysis counts unique sites separately from program entries,
distinguishing direct/intake, conditional-only and non-public sites. Exclude
the shelter itself from its catchment counts. These are proximity indicators,
not walking catchments or estimates of service utilization.

```powershell
uv run on-mha proximity-north-bay
$latest = Get-Content data/gold/proximity/north_bay/latest.json -Raw | ConvertFrom-Json
Invoke-Item $latest.directory
```

The command reuses only the validated site and program products from the
latest access run (plus contextual census boundaries). It does not construct
or traverse the street network. The outputs include a site distance matrix,
radial catchment polygons, shelter counts, nearest candidate service by
subtype, maps and a provenance manifest. A future phase can define needs-based
daily service-visit scenarios and service time windows, then apply network
distances and route-combination optimization once those inputs are defensible.

## Regular-week temporal baseline (descriptive)

The independent `registry/north_bay/weekly_schedule.csv` records recurring
published intervals, evidence dates, evidence classes and source URLs at the
program level. Weekly source intervals are treated as a complete regular-week
pattern: hours outside those intervals are outside the published window.
Missing, conflicting, staffing-only and office-only schedules remain unknown
as program access windows. Clinic/agency office hours are still recorded as
secondary proxy evidence, not as appointment or treatment availability.
The 168 Monday–Sunday hourly blocks use local Toronto time and retain exact
overlap minutes (0–60). A partial hour counts as one scheduled program in
the summary, but is not a full-hour window. Non-public, distributed and
unlocated programs are retained in the audit only, not the spatial counts.

```powershell
uv run on-mha temporal-north-bay
$latest = Get-Content data/gold/temporal/north_bay/latest.json -Raw | ConvertFrom-Json
Invoke-Item $latest.directory
```

The gold output joins the exact versioned point-proximity inputs to program
schedules: per-program hourly matrix, town-wide counts, and hourly counts
within 0.5/1/2/3 km of each shelter (origin excluded). Distinguish direct/intake
and conditional entries, unknown windows, office-only proxies and known
outside-window periods. Counts refer to program entries, not capacity or
people. Two plots summarize weekly schedule coverage and shelter proximity.
The recurring regular week does not model holidays, daylight-saving changes,
waiting, service duration, appointment slots or travel time.

Next, define hypothetical needs-based daily visit sequences and service
durations, optionally with time-window constraints and rough network travel
times. Do not optimize or infer actual client itineraries until those inputs
are documented and the rough distance analysis is understood.
