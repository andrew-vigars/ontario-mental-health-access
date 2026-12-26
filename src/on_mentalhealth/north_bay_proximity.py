"""Minimal descriptive point-based North Bay proximity analysis.

Distances use projected civic/address proxies, not pedestrian routes or demand.
The earlier network layer is retained independently for future route analysis.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from .lakehouse import new_run_id
from .north_bay_access import read_json
from .north_bay_plots import SHORT_NAMES, SUBTYPES
from .plots import MAP_CRS, _setup, _heading, _save, INK, MUTED
from .provenance import fingerprint, utc_now, write_json

RADII_M = (500, 1000, 2000, 3000)
ORIGINS = ("NB08", "NB09")
COLORS = {"direct_or_intake": "#237C83", "conditional_access": "#C48037", "not_public_endpoint": "#A6B3BD"}
LABELS = {"direct_or_intake": "Direct/intake program at site", "conditional_access": "Conditional access only",
          "not_public_endpoint": "Not public access endpoint"}


def point_distances(sites):
    """Complete point-to-point matrix; missing geometry stays missing."""
    if sites.crs is None or sites.crs.to_epsg() != MAP_CRS:
        raise ValueError("Point distance requires Ontario Lambert projected metres")
    if not sites.facility_id.is_unique:
        raise ValueError("Duplicate facility IDs")
    rows = []
    for origin in sites.itertuples():
        for dest in sites.itertuples():
            d = None if origin.geometry is None or dest.geometry is None else origin.geometry.distance(dest.geometry)
            rows.append({"origin_id": origin.facility_id, "destination_id": dest.facility_id, "distance_m": d,
                         "distance_method": "projected_euclidean_point_proxy"})
    return pd.DataFrame(rows)


def catchment_summary(distances, sites, programs, origins=ORIGINS, radii=RADII_M):
    """Cumulative site and program-entry counts; omit self and unlocated sites."""
    rows = []
    for origin in origins:
        other = distances.loc[distances.origin_id.eq(origin) & distances.destination_id.ne(origin)]
        if other.empty:
            raise ValueError(f"Missing catchment origin {origin}")
        for radius in radii:
            contained = set(other.loc[other.distance_m.le(radius), "destination_id"])
            s = sites.loc[sites.facility_id.isin(contained)]
            p = programs.loc[programs.facility_id.isin(contained)]
            rows.append({"origin_id": origin, "radius_m": radius, "all_site_proxies": len(s),
                         "direct_or_intake_sites": int(s.site_access_class.eq("direct_or_intake").sum()),
                         "conditional_only_sites": int(s.site_access_class.eq("conditional_access").sum()),
                         "non_public_sites": int(s.site_access_class.eq("not_public_endpoint").sum()),
                         "direct_or_intake_programs": int(p.endpoint_class.eq("direct_or_intake").sum()),
                         "conditional_programs": int(p.endpoint_class.eq("conditional_access").sum()),
                         "all_documented_programs_at_site": len(p),
                         "unknown_other_site_distances": int(other.distance_m.isna().sum())})
    return pd.DataFrame(rows)


def _verified_file(folder, manifest, name):
    row = next(p for p in manifest["products"] if p["file"] == name)
    p = folder / name
    if fingerprint(p) != {k: row[k] for k in ("bytes", "sha256")}:
        raise ValueError(f"Source product mismatch: {name}")
    return p


def build_proximity(root: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch, Circle
    from matplotlib.lines import Line2D
    from matplotlib import patheffects
    _setup(plt)
    base = root / "data/gold/access/north_bay"
    latest = read_json(base / "latest.json")
    source = (root / latest["manifest"]).resolve()
    if not source.is_relative_to(base.resolve()):
        raise ValueError("Unexpected access manifest path")
    manifest = read_json(source)
    if manifest.get("status") != "complete_provisional_local_only":
        raise ValueError("Access input is not a completed local pilot")
    points_file = _verified_file(source.parent, manifest, "resolved_site_proxies.gpkg")
    programs_file = _verified_file(source.parent, manifest, "program_access_audit.csv")
    sites = gpd.read_file(points_file).to_crs(MAP_CRS)
    programs = pd.read_csv(programs_file, dtype=str).fillna("")
    classes = {}
    for fid, group in programs.groupby("facility_id"):
        statuses = set(group.endpoint_class)
        classes[fid] = next(k for k in COLORS if k in statuses)
    sites["site_access_class"] = sites.facility_id.map(classes).fillna("not_public_endpoint")
    distances = point_distances(sites)
    catchments = catchment_summary(distances, sites, programs)
    dest = programs.loc[programs.facility_id.ne("") & programs.endpoint_class.ne("not_public_endpoint")]
    nearest = []
    for oid in ORIGINS:
        sub = distances.loc[distances.origin_id.eq(oid) & distances.destination_id.ne(oid)]
        joined = dest.merge(sub, left_on="facility_id", right_on="destination_id", how="left")
        for subtype, (name, _, domain) in SUBTYPES.items():
            eligible = joined.loc[joined.primary_subtype.eq(subtype)].dropna(subset=["distance_m"]).sort_values("distance_m")
            if eligible.empty:
                nearest.append({"origin_id":oid,"primary_subtype":subtype,"subtype_name":name,"domain":domain,
                                "nearest_candidate_site_id":None,"distance_m":None,"access_class":None})
            else:
                row=eligible.iloc[0]
                nearest.append({"origin_id":oid,"primary_subtype":subtype,"subtype_name":name,"domain":domain,
                                "nearest_candidate_site_id":row.facility_id,"distance_m":row.distance_m,"access_class":row.endpoint_class})
    # Only contextual census boundaries are used in the map; the road graph is not an input.
    silver_input = next(i for i in manifest["inputs"] if i["path"].replace("\\","/").startswith("data/silver/northern/"))
    silver_path = root / silver_input["path"]
    if fingerprint(silver_path) != {k:silver_input[k] for k in ("bytes","sha256")}:
        raise ValueError("Parent silver manifest changed")
    silver = read_json(silver_path)
    da_file = _verified_file(silver_path.parent,silver,"dissemination_areas.gpkg")
    da = gpd.read_file(da_file,layer="da_regions",where="csduid = '3548044'").to_crs(MAP_CRS)
    folder = root / "data/gold/proximity/north_bay" / manifest["pilot_run_id"] / new_run_id()
    folder.mkdir(parents=True,exist_ok=False)
    distances.to_csv(folder/"site_distance_matrix_long.csv",index=False)
    distances.pivot(index="origin_id",columns="destination_id",values="distance_m").to_csv(folder/"site_distance_matrix_m.csv")
    catchments.to_csv(folder/"shelter_proximity_counts.csv",index=False)
    pd.DataFrame(nearest).to_csv(folder/"nearest_candidate_service_by_subtype.csv",index=False)
    buffers=[]
    for oid in ORIGINS:
        geom=sites.loc[sites.facility_id.eq(oid),"geometry"].iloc[0]
        for radius in RADII_M:
            buffers.append({"origin_id":oid,"radius_m":radius,"geometry":geom.buffer(radius)})
    gpd.GeoDataFrame(buffers,geometry="geometry",crs=MAP_CRS).to_file(folder/"shelter_radial_catchments.gpkg",layer="radial_catchments",index=False)
    # All panels use the same extent and distinct proportional radii.
    extent=sites.total_bounds
    for item in buffers:
        if item["radius_m"]==2000:
            b=item["geometry"].bounds
            extent=np.array([min(extent[0],b[0]),min(extent[1],b[1]),max(extent[2],b[2]),max(extent[3],b[3])])
    fig,axes=plt.subplots(1,2,figsize=(13,8.5));fig.subplots_adjust(left=.07,right=.94,top=.76,bottom=.19,wspace=.15)
    circle_colors={500:"#CEB87C",1000:"#97834A",2000:"#6B5E32"}
    for ax,oid in zip(axes,ORIGINS):
        da.plot(ax=ax,facecolor="#F3F6F8",edgecolor="#D1DAE0",linewidth=.45)
        origin=sites.loc[sites.facility_id.eq(oid)].iloc[0]
        for radius in reversed(tuple(circle_colors)):
            ax.add_patch(Circle((origin.geometry.x,origin.geometry.y),radius,facecolor="none",edgecolor=circle_colors[radius],lw=1.4,ls="--"))
        for k,c in COLORS.items():
            layer=sites.loc[sites.site_access_class.eq(k)&sites.facility_id.ne(oid)&sites.geometry.notna()]
            if len(layer):layer.plot(ax=ax,color=c,edgecolor="white",markersize=41,zorder=5)
        ax.scatter(origin.geometry.x,origin.geometry.y,marker="*",s=180,c="#935B88",edgecolors="white",zorder=6)
        for fid in ("NB01", *(x for x in ORIGINS if x!=oid)):
            landmark=sites.loc[sites.facility_id.eq(fid)].iloc[0]
            label="Hospital campus" if fid=="NB01" else SHORT_NAMES[fid]
            ax.annotate(label,(landmark.geometry.x,landmark.geometry.y),xytext=(8,-10),textcoords="offset points",
                        fontsize=8,ha="left",va="top",zorder=7,path_effects=[patheffects.withStroke(linewidth=2,foreground="white")])
        ax.set_xlim(extent[[0,2]]+[-180,180]);ax.set_ylim(extent[[1,3]]+[-180,180]);ax.set_aspect("equal");ax.set_axis_off()
        counts=catchments.loc[catchments.origin_id.eq(oid)&catchments.radius_m.eq(2000)].iloc[0]
        ax.set_title(f"{SHORT_NAMES[oid]}\n{counts.direct_or_intake_sites + counts.conditional_only_sites} candidate sites within 2 km",loc="left",fontsize=13,fontweight="bold")
        for radius,c in circle_colors.items():
            ax.text(origin.geometry.x-radius*.96,origin.geometry.y+radius*.28,f"{radius/1000:g} km",fontsize=9,color=c,ha="right",path_effects=[patheffects.withStroke(linewidth=2,foreground="white")])
    handles=[Patch(color=v,label=LABELS[k]) for k,v in COLORS.items()]+[Line2D([0],[0],marker="*",color="#935B88",linestyle="none",markersize=14,label="Shelter origin")]
    fig.legend(handles=handles,loc="lower center",bbox_to_anchor=(.5,.095),ncol=2,frameon=False,fontsize=10)
    _heading(fig,"North Bay | Shelter proximity catchments","Same scale on both maps; 0.5, 1 and 2 km straight-line radii around civic address proxies",
             "Circular buffers describe physical proximity, not walking times or observed access. Local-only pending municipal reuse terms.")
    _save(plt,fig,folder,"01_shelter_proximity_catchments.png")
    fig,axes=plt.subplots(1,2,figsize=(12,5.8),sharey=True);fig.subplots_adjust(left=.09,right=.95,top=.78,bottom=.22,wspace=.20)
    ymax=max((catchments.direct_or_intake_sites+catchments.conditional_only_sites).max()+2,4)
    for ax,oid in zip(axes,ORIGINS):
        c=catchments.loc[catchments.origin_id.eq(oid)];x=np.arange(len(c));a=c.direct_or_intake_sites;b=c.conditional_only_sites
        ax.bar(x,a,color=COLORS["direct_or_intake"],width=.7);ax.bar(x,b,bottom=a,color=COLORS["conditional_access"],width=.7)
        for j,total in enumerate(a+b):ax.text(j,total+.15,str(total),ha="center",fontsize=10,fontweight="bold")
        ax.set_xticks(x,[f"{n/1000:g} km" for n in c.radius_m]);ax.set_ylim(0,ymax);ax.set_title(SHORT_NAMES[oid],loc="left",fontweight="bold");ax.set_axisbelow(True);ax.grid(axis="y",alpha=.18);ax.spines[["top","right"]].set_visible(False)
    axes[0].set_ylabel("Other candidate service sites")
    fig.legend(handles=handles[:2],loc="lower center",bbox_to_anchor=(.5,.09),ncol=2,frameon=False)
    _heading(fig,"North Bay | Cumulative service proximity","Direct/intake sites and conditional-only sites counted once; origin shelter excluded",
             "Distance is straight-line radius; no routing, opening-hour, capacity, safety or eligibility guarantees.")
    _save(plt,fig,folder,"02_candidate_site_counts_by_radius.png")
    result={"status":"complete_provisional_local_only","directory":str(folder),"created_utc":utc_now(),
            "method":"projected_euclidean_point_proxy","radii_m":list(RADII_M),"pilot_run_id":manifest["pilot_run_id"],
            "metrics":{"site_proxies":int(sites.geometry.notna().sum()),"candidate_access_sites":int(sites.site_access_class.ne("not_public_endpoint").sum()),"program_entries":len(programs)},
            "inputs":[{"path":str(p.relative_to(root)),**fingerprint(p)} for p in (source,points_file,programs_file,silver_path,da_file)],
            "products":[{"file":p.name,**fingerprint(p)} for p in sorted(folder.iterdir())],
            "limitations":"Point-buffer proximity is descriptive only, not walking distance or live access; municipal reuse terms unspecified. No routing or optimization."}
    write_json(folder/"manifest.json",result)
    write_json(folder.parent.parent/"latest.json",{"directory":str(folder.relative_to(root)),"manifest":str((folder/"manifest.json").relative_to(root))})
    return result
