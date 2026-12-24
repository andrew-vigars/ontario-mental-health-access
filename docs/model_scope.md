# Regional healthcare network scope

> Historical GTA planning note. The active Northern Ontario/Barrie study is
> descriptive only; see [Northern Ontario foundation](northern_foundation.md).
> The optimization concepts below are not part of the current work.

## Decision context

The project will assess how regional, subregional, and local mental-health and
addictions capacity should be distributed across the GTA. The principal
planning question is the placement and sizing of higher-order regional centres
in conjunction with local service capacity and observed or estimated demand.

The first phase is descriptive GIS and accessibility analysis. A later formal
model could be a capacitated hierarchical facility-location or network-design
problem.

## Spatial levels

1. **Demand zones:** municipalities or Ontario Health Central local areas.
2. **Reporting geographies:** homelessness service managers and current public
   health units.
3. **Candidate regional nodes:** major municipalities, existing hospital or
   treatment campuses, and other policy-feasible regional centres.
4. **Local service nodes:** existing community mental-health, addictions,
   withdrawal-management, housing-support, and integrated-care providers.

Dissemination areas are used only to construct population-weighted crosswalks
and contextual indicators. They are not individual demand nodes.

## Network representation

For demand zone `i`, candidate or existing centre `j`, and service tier `k`, the
core spatial input is an impedance matrix:

```text
distance_km[i,j]
travel_time_minutes[i,j]
```

The matrix may be road-network-derived, but only the resulting bulk impedance
enters the analysis. No vehicle routes, schedules, or street-level patient
movements are optimized.

## Service hierarchy

### Local capacity

- assessment, navigation, and referral;
- outpatient mental-health and addictions treatment;
- opioid agonist treatment and harm reduction;
- crisis response and stabilization;
- housing and homelessness supports;
- community withdrawal management where clinically appropriate.

### Regional capacity

- medically supervised withdrawal management;
- residential addiction treatment and rehabilitation;
- inpatient and specialized psychiatric services;
- complex concurrent-disorder treatment;
- integrated regional hubs supporting several local catchments.

## GIS-first outputs

- demand by zone and service tier;
- verified existing capacity by service type;
- local and regional capacity-to-demand ratios;
- nearest and alternative regional centre impedance;
- population and demand within policy catchments;
- capacity-adjusted service gaps;
- candidate regional-centre comparisons;
- scenarios that trade off access, capacity, equity, and concentration.

## Candidate later model

A later optimization could choose regional-centre openings and capacities while
allocating demand across local and regional tiers. Expected constraint families
include:

- service-specific regional catchment limits;
- local minimum-capacity requirements;
- regional centre capacity and utilization;
- referral flows from local to regional care;
- clinical eligibility by service type;
- existing and committed facilities;
- workforce availability;
- budget and fixed-opening costs;
- equity or minimum-coverage requirements;
- limits on excessive concentration in Toronto.
