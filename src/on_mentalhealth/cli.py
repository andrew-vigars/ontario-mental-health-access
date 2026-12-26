"""Command-line entry point for the local lakehouse."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .lakehouse import build_northern, latest_run
from .acquisition.sources import ALL_SOURCES, CORE_SOURCES, acquire_sources


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(),
                        help="Project root (default: current working directory)")
    sub = parser.add_subparsers(dest="command", required=True)
    acquire = sub.add_parser("acquire", help="Acquire independent local bronze source snapshots")
    acquire.add_argument("--source", choices=ALL_SOURCES, action="append",
                         help="Repeat to select specific sources; default: core census and service sources")
    acquire.add_argument("--include-roads", action="store_true", help="Also acquire the Ontario NRN release")
    acquire.add_argument("--import-cache", type=Path, help="Optional one-time import from an existing GeoCANOE bronze cache")
    acquire.add_argument("--offline", action="store_true", help="Use only already-existing local files; never access the network")
    build = sub.add_parser("build", help="Build a new northern bronze/silver/gold run")
    build.add_argument("--run-id", help="Optional unique run identifier; existing runs are never overwritten")
    plot = sub.add_parser("plot", help="Generate descriptive plots from a completed gold run")
    plot.add_argument("--run-id", help="Gold run to plot (default: latest completed run)")
    pilot_plot = sub.add_parser("plot-north-bay", help="Plot the provisional North Bay program inventory")
    pilot_plot.add_argument("--pilot-run-id", help="Select a pilot run (default: latest completed pilot)")
    access = sub.add_parser("access-north-bay", help="Build provisional North Bay pedestrian network diagnostics from local OSM data")
    access.add_argument("--pilot-run-id", help="Select a pilot run (default: latest completed pilot)")
    sub.add_parser("proximity-north-bay", help="Build the minimal point-based North Bay proximity baseline (no routing)")
    sub.add_parser("temporal-north-bay", help="Summarize recurring weekly service windows and point proximity (no routing)")
    sub.add_parser("status", help="Inspect the latest successful northern run")
    args = parser.parse_args()
    root = args.root.resolve()
    if not (root / "pyproject.toml").is_file() or not (root / "registry/sources.csv").is_file():
        parser.error("--root must identify the Ontario Mental Health project root")
    if args.command == "acquire":
        selected = list(args.source or CORE_SOURCES)
        if args.include_roads and ALL_SOURCES[-1] not in selected:
            selected.append(ALL_SOURCES[-1])
        result = acquire_sources(root, list(dict.fromkeys(selected)), offline=args.offline,
                                 import_cache=args.import_cache.expanduser().resolve() if args.import_cache else None)
    elif args.command == "build":
        result = build_northern(root, args.run_id)
    elif args.command == "plot":
        from .plots import build_plots
        result = build_plots(root, args.run_id)
    elif args.command == "plot-north-bay":
        from .north_bay_plots import build_pilot_plots
        result = build_pilot_plots(root, args.pilot_run_id)
    elif args.command == "access-north-bay":
        from .north_bay_access import build_access
        result = build_access(root, args.pilot_run_id)
    elif args.command == "proximity-north-bay":
        from .north_bay_proximity import build_proximity
        result = build_proximity(root)
    elif args.command == "temporal-north-bay":
        from .north_bay_temporal import build_temporal
        result = build_temporal(root)
    else:
        result = latest_run(root)
    print(json.dumps(result, indent=2))
