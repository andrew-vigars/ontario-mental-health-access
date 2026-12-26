"""Descriptive diagnostic figures from completed gold inventory products.

The map joins gold CSD counts to the same run's silver geometry and origins.
The figures never estimate programme capacity, utilization or travel access.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

import geopandas as gpd
import pandas as pd

from .lakehouse import latest_run, new_run_id
from .provenance import fingerprint, sha256_file, utc_now, write_json
from .service_scope import CLASS_COLUMNS, CLASS_LABELS, CORE_TOTAL, SCOPE_ID

MHA = CORE_TOTAL
TEAL = "#237C83"
SLATE = "#B1C0C6"
INK = "#253746"
MUTED = "#516575"
BG = "#F8FAFC"
MAP_CRS = 3161  # NAD83 / Ontario MNR Lambert (map presentation only)
CLASS_COLORS = {"mental_health": "#237C83", "addiction": "#C48037",
                "combined_mha": "#7459A4", "unspecified_mha": "#8796A1"}


def coverage_summary(table: pd.DataFrame) -> dict:
    """Preserve missing counts and missing population as distinct unknowns."""
    population = table["population_2021"]
    status = table[MHA]
    known = status.notna()
    zero, present = status.eq(0), status.gt(0)
    return {
        "csds": int(len(table)),
        "no_record_csds": int(zero.sum()),
        "record_csds": int(present.sum()),
        "unknown_record_csds": int((~known).sum()),
        "known_population": int(population.sum()),
        "no_record_known_population": int(population[zero].sum()),
        "record_known_population": int(population[present].sum()),
        "unknown_record_known_population": int(population[~known].sum()),
        "missing_population_csds": int(population.isna().sum()),
        "mha_records": int(status.sum()),
    }


def _read_manifest(path: Path, run_id: str, layer: str) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if (value.get("run_id") != run_id or value.get("layer") != layer
            or value.get("status") != "complete"):
        raise ValueError(f"Not a completed {layer} manifest for {run_id}")
    return value


def _product(folder: Path, manifest: dict, name: str) -> Path:
    spec = next(p for p in manifest["products"] if p["file"] == name)
    path = folder / name
    if fingerprint(path) != {k: spec[k] for k in ("bytes", "sha256")}:
        raise ValueError(f"Product does not match its manifest: {path}")
    return path


def _load_inputs(root: Path, run_id: str):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", run_id) or run_id == "latest":
        raise ValueError("Invalid source run ID")
    gold_path = root / "data/gold/northern" / run_id / "manifest.json"
    gold = _read_manifest(gold_path, run_id, "gold")
    silver_path = root / "data/silver/northern" / run_id / "manifest.json"
    if sha256_file(silver_path) != gold["upstream_sha256"]:
        raise ValueError("Gold run does not match the silver manifest")
    silver = _read_manifest(silver_path, run_id, "silver")
    table = pd.read_csv(_product(gold_path.parent, gold, "municipal_service_inventory.csv"),
                        dtype={"csduid": str})
    if gold.get("service_scope") != SCOPE_ID or CORE_TOTAL not in table:
        raise ValueError("Selected run predates the direct-service scope; run on-mha build to create a scoped gold inventory")
    regions = gpd.read_file(_product(silver_path.parent, silver, "study_regions.gpkg"), layer="csd_regions")
    origins = gpd.read_file(_product(silver_path.parent, silver, "study_origins.gpkg"), layer="csd_origins")
    sites = gpd.read_file(_product(silver_path.parent, silver, "service_locations.gpkg"), layer="mohserlo_locations")
    da = gpd.read_file(_product(silver_path.parent, silver, "dissemination_areas.gpkg"), layer="da_regions")
    for frame in (regions, origins, sites, da):
        frame["csduid"] = frame["csduid"].astype(str)
    if not table.csduid.is_unique or not regions.csduid.is_unique or not origins.csduid.is_unique:
        raise ValueError("CSD identifiers must be unique")
    if set(table.csduid) != set(regions.csduid):
        raise ValueError("Gold CSDs and silver region geometries differ")
    if set(origins.csduid) != set(table.loc[table.geometry_available, "csduid"]):
        raise ValueError("Silver origin coverage differs from gold geometry flag")
    if (not sites.core_scope_status.eq("included").all() or not sites.OGF_ID.is_unique
            or not sites.core_service_class.isin(CLASS_LABELS).all()):
        raise ValueError("City map inputs contain excluded, unknown-class or duplicate records")
    for key, column in CLASS_COLUMNS.items():
        by_csd = sites.loc[sites.core_service_class.eq(key)].groupby("csduid").size()
        expected = table.csduid.map(by_csd).fillna(0)
        if not expected[table.geometry_available].eq(table.loc[table.geometry_available, column]).all():
            raise ValueError(f"Silver site distribution does not match gold counts: {key}")
    points = origins[["csduid", "geometry"]].merge(table, on="csduid", validate="one_to_one")
    return (table, regions.to_crs(MAP_CRS), points.to_crs(MAP_CRS), sites.to_crs(MAP_CRS),
            da.to_crs(MAP_CRS), gold_path, silver_path)


def _setup(plt):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11,
                         "text.color": INK, "axes.labelcolor": INK,
                         "axes.edgecolor": "#C7D2DC", "xtick.color": MUTED,
                         "ytick.color": MUTED, "figure.facecolor": "white",
                         "axes.facecolor": "white", "savefig.facecolor": "white"})


def _heading(fig, title: str, subtitle: str, footer: str):
    fig.text(.055, .965, title, fontsize=21, fontweight="bold", va="top")
    fig.text(.055, .965 - 31 / (72 * fig.get_figheight()), subtitle, fontsize=11, color=MUTED, va="top")
    fig.text(.055, .025, footer, fontsize=9, color=MUTED, va="bottom")


def _save(plt, fig, folder: Path, name: str) -> dict:
    path = folder / name
    fig.savefig(path, dpi=180)
    plt.close(fig)
    return {"file": name, "format": "PNG", **fingerprint(path)}


def _service_types(plt, table, folder):
    totals = pd.Series({key: table[col].sum() for key, col in CLASS_COLUMNS.items()})
    totals = totals[totals.gt(0)].sort_values()
    labels = [CLASS_LABELS[key] for key in totals.index]
    fig, ax = plt.subplots(figsize=(11.8, 5.3))
    fig.subplots_adjust(left=.36, right=.91, top=.76, bottom=.20)
    colors = [CLASS_COLORS[key] for key in totals.index]
    bars = ax.barh(labels, totals, color=colors, height=.68)
    ax.bar_label(bars, fmt="%.0f", padding=5, color=INK, fontsize=10)
    ax.set_xlim(0, max(totals) * 1.15)
    ax.set_xlabel("Directory records")
    ax.grid(axis="x", color="#E5EAF0", linewidth=.8)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)
    ax.spines[["top", "right", "left"]].set_visible(False)
    _heading(fig, "Core mental health and addiction directory inventory",
             "Northern Ontario and the Barrie corridor · mutually exclusive source detail classifications",
             "MOHSERLO · Homelessness and specific treatment modalities require separate inventories; absent data are not zeros.")
    return _save(plt, fig, folder, "01_service_type_inventory.png")


def _coverage(plt, metrics, folder):
    fig, ax = plt.subplots(figsize=(11, 5.3))
    fig.subplots_adjust(left=.24, right=.94, top=.76, bottom=.22)
    categories = ("Census subdivisions", "Known 2021 population")
    values = [(metrics["no_record_csds"], metrics["record_csds"], metrics["unknown_record_csds"]),
              (metrics["no_record_known_population"], metrics["record_known_population"], metrics["unknown_record_known_population"])]
    for i, row in enumerate(values):
        start = 0.0
        total = sum(row)
        if total == 0:
            continue
        for value, color, labelcolor in zip(row, (SLATE, TEAL, "#D6A75D"), (INK, "white", INK)):
            if not value:
                continue
            share = 100 * value / total
            ax.barh(i, share, left=start, color=color, height=.5)
            if share >= 9:
                ax.text(start + share/2, i, f"{share:.1f}%\n{value:,}", color=labelcolor,
                        ha="center", va="center", fontweight="bold", fontsize=12)
            else:
                ax.annotate(f"{share:.1f}% ({value:,})", xy=(start + share/2, i), xytext=(0, 18),
                            textcoords="offset points", ha="center", fontsize=9)
            start += share
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=SLATE, label="No MHA organization record"),
                       Patch(color=TEAL, label="At least one record"),
                       Patch(color="#D6A75D", label="Unknown count")], loc="upper center",
              bbox_to_anchor=(.5, -.20), ncol=3, frameon=False, fontsize=9)
    ax.set_yticks([0, 1], categories)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
    ax.tick_params(length=0)
    ax.spines[:].set_visible(False)
    _heading(fig, "Where are mental health and addiction records?",
             "Local CSD directory presence compared with the distribution of known residents",
             f"Statistics Canada Census 2021 + MOHSERLO · {metrics['missing_population_csds']} CSDs lack population counts. Zero records does not establish absence of care.")
    return _save(plt, fig, folder, "02_mha_directory_coverage.png")


def _population_relationship(plt, table, folder):
    valid = table.loc[table.population_2021.gt(0) & table[MHA].notna()].copy()
    fig, ax = plt.subplots(figsize=(11, 6.5))
    fig.subplots_adjust(left=.10, right=.94, top=.85, bottom=.15)
    for mask, color, label in [(valid[MHA].eq(0), SLATE, "No MHA organization record"),
                               (valid[MHA].gt(0), TEAL, "At least one record")]:
        ax.scatter(valid.loc[mask, "population_2021"], valid.loc[mask, MHA], s=33,
                   color=color, alpha=.83, edgecolors="white", linewidths=.4, label=label)
    names = {"Thunder Bay": (7, 5), "Greater Sudbury / Grand Sudbury": (-6, 7),
             "Sault Ste. Marie": (7, 2), "North Bay": (7, 2), "Kenora": (7, 6),
             "Fort Frances": (-7, 7), "Barrie": (-6, -13), "Timmins": (7, 7)}
    for _, row in valid.iterrows():
        if row.csd_name not in names:
            continue
        dx, dy = names[row.csd_name]
        ax.annotate("Greater Sudbury" if row.csd_name.startswith("Greater Sudbury") else row.csd_name,
                    (row.population_2021, row[MHA]), xytext=(dx, dy), textcoords="offset points",
                    fontsize=9, ha="left" if dx > 0 else "right", color=INK)
    ax.set_xscale("log")
    from matplotlib.ticker import FuncFormatter, MaxNLocator
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_ylim(-.9, max(2, valid[MHA].max()) * 1.18)
    ax.set_xlabel("2021 CSD population (log scale)")
    ax.set_ylabel("MHA organization directory records")
    ax.grid(alpha=.25)
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    omitted = len(table) - len(valid)
    _heading(fig, "Population and recorded service concentration", f"{len(valid)} CSDs with a positive known population and a known record count",
             f"Census 2021 + MOHSERLO · {omitted} CSDs omitted for zero/missing population or unknown count. No capacity or demand inferred.")
    return _save(plt, fig, folder, "03_mha_records_vs_population.png")


def _map(plt, regions, points, folder):
    from matplotlib.lines import Line2D
    from matplotlib import patheffects
    fig, axes = plt.subplots(1, 2, figsize=(14, 8), gridspec_kw={"width_ratios": [1.12, 1]})
    fig.subplots_adjust(left=.05, right=.95, top=.85, bottom=.16, wspace=.09)
    extent = regions.total_bounds
    names = {"Kenora": (5, 6), "Fort Frances": (5, -10), "Thunder Bay": (5, 7),
             "Timmins": (6, 5), "Sault Ste. Marie": (-5, -12),
             "Greater Sudbury / Grand Sudbury": (-6, 10), "North Bay": (5, 7),
             "Barrie": (6, -10)}
    for i, ax in enumerate(axes):
        ax.set_facecolor(BG)
        regions.plot(ax=ax, color="#E6EBEF", edgecolor="#ABB9C2", linewidth=.32)
        zero = points[points[MHA].eq(0)]
        pos = points[points[MHA].gt(0)].sort_values(MHA, ascending=False)
        unknown = points[points[MHA].isna()]
        if len(zero):
            ax.scatter(zero.geometry.x, zero.geometry.y, s=8, color="#8495A0", alpha=.72, linewidths=0, zorder=2)
        if len(pos):
            ax.scatter(pos.geometry.x, pos.geometry.y, s=pos[MHA]*13, color=TEAL, alpha=.82,
                       edgecolors="white", linewidths=.5, zorder=3)
        if len(unknown):
            ax.scatter(unknown.geometry.x, unknown.geometry.y, s=20, color="#D6A75D", marker="x", zorder=4)
        if i == 0:
            pad = 45_000
            bounds = (extent[0]-pad, extent[2]+pad, extent[1]-pad, extent[3]+pad)
            label_names = {"Kenora", "Fort Frances", "Thunder Bay", "Timmins"}
            distance, title = 200_000, "A. Entire study region"
        else:
            # Detail view of the southeastern corridor; use projected metres.
            bounds = (890_000, 1_515_000, 11_950_000, 12_570_000)
            label_names = set(names) - {"Kenora", "Fort Frances", "Thunder Bay"}
            distance, title = 100_000, "B. Southeastern corridor detail"
        ax.set_xlim(bounds[:2]); ax.set_ylim(bounds[2:]); ax.set_aspect("equal")
        for _, row in pos[pos.csd_name.isin(label_names)].iterrows():
            x, y = row.geometry.x, row.geometry.y
            if not (bounds[0] <= x <= bounds[1] and bounds[2] <= y <= bounds[3]):
                continue
            dx, dy = names[row.csd_name]
            name = "Greater Sudbury" if row.csd_name.startswith("Greater Sudbury") else row.csd_name
            text = ax.annotate(name, (x, y), xytext=(dx, dy), textcoords="offset points",
                               ha="left" if dx > 0 else "right", fontsize=9, zorder=5)
            text.set_path_effects([patheffects.withStroke(linewidth=2.5, foreground="white")])
        x0 = bounds[0] + .05*(bounds[1]-bounds[0]); y0 = bounds[2] + .04*(bounds[3]-bounds[2])
        ax.plot([x0, x0+distance], [y0, y0], color=INK, linewidth=2.2, zorder=6)
        ax.text(x0+distance/2, y0+.012*(bounds[3]-bounds[2]), f"{distance//1000} km", ha="center", fontsize=9)
        ax.set_title(title, fontsize=13, fontweight="bold", loc="left")
        ax.set_xticks([]); ax.set_yticks([])
        ax.spines[:].set_color("#D7E0E6")
    handles = [Line2D([], [], marker="o", linestyle="None", markerfacecolor="#8495A0", markeredgecolor="none", markersize=4, label="No record")]
    handles += [Line2D([], [], marker="o", linestyle="None", markerfacecolor=TEAL, markeredgecolor="white",
                       markersize=(n*13)**.5, label=f"{n} records" if n != 1 else "1 record") for n in (1, 5, 15, 25)]
    if len(unknown):
        handles.append(Line2D([], [], marker="x", linestyle="None", color="#D6A75D", label="Unknown count"))
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(.5, .079), ncol=len(handles),
               frameon=False, title="MHA organization records per CSD · circle area proportional to count")
    _heading(fig, "Mental health and addiction organization records by municipality",
             "Points represent CSD origin proxies, not individual provider addresses · Ontario Lambert projection",
             "Sources: Census 2021 boundaries and Ontario MOHSERLO · No record does not establish absence of care; travel access is not modelled.")
    return _save(plt, fig, folder, "04_mha_municipality_map.png")


def largest_communities(table, n=5):
    """Rank by known 2021 CSD population, not service count."""
    return table.loc[table.population_2021.notna()].sort_values(
        ["population_2021", "csduid"], ascending=[False, True]).head(n)


def _padded_bounds(bounds, min_width=3000):
    x0, y0, x1, y1 = bounds
    cx, cy = (x0+x1)/2, (y0+y1)/2
    # Square extents keep the two map panels aligned while preserving scale.
    width = height = max(x1-x0, y1-y0, min_width)*1.22
    return cx-width/2, cx+width/2, cy-height/2, cy+height/2


def _city_map(plt, city, regions, areas, sites, rank, folder):
    """Actual source-record coordinates; group coincident records without jitter."""
    from matplotlib.offsetbox import AnnotationBbox, DrawingArea
    from matplotlib.patches import Patch, Wedge
    import math

    city_id = city.csduid
    name = "Greater Sudbury" if city.csd_name.startswith("Greater Sudbury") else city.csd_name
    boundary = regions.loc[regions.csduid.eq(city_id)]
    das = areas.loc[areas.csduid.eq(city_id)]
    local = sites.loc[sites.csduid.eq(city_id)].copy()
    if boundary.empty or boundary.geometry.isna().all():
        raise ValueError(f"City has no mapped CSD geometry: {name}")
    local["x"], local["y"] = local.geometry.x, local.geometry.y
    grouped = list(local.groupby(["x", "y"]))
    classes = local.core_service_class.value_counts().to_dict()
    full = _padded_bounds(boundary.total_bounds)
    detail = _padded_bounds(local.total_bounds) if len(local) else full
    # If all recorded sites span the municipality, use a robust central detail
    # while keeping every site in panel A. The actual included count is labelled.
    if grouped and (detail[1]-detail[0])/(full[1]-full[0]) > .7 and (detail[3]-detail[2])/(full[3]-full[2]) > .7:
        detail = _padded_bounds([local.x.quantile(.15), local.y.quantile(.15),
                                 local.x.quantile(.85), local.y.quantile(.85)])
    fig, axes = plt.subplots(1, 2, figsize=(12.7, 7.8))
    fig.subplots_adjust(left=.06, right=.94, top=.82, bottom=.22, wspace=.14)
    for ax, bounds, title in zip(axes, (full, detail), ("A. Municipal boundary", "B. Service-location detail")):
        ax.set_facecolor(BG)
        boundary.plot(ax=ax, color="#E6EBEF", edgecolor="#688393", linewidth=.9)
        if len(das):
            das.boundary.plot(ax=ax, color="#B6C3CB", linewidth=.42)
        visible = 0
        for (x, y), records in grouped:
            if not (bounds[0] <= x <= bounds[1] and bounds[2] <= y <= bounds[3]):
                continue
            visible += len(records)
            radius = 4.4 * math.sqrt(len(records))
            icon = DrawingArea(2*radius+2, 2*radius+2, 0, 0)
            angle = 90.0
            for key in CLASS_LABELS:
                count = int(records.core_service_class.eq(key).sum())
                if count:
                    end = angle+360*count/len(records)
                    icon.add_artist(Wedge((radius+1, radius+1), radius, angle, end,
                                          facecolor=CLASS_COLORS[key], edgecolor="white", linewidth=.5))
                    angle = end
            ax.add_artist(AnnotationBbox(icon, (x, y), frameon=False, pad=0, zorder=5))
        ax.set_xlim(bounds[:2]); ax.set_ylim(bounds[2:]); ax.set_aspect("equal")
        # Choose a round scale bar appropriate to the panel's projected extent.
        width = bounds[1]-bounds[0]
        target = width*.22
        distance = max(x for x in (250, 500, 1000, 2000, 5000, 10000, 20000, 50000) if x <= max(target, 250))
        length = distance / width
        ax.plot([.06, .06+length], [-.035, -.035], transform=ax.transAxes, clip_on=False,
                color=INK, linewidth=2, zorder=6)
        label = f"{distance/1000:g} km" if distance >= 1000 else f"{distance} m"
        ax.text(.06+length/2, -.055, label, transform=ax.transAxes, ha="center", va="top", fontsize=9)
        ax.set_title(f"{title} ({visible} records)", fontsize=12, fontweight="bold", loc="left")
        ax.set_xticks([]); ax.set_yticks([]); ax.spines[:].set_color("#D7E0E6")
    handles = [Patch(facecolor=CLASS_COLORS[key], label=f"{CLASS_LABELS[key]} ({classes.get(key,0)})")
               for key in CLASS_LABELS if classes.get(key,0)]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(.5,.092), ncol=min(3,max(1,len(handles))),
               frameon=False, fontsize=9, title="Source detail classifications · coincident records grouped into proportionate symbols")
    _heading(fig, f"{name} | Mental health and addiction directory records",
             f"2021 population: {int(city.population_2021):,}   ·   {len(local)} records at {len(grouped)} distinct source coordinates   ·   CSD rank {rank} by population",
             "MOHSERLO + Census 2021 DA boundaries · Map shows directory locations; no homelessness inventory or confirmed program capacity.")
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    product = _save(plt, fig, folder, f"05_city_{rank:02d}_{slug}.png")
    return {**product, "csduid": city_id, "csd_name": name, "population_rank": rank,
            "population_2021": int(city.population_2021), "core_records": len(local), "distinct_coordinates": len(grouped)}


def build_plots(root: Path, run_id: str | None = None) -> dict:
    """Build a separately versioned plot suite linked to exact gold/silver inputs."""
    try:
        import matplotlib
    except ImportError as exc:
        raise RuntimeError('Plotting requires the optional plots extra: uv sync --extra plots --extra dev') from exc
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _setup(plt)
    if run_id is None:
        run_id = latest_run(root).get("run_id")
    if run_id is None:
        raise FileNotFoundError("No completed gold run; run on-mha build first")
    table, regions, points, sites, areas, gold, silver = _load_inputs(root, run_id)
    plot_id = new_run_id()
    folder = root / "data/gold/plots/northern" / run_id / plot_id
    folder.mkdir(parents=True, exist_ok=False)
    metrics = coverage_summary(table)
    products = [_service_types(plt, table, folder), _coverage(plt, metrics, folder),
                _population_relationship(plt, table, folder), _map(plt, regions, points, folder)]
    for rank, (_, city) in enumerate(largest_communities(table).iterrows(), start=1):
        products.append(_city_map(plt, city, regions, areas, sites, rank, folder))
    manifest = {"schema_version": 1, "status": "complete", "source_run_id": run_id,
                "plot_run_id": plot_id, "created_utc": utc_now(), "map_crs_epsg": MAP_CRS,
                "inputs": [{"manifest": str(p.relative_to(root)), "sha256": sha256_file(p)} for p in (gold, silver)],
                "service_scope": SCOPE_ID, "metrics": metrics, "products": products,
                "interpretation": "Directory records only; zero records are not verified service absence."}
    write_json(folder / "manifest.json", manifest)
    return {"directory": str(folder), **manifest}
