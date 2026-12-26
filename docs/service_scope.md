# Core homelessness, addiction and mental health service scope

The study concerns direct interventions addressing the overlapping primary
issues of housing instability, problematic substance use, and mental illness.
Eligibility is determined by a service's function, not its users' age, identity,
or proximity to another service. A shared address or a relevant organization
name alone does not establish that a program delivers eligible care.

## Target inventory

| Domain | Direct service functions to inventory |
|---|---|
| Mental health | Community treatment and counselling, specialized psychiatric care, inpatient psychiatry, crisis intervention and stabilization |
| Addiction | Opioid agonist treatment (e.g. methadone/buprenorphine programs), outpatient treatment, withdrawal management/detox, residential treatment and recovery, harm reduction |
| Homelessness | Emergency shelter, street outreach, housing navigation, transitional and supportive housing, homelessness-specific drop-in and stabilization |
| Integrated care | Concurrent-disorder treatment, joint MHA/housing services, direct assessment, referral and case management for these domains |

Exclude general hospitals, primary care, pharmacies, daycares, diagnostics,
retirement/seniors' services, general community support, and other services
unless a **specific eligible program** at that site has independent evidence.
For example, a methadone clinic qualifies; a nearby daycare or general retail
pharmacy does not. Direct mental health programs serving youth or seniors are
eligible, so this is not an age-based exclusion. A specialized psychiatric or
withdrawal unit within a hospital may qualify when verified.

## Current implementation: `core_mha_homelessness_v1`

The Ontario MOHSERLO snapshot explicitly identifies *Mental Health and
Addiction Organization* source rows. The pipeline retains these and maps the
publisher's `SERV_DET` field into mutually exclusive classifications:

| Source detail | Gold category | Initial records |
|---|---|---:|
| Mental Health Services | `locations_mental_health` | 161 |
| Addiction Services | `locations_addiction` | 49 |
| Addiction Services And Mental Health Services | `locations_combined_mha` | 108 |
| Missing or other detail in an MHA organization record | `locations_unspecified_mha` | 0 |

The 318 records are provisional directory entries, not verified unique programs
or service capacity. Combined records count once in `core_directory_records`.
All 1,634 joined source rows are retained in silver `service_directory_audit.gpkg`
with `core_scope_status` and a reason. The active silver `service_locations.gpkg`
and gold inventory contain only the 318 included rows/counts. Generic source
types are excluded; 12 potentially relevant rows with explicit provider-name
clues or the `HR Program` code are classified as review candidates, not counted.
For example, an MHA-named hospital may duplicate an existing organization row;
the meaning of the HR code and active program delivery require confirmation.

**Missing evidence is not zero.** The current source does not supply a complete
homelessness program directory or sufficient detail to identify detox, residential
treatment, opioid agonist treatment, crisis or harm-reduction modalities.
These need program-level source acquisition and deduplication before specific
capacity, availability or access can be assessed. Homelessness counts are not
fabricated from health directory titles or nearby facilities.

## Spatial outputs

Regional maps show the core record count at municipal origin proxies. The five
largest CSDs by known 2021 population have individual maps of the actual
directory-record coordinates, grouped at exactly coincident locations and
coloured by the source detail category. The maps use census DA boundaries for
local context, not a live street basemap, and are not clinical referral tools.
