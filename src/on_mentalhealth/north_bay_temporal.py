"""Regular-week schedule diagnostics, independent of pedestrian route modelling."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .lakehouse import new_run_id
from .north_bay_access import read_json
from .north_bay_proximity import ORIGINS, RADII_M, _verified_file
from .north_bay_plots import SHORT_NAMES
from .plots import _setup, _heading, _save
from .provenance import fingerprint, utc_now, write_json

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
ACCESS_KINDS = {"service_hours", "program_hours", "directory_hours"}
OFFICE_KINDS = {"clinic_office_hours", "agency_office_hours"}
OTHER_KINDS = {"operational_hours", "staffing_not_intake_hours", "conflicting_schedule"}
CANDIDATE_CLASSES = {"direct_or_intake", "conditional_access"}


def minute(value: str) -> int:
    """Minutes since midnight; 24:00 is valid only as an interval end."""
    parts = value.split(":")
    if len(parts) != 2 or any(len(x) != 2 or not x.isdigit() for x in parts):
        raise ValueError(f"Invalid time: {value}")
    h, m = map(int, parts)
    if not (0 <= h <= 24 and 0 <= m < 60 and (h < 24 or m == 0)):
        raise ValueError(f"Invalid time: {value}")
    return 60 * h + m


def hourly_schedule(programs: pd.DataFrame, registry: pd.DataFrame) -> pd.DataFrame:
    """Expand recurring source intervals; only complete source schedules imply closed gaps."""
    if not programs.program_id.is_unique:
        raise ValueError("Duplicate program IDs")
    if not set(registry.program_id).issubset(set(programs.program_id)):
        raise ValueError("Schedule registry contains an unknown program ID")
    rows = []
    for program in programs.itertuples(index=False):
        evidence = registry.loc[registry.program_id.eq(program.program_id)]
        kinds = set(evidence.schedule_kind)
        if len(kinds) > 1 or not kinds.issubset(ACCESS_KINDS | OFFICE_KINDS | OTHER_KINDS):
            raise ValueError(f"Invalid or mixed schedule evidence for {program.program_id}")
        kind = next(iter(kinds), "unknown")
        source = " | ".join(evidence.source_url.unique())
        notes = " | ".join(evidence.notes.unique())
        dates = " | ".join(evidence.evidence_date.unique())
        pattern = np.zeros((7, 1440), dtype=bool)
        if kind not in {"unknown", "conflicting_schedule"}:
            for entry in evidence.itertuples(index=False):
                day_names = DAYS if entry.days == "all" else entry.days.split("|")
                start, end = minute(entry.start), minute(entry.end)
                if not day_names or not set(day_names).issubset(DAYS) or not 0 <= start < end <= 1440:
                    raise ValueError(f"Invalid interval for {program.program_id}")
                for day in day_names:
                    span = pattern[DAYS.index(day), start:end]
                    if span.any():
                        raise ValueError(f"Overlapping intervals for {program.program_id}")
                    span[:] = True
        if len(evidence) and any(not url.startswith("https://") for url in evidence.source_url):
            raise ValueError(f"Missing source for {program.program_id}")
        if kind == "conflicting_schedule" and any(
            entry.days or entry.start or entry.end for entry in evidence.itertuples()
        ):
            raise ValueError("Conflicting schedules must not supply modeled intervals")
        for d, day in enumerate(DAYS):
            for h in range(24):
                scheduled = (int(pattern[d, h*60:(h+1)*60].sum())
                             if kind not in {"unknown", "conflicting_schedule"} else None)
                candidate = program.endpoint_class in CANDIDATE_CLASSES
                access = scheduled if candidate and kind in ACCESS_KINDS else None
                status = ("not_public_endpoint" if not candidate else
                          "unknown" if access is None else
                          "closed" if access == 0 else "full" if access == 60 else "partial")
                rows.append(dict(program_id=program.program_id, facility_id=program.facility_id,
                                 program=program.program, primary_subtype=program.primary_subtype,
                                 endpoint_class=program.endpoint_class, day=day, hour=h,
                                 week_hour=d*24+h, schedule_kind=kind, scheduled_minutes=scheduled,
                                 access_window_minutes=access, access_window_status=status,
                                 evidence_date=dates, source_url=source, notes=notes))
    return pd.DataFrame(rows)


def count_hours(hourly: pd.DataFrame) -> pd.DataFrame:
    """Each candidate program belongs to exactly one access-window status per block."""
    records = []
    candidates = hourly.loc[hourly.endpoint_class.isin(CANDIDATE_CLASSES)]
    for i in range(168):
        block = candidates.loc[candidates.week_hour.eq(i)]
        statuses = block.access_window_status
        opened = block.loc[statuses.isin(["full", "partial"])]
        records.append(dict(week_hour=i, day=DAYS[i//24], hour=i%24,
                            candidate_programs=len(block),
                            scheduled_open_programs=len(opened),
                            full_hour_programs=int(statuses.eq("full").sum()),
                            partial_hour_programs=int(statuses.eq("partial").sum()),
                            closed_programs=int(statuses.eq("closed").sum()),
                            unknown_programs=int(statuses.eq("unknown").sum()),
                            direct_or_intake_open_programs=int(opened.endpoint_class.eq("direct_or_intake").sum()),
                            conditional_open_programs=int(opened.endpoint_class.eq("conditional_access").sum()),
                            office_proxy_open_programs_with_unknown_access=int(
                                (block.schedule_kind.isin(OFFICE_KINDS) & block.scheduled_minutes.gt(0)).sum()),
                            candidate_sites=block.facility_id.nunique(),
                            scheduled_open_sites=opened.facility_id.nunique()))
    return pd.DataFrame(records)


def build_temporal(root: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap, BoundaryNorm
    from matplotlib.patches import Patch

    base = root / "data/gold/proximity/north_bay"
    latest = read_json(base / "latest.json")
    proximity_path = (root / latest["manifest"]).resolve()
    if not proximity_path.is_relative_to(base.resolve()):
        raise ValueError("Unexpected proximity manifest location")
    proximity = read_json(proximity_path)
    if proximity["status"] != "complete_provisional_local_only":
        raise ValueError("Proximity baseline is incomplete")
    # Use the exact inventory that generated the proximity distances.
    audit = next(i for i in proximity["inputs"] if Path(i["path"]).name == "program_access_audit.csv")
    audit_path = root / audit["path"]
    if fingerprint(audit_path) != {k: audit[k] for k in ("bytes", "sha256")}:
        raise ValueError("Source inventory changed")
    distance_path = _verified_file(proximity_path.parent, proximity, "site_distance_matrix_long.csv")
    schedule_path = root / "registry/north_bay/weekly_schedule.csv"
    programs = pd.read_csv(audit_path, dtype=str).fillna("")
    registry = pd.read_csv(schedule_path, dtype=str).fillna("")
    hourly = hourly_schedule(programs, registry)
    town = count_hours(hourly)
    distances = pd.read_csv(distance_path)
    catchments = []
    for origin in ORIGINS:
        for radius in RADII_M:
            other = distances.loc[distances.origin_id.eq(origin) &
                                  distances.destination_id.ne(origin)]
            if other.empty:
                raise ValueError(f"Missing origin {origin}")
            included = set(other.loc[other.distance_m.le(radius), "destination_id"])
            counts = count_hours(hourly.loc[hourly.facility_id.isin(included)])
            counts.insert(0, "radius_m", radius)
            counts.insert(0, "origin_id", origin)
            counts["unknown_other_site_distances"] = int(other.distance_m.isna().sum())
            catchments.append(counts)
    shelter = pd.concat(catchments, ignore_index=True)
    coverage = hourly.groupby(["program_id", "facility_id", "program", "primary_subtype",
                               "endpoint_class", "schedule_kind", "source_url", "notes"],
                              as_index=False, dropna=False).agg(
        source_schedule_hours=("scheduled_minutes", lambda x: x.sum(min_count=1)/60),
        access_window_hours=("access_window_minutes", lambda x: x.sum(min_count=1)/60),
        blocks_with_known_access=("access_window_minutes", "count"))
    folder = root / "data/gold/temporal/north_bay" / proximity["pilot_run_id"] / new_run_id()
    folder.mkdir(parents=True, exist_ok=False)
    hourly.to_csv(folder / "program_hourly_schedule.csv", index=False)
    town.to_csv(folder / "town_hourly_candidate_program_counts.csv", index=False)
    shelter.to_csv(folder / "shelter_hourly_proximity.csv", index=False)
    coverage.to_csv(folder / "program_schedule_coverage.csv", index=False)

    _setup(plt)
    candidate = hourly.loc[hourly.endpoint_class.isin(CANDIDATE_CLASSES)]
    labels = candidate.drop_duplicates("program_id").set_index("program_id")
    ordered = labels.sort_values(["endpoint_class", "program"]).index
    status_codes = {"unknown":0, "closed":1, "partial":2, "full":3}
    heat = candidate.assign(code=candidate.access_window_status.map(status_codes))
    heat = heat.pivot(index="program_id", columns="week_hour", values="code").loc[ordered]
    colors = ["#CBD1D6", "#F1F4F5", "#E3B65A", "#237C83"]
    fig, ax = plt.subplots(figsize=(17, 9))
    fig.subplots_adjust(left=.30, right=.97, top=.84, bottom=.14)
    ax.imshow(heat, aspect="auto", interpolation="nearest", cmap=ListedColormap(colors),
              norm=BoundaryNorm(np.arange(-.5, 4.5), len(colors)))
    ax.set_yticks(range(len(ordered)), [
        ("Northern Pines integrated shelter" if p == "NBP15" else labels.loc[p, "program"])
        + (" [C]" if labels.loc[p,"endpoint_class"]=="conditional_access" else "")
        for p in ordered], fontsize=9)
    handles = [Patch(color=c, label=label) for c, label in zip(colors,
                ["Access hours unknown", "Outside published hours", "Part-hour window", "Full-hour window"])]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(.62,.065), ncol=4, frameon=False)
    ax.set_xticks(np.arange(7)*24+11.5, DAYS); ax.xaxis.tick_top()
    bottom = ax.secondary_xaxis("bottom")
    bottom.set_xticks(np.arange(0,168,6)-.5, [f"{h%24:02d}" for h in range(0,168,6)], fontsize=7)
    for x in np.arange(1,7)*24-.5:
        ax.axvline(x, color="white", lw=1.3)
    _heading(fig, "North Bay | Regular weekly program windows",
             "168 hourly blocks, local time (America/Toronto); [C] conditional or referral/appointment entry",
             "Published windows, not actual access. Office-only and staffing-only evidence remains unknown; no holiday or capacity adjustments.")
    _save(plt, fig, folder, "01_weekly_program_hours.png")

    fig, axes = plt.subplots(2, 1, figsize=(15, 7.5), sharex=True)
    fig.subplots_adjust(left=.07, right=.96, top=.79, bottom=.15, hspace=.56)
    for ax, origin in zip(axes, ORIGINS):
        data = shelter.loc[shelter.origin_id.eq(origin) & shelter.radius_m.eq(2000)]
        x = np.arange(169)
        a = np.r_[data.direct_or_intake_open_programs.to_numpy(), data.direct_or_intake_open_programs.iloc[-1]]
        b = np.r_[data.conditional_open_programs.to_numpy(), data.conditional_open_programs.iloc[-1]]
        u = np.r_[data.unknown_programs.to_numpy(), data.unknown_programs.iloc[-1]]
        ax.stackplot(x, a, b, u, step="post", colors=["#237C83","#C48037","#CBD1D6"],
                     labels=["Direct/intake scheduled", "Conditional scheduled", "Unknown schedule"])
        ax.set_title(f"{SHORT_NAMES[origin]} | {int(data.candidate_programs.iloc[0])} other candidate programs within 2 km",
                     loc="left", fontweight="bold")
        ax.set_ylabel("Program entries")
        ax.set_xlim(0,168)
        ax.set_ylim(0, max(1, int(shelter.loc[shelter.radius_m.eq(2000),"candidate_programs"].max())))
        ax.set_xticks(np.arange(7)*24+12, DAYS)
        for v in np.arange(1,7)*24:
            ax.axvline(v,color="white",lw=1)
    handles, legend_labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, legend_labels, loc="lower center", bbox_to_anchor=(.5,.06), ncol=3, frameon=False)
    _heading(fig, "North Bay | Scheduled resources near shelters",
             "Within 2 km straight-line of each shelter; any part of the hour counts as scheduled; origin excluded",
             "Counts reflect program entries, not unique sites or capacity. Known closed programs are not shaded. Walking travel is not modelled.")
    _save(plt, fig, folder, "02_shelter_hourly_proximity.png")
    result = {
        "status":"complete_provisional_local_only", "directory":str(folder), "created_utc":utc_now(),
        "pilot_run_id":proximity["pilot_run_id"], "timezone":"America/Toronto",
        "method":"regular_week_168_hour_blocks_with_partial_minutes",
        "metrics":{"program_entries":len(programs),
                   "candidate_program_entries":int(town.candidate_programs.iloc[0]),
                   "candidate_programs_with_access_windows":int(
                       (coverage.endpoint_class.isin(CANDIDATE_CLASSES) & coverage.blocks_with_known_access.gt(0)).sum()),
                   "candidate_programs_unknown":int(
                       (coverage.endpoint_class.isin(CANDIDATE_CLASSES) & coverage.blocks_with_known_access.eq(0)).sum())},
        "assumptions":["All source schedules represent recurring complete regular-week operating intervals; unlisted days are outside published hours.",
                       "Office-only, staffing-only, conflicting and missing schedules are not interpreted as access windows.",
                       "Any part-hour scheduled window is counted once; not guaranteed service availability.",
                       "No actual time zones transitions, holiday overrides, waiting times, live capacity, eligibility filtering or routing."],
        "inputs":[{"path":str(p.relative_to(root)), **fingerprint(p)}
                  for p in (proximity_path, audit_path, distance_path, schedule_path)],
        "products":[{"file":p.name, **fingerprint(p)} for p in sorted(folder.iterdir())],
        "limitations":"Local-only pending municipal reuse terms; straight-line proximity only; no utilization or live accessibility claims."
    }
    write_json(folder/"manifest.json", result)
    write_json(folder.parent.parent/"latest.json", {"directory":str(folder.relative_to(root)),
                                                    "manifest":str((folder/"manifest.json").relative_to(root))})
    return result
