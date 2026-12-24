# Manual, restricted, and dashboard sources

## Public Health Ontario: Substance Use and Harms Tool

Priority indicators for Toronto, Peel, York, Durham, and Halton PHUs:

- opioid-related poisoning emergency-department visits;
- opioid-related poisoning hospitalizations;
- opioid toxicity deaths;
- stimulant-related harms where available;
- naloxone kit or dose distribution;
- needle and foil distribution as service-demand context.

The dashboard supports graph downloads but does not advertise a stable bulk
download endpoint. Export files manually and retain the dashboard selection,
indicator definition, numerator/denominator, period, suppression notes, and PHU
vintage alongside every file.

## Ontario Community Health Profiles Partnership

The OH Central local-area tables include recent mental-health and
addiction-related visits, ED visits, hospital admissions, census variables, and
ON-Marg indicators at a useful small-area geography. Access requires acceptance
of terms limiting use to non-profit, community-based health or wellbeing work.
Do not automate acquisition until those terms are reviewed and accepted by the
project owner.

## ConnexOntario

Request a structured research/planning extract or web-service token containing:

- organization, site, and program identifiers;
- coordinates and service address;
- service type and modality;
- target population and eligibility;
- languages and catchment;
- hours and intake/referral process;
- beds, treatment slots, wait time, and length of stay where held;
- record validation date.

The public directory is appropriate for discovery but should not be scraped as
the authoritative service-capacity dataset.

## Municipal homelessness sources

Use the FAO By-Name List workbook as the comparable GTA-wide annual series.
Municipal PiT reports and Toronto shelter records are validation and operational
capacity sources, not interchangeable measures. Add Durham and Halton 2024 PiT
reports when stable official download URLs are confirmed.

## Toronto Open Data

The daily shelter occupancy dataset should be acquired through the Toronto CKAN
package API after inspecting the current resources. Preserve historical files
rather than replacing them, because the portal may publish annual resources.

