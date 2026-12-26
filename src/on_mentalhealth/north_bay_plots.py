"""Gold reconnaissance figures from the verified-hash North Bay silver pilot.

These are provisional descriptive products, not a complete service directory or
walking-accessibility model. Missing and restricted locations are kept distinct.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import math

import geopandas as gpd
import numpy as np
import pandas as pd

from .lakehouse import new_run_id
from .plots import MAP_CRS, INK, MUTED, BG, _product, _read_manifest, _setup, _heading, _save, _padded_bounds
from .provenance import fingerprint, sha256_file, utc_now, write_json

CSD = "3548044"
DOMAIN_COLORS = {"Addiction": "#C48037", "Mental health / crisis": "#237C83",
                 "Housing / homelessness": "#4776A8", "Integrated / navigation": "#7459A4"}
SUBTYPES = {
    "withdrawal_management": ("Detox / withdrawal management", "Detox", "Addiction"),
    "residential_addiction_treatment": ("Residential addiction treatment", "Residential treatment", "Addiction"),
    "residential_supportive_recovery": ("Residential supportive recovery", "Supportive recovery", "Addiction"),
    "opioid_agonist_treatment": ("Opioid agonist treatment (OAT)", "OAT", "Addiction"),
    "rapid_access_addiction_medicine": ("Rapid access addiction medicine (RAAM)", "RAAM", "Addiction"),
    "outpatient_addiction": ("Outpatient addiction", "Outpatient addiction", "Addiction"),
    "harm_reduction": ("Harm reduction", "Harm reduction", "Addiction"),
    "inpatient_psychiatry": ("Inpatient psychiatry", "Inpatient psychiatry", "Mental health / crisis"),
    "outpatient_mental_health": ("Outpatient mental health", "Outpatient MH", "Mental health / crisis"),
    "crisis_stabilization": ("Crisis stabilization", "Crisis stabilization", "Mental health / crisis"),
    "emergency_shelter": ("Emergency shelter", "Emergency shelter", "Housing / homelessness"),
    "transitional_housing": ("Transitional housing", "Transitional housing", "Housing / homelessness"),
    "supportive_housing": ("Supportive housing", "Supportive housing", "Housing / homelessness"),
    "addiction_supportive_housing": ("Addiction supportive housing", "Addiction housing", "Housing / homelessness"),
    "housing_navigation": ("Housing navigation", "Housing navigation", "Housing / homelessness"),
    "street_outreach": ("Street outreach", "Street outreach", "Housing / homelessness"),
    "integrated_mha_support": ("Integrated mental health and addiction support", "Integrated MHA", "Integrated / navigation"),
    "peer_support_drop_in": ("Peer support / drop-in", "Peer drop-in", "Integrated / navigation"),
    "assessment_navigation": ("Assessment / navigation", "Assessment / navigation", "Integrated / navigation"),
}
READINESS_COLORS = {"coordinate_proxy": "#237C83", "geocode_pending": "#E4B66A", "no_fixed_site": "#B5C0C9"}
READINESS_LABELS = {"coordinate_proxy": "Address / campus proxy", "geocode_pending": "Geocode pending",
                    "no_fixed_site": "No fixed site documented"}
SHORT_NAMES = {"NB01": "NBRHC College Drive", "NB02": "NBRHC King Street", "NB03": "CMHA addiction treatment",
               "NB04": "CMHA reception/support", "NB05": "CMHA Peer Connections", "NB06": "Community Counselling Centre",
               "NB07": "Indigenous Friendship Centre", "NB08": "Northern Pines", "NB09": "Four Elms",
               "NB10": "OATC North Bay", "NB11": "Main Street Clinic", "NB12": "Nurture North",
               "NB13": "trueNorth Marshall Park", "NB14": "AIDS Committee", "NB15": "Health Unit",
               "NB16": "DNSSAB housing navigation", "NB18": "Hands Family Help Network", "NB19": "Suswin Village"}


def _bool(series):
    return series.astype("string").str.casefold().eq("true").fillna(False).astype(bool)


def _pilot_manifest(root, pilot_run_id=None):
    if pilot_run_id is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", pilot_run_id):
        raise ValueError("Invalid pilot run ID")
    candidates = []
    for path in (root / "data/silver/pilots/north_bay").glob("*/*/manifest.json"):
        value = json.loads(path.read_text(encoding="utf-8"))
        if value.get("status") == "provisional" and (pilot_run_id is None or path.parent.name == pilot_run_id):
            candidates.append((value["created_utc"], path, value))
    if not candidates:
        raise FileNotFoundError("No matching completed North Bay pilot; run scripts/build_north_bay_pilot.py first")
    _, path, value = max(candidates, key=lambda c: c[0])
    if path.parent.parent.name != value["source_run_id"]:
        raise ValueError("Pilot source run and directory disagree")
    return path, value


def readiness(programs):
    """Classify by presence of a documented fixed site and coordinate proxy."""
    fixed = programs.facility_id.fillna("").ne("")
    located = _bool(programs.coordinate_available)
    if (located & ~fixed).any():
        raise ValueError("A program without a fixed site cannot have a coordinate proxy")
    return pd.Series(np.select([located, fixed], ["coordinate_proxy", "geocode_pending"], default="no_fixed_site"),
                     index=programs.index)


def _load(root, pilot_run_id):
    path, manifest = _pilot_manifest(root, pilot_run_id)
    folder = path.parent
    programs = pd.read_csv(_product(folder, manifest, "program_inventory.csv"), dtype={"facility_id": str}).copy()
    facilities = pd.read_csv(_product(folder, manifest, "facilities.csv"), dtype={"facility_id": str})
    points = gpd.read_file(_product(folder, manifest, "facility_proxies.gpkg"), layer="facility_proxies")
    if not programs.program_id.is_unique or not facilities.facility_id.is_unique or not points.facility_id.is_unique:
        raise ValueError("Duplicate pilot records")
    core = programs.loc[_bool(programs.included_in_core_inventory)].copy()
    core.facility_id = core.facility_id.fillna("")
    if set(core.primary_subtype) - set(SUBTYPES):
        raise ValueError("Unknown primary subtype; update plotting taxonomy")
    core["domain"] = core.primary_subtype.map(lambda v: SUBTYPES[v][2])
    core["readiness"] = readiness(core)
    sites = facilities.loc[facilities.site_role.ne("context_only")].copy()
    if not set(core.facility_id) - {""} <= set(sites.facility_id):
        raise ValueError("Core program lacks a core site")
    points = points.loc[points.facility_id.isin(sites.facility_id)].to_crs(MAP_CRS)
    if set(points.facility_id) != set(sites.loc[_bool(sites.coordinate_available), "facility_id"]):
        raise ValueError("Geospatial proxies disagree with facility coordinate flags")
    if set(core.loc[core.readiness.eq("coordinate_proxy"), "facility_id"]) != set(points.facility_id):
        raise ValueError("Program coordinates do not reconcile to mapped sites")
    src = manifest["source_run_id"]
    silver_path = root / "data/silver/northern" / src / "manifest.json"
    expected = next(i for i in manifest["inputs"] if Path(i["path"]).name == "manifest.json")
    if fingerprint(silver_path) != {k: expected[k] for k in ("bytes", "sha256")}:
        raise ValueError("Pilot's parent silver manifest has changed")
    silver = _read_manifest(silver_path, src, "silver")
    regions = gpd.read_file(_product(silver_path.parent, silver, "study_regions.gpkg"), layer="csd_regions", where=f"csduid = '{CSD}'").to_crs(MAP_CRS)
    da = gpd.read_file(_product(silver_path.parent, silver, "dissemination_areas.gpkg"), layer="da_regions", where=f"csduid = '{CSD}'").to_crs(MAP_CRS)
    if len(regions) != 1 or regions.geometry.isna().any():
        raise ValueError("North Bay region geometry is missing")
    return path, manifest, silver_path, core, sites, points, regions, da


def _inventory(plt, programs, folder):
    from matplotlib.patches import Patch
    table = pd.crosstab(programs.primary_subtype, programs.readiness).reindex(index=SUBTYPES,
        columns=READINESS_COLORS, fill_value=0)
    table = table.loc[table.sum(axis=1).gt(0)]
    table["total"] = table.sum(axis=1)
    table["domain"] = [SUBTYPES[k][2] for k in table.index]
    table.to_csv(folder / "program_subtype_inventory.csv", index_label="primary_subtype")
    fig, ax = plt.subplots(figsize=(12.5, 9.3))
    fig.subplots_adjust(left=.39, right=.93, top=.855, bottom=.19)
    y = np.arange(len(table))
    left = np.zeros(len(table))
    for key, color in READINESS_COLORS.items():
        ax.barh(y, table[key], left=left, color=color, height=.7)
        left += table[key].to_numpy()
    for j, total in enumerate(table.total):
        ax.text(total+.06, j, str(total), va="center", fontsize=10, fontweight="bold")
    ax.set_yticks(y, [SUBTYPES[k][0] for k in table.index]); ax.invert_yaxis()
    for tick, domain in zip(ax.get_yticklabels(), table.domain):
        tick.set_color(DOMAIN_COLORS[domain])
    ax.set_xlim(0, max(table.total)+.7); ax.set_xticks(range(max(table.total)+1)); ax.set_xlabel("Documented entries (mutually exclusive primary subtypes)")
    ax.set_axisbelow(True); ax.grid(axis="x", alpha=.22); ax.tick_params(axis="y", length=0)
    ax.spines[["top", "right", "left"]].set_visible(False)
    fig.legend(handles=[Patch(color=color, label=READINESS_LABELS[key]) for key,color in READINESS_COLORS.items()],
              loc="lower center", bbox_to_anchor=(.5,.075), ncol=3, frameon=False, fontsize=10)
    _heading(fig, "North Bay | Documented core service inventory", f"{len(programs)} program/access entries · primary subtype and geographic readiness",
             "Provisional evidence scan · Mobile, distributed or unconfirmed sites are not mapped to invented locations. Counts are not capacity.")
    return _save(plt, fig, folder, "01_program_subtype_inventory.png")


def _matrix(plt, programs, sites, folder):
    from matplotlib.patches import Rectangle, Patch
    keys = [k for k in SUBTYPES if k in set(programs.primary_subtype)]
    order = sites.facility_id.tolist()+["NO_FIXED_SITE"]
    matrix = pd.crosstab(programs.facility_id.replace("", "NO_FIXED_SITE"), programs.primary_subtype).reindex(index=order, columns=keys, fill_value=0)
    matrix.to_csv(folder / "facility_subtype_matrix.csv", index_label="facility_id")
    fig, ax = plt.subplots(figsize=(16.5, 10.3))
    fig.subplots_adjust(left=.24, right=.97, top=.86, bottom=.25)
    ax.set_xlim(0,len(keys)); ax.set_ylim(len(order),0); ax.set_aspect("auto")
    pending = set(sites.loc[~_bool(sites.coordinate_available),"facility_id"])
    for i, fid in enumerate(order):
        for j,key in enumerate(keys):
            n = int(matrix.loc[fid,key])
            ax.add_patch(Rectangle((j,i),1,1,facecolor=DOMAIN_COLORS[SUBTYPES[key][2]] if n else "#F0F3F6",edgecolor="white",lw=1.0))
            if n:
                ax.text(j+.5,i+.5,str(n),ha="center",va="center",fontsize=10,color="white",fontweight="bold")
    labels=[f"{fid}  {SHORT_NAMES.get(fid,fid)}" + (" *" if fid in pending else "") if fid!="NO_FIXED_SITE" else "No fixed site documented" for fid in order]
    ax.set_yticks(np.arange(len(order))+.5,labels,fontsize=10)
    ax.set_xticks(np.arange(len(keys))+.5,[SUBTYPES[k][1] for k in keys],rotation=55,ha="right",rotation_mode="anchor",fontsize=10)
    ax.tick_params(length=0); ax.spines[:].set_visible(False)
    ax.axhline(len(order)-1,color=MUTED,lw=1.5)
    fig.legend(handles=[Patch(color=c,label=d) for d,c in DOMAIN_COLORS.items()], loc="lower center",bbox_to_anchor=(.5,.075),ncol=4,frameon=False,fontsize=10)
    _heading(fig, "North Bay | Facility–program co-location matrix", "Cells show documented primary subtype counts at a shared service or access address",
             "* Geocode pending. Blank = no evidence in this pilot, not verified absence. Shared address is not proof of integrated delivery.")
    return _save(plt, fig, folder, "02_facility_program_matrix.png")


def _map(plt, programs, sites, points, regions, da, folder):
    from matplotlib.offsetbox import AnnotationBbox, DrawingArea
    from matplotlib.patches import Wedge, Patch
    from matplotlib import patheffects
    fig, axes = plt.subplots(1,3,figsize=(16.4,8.5),gridspec_kw={"width_ratios":[1,1,0.96]})
    fig.subplots_adjust(left=.045,right=.97,top=.84,bottom=.17,wspace=.14)
    # Explicitly distinguish the downtown cluster from the full municipality.
    central = points.loc[~points.facility_id.isin(["NB01","NB13"])]
    if central.empty:
        central = points
    full = _padded_bounds(regions.total_bounds)
    detail = _padded_bounds(central.total_bounds,min_width=1600)
    counts = programs.groupby(["facility_id","domain"]).size().unstack(fill_value=0).reindex(columns=DOMAIN_COLORS,fill_value=0)
    offsets = {"NB01":(7,8),"NB02":(9,4),"NB03":(-12,12),"NB04":(-12,-10),"NB06":(10,-7),"NB07":(-12,9),
               "NB08":(7,9),"NB10":(12,13),"NB11":(-15,-8),"NB12":(-12,-14),"NB13":(8,-9),"NB14":(12,-2),"NB15":(-12,-9)}
    for i,(ax,bounds,title) in enumerate(zip(axes,(full,detail),("A. North Bay municipality","B. Central service cluster"))):
        ax.set_facecolor(BG)
        regions.plot(ax=ax,color="#E7EDF2",edgecolor="#8194A2",linewidth=.75)
        if len(da): da.boundary.plot(ax=ax,color="#B8C5CF",linewidth=.45)
        visible = 0
        for _,site in points.iterrows():
            fid=site.facility_id; x=site.geometry.x; y=site.geometry.y
            if not (bounds[0]<=x<=bounds[1] and bounds[2]<=y<=bounds[3]): continue
            visible+=1; row=counts.loc[fid]; total=int(row.sum()); radius=4.1*math.sqrt(total)
            symbol=DrawingArea(2*radius+2,2*radius+2,0,0); angle=90.
            for domain,c in DOMAIN_COLORS.items():
                n=int(row[domain]); end=angle+360*n/total
                if n: symbol.add_artist(Wedge((radius+1,radius+1),radius,angle,end,facecolor=c,edgecolor="white",linewidth=.6))
                angle=end
            ax.add_artist(AnnotationBbox(symbol,(x,y),frameon=False,pad=0,zorder=5))
            if i==0 and fid not in {"NB01","NB08","NB13"}: continue
            dx,dy=offsets.get(fid,(7,7))
            label=ax.annotate(fid[2:],(x,y),xytext=(dx,dy),textcoords="offset points",fontsize=9,fontweight="bold",
                              ha="left" if dx>0 else "right",va="center",zorder=6,
                              arrowprops={"arrowstyle":"-","color":"#607585","lw":.65,"shrinkA":2,"shrinkB":4})
            label.set_path_effects([patheffects.withStroke(linewidth=2.3,foreground="white")])
        ax.set_xlim(bounds[:2]);ax.set_ylim(bounds[2:]);ax.set_aspect("equal")
        width=bounds[1]-bounds[0]; scale=max(x for x in (100,250,500,1000,2000,5000,10000) if x<=max(width*.23,100))
        ax.plot([.05,.05+scale/width],[-.035,-.035],transform=ax.transAxes,clip_on=False,color=INK,lw=2)
        ax.text(.05+scale/width/2,-.055,f"{scale/1000:g} km" if scale>=1000 else f"{scale} m",ha="center",va="top",transform=ax.transAxes,fontsize=9)
        ax.set_title(f"{title}\n{visible} site proxies",fontsize=12,fontweight="bold",loc="left")
        ax.set_xticks([]);ax.set_yticks([]);ax.spines[:].set_color("#D7E0E6")
    key=axes[2];key.axis("off");key.set_title("Site key",fontsize=14,fontweight="bold",loc="left")
    mapped=set(points.facility_id); ordered=sites.sort_values("facility_id")
    y=.95
    for heading, block in [("Coordinate proxies",ordered.loc[ordered.facility_id.isin(mapped)]),("Geocode pending — not mapped",ordered.loc[~ordered.facility_id.isin(mapped)])]:
        key.text(0,y,heading,transform=key.transAxes,fontsize=10.5,fontweight="bold",color=INK);y-=.052
        for _,row in block.iterrows():
            fid=row.facility_id;name=SHORT_NAMES.get(fid,row.facility_name)
            key.text(0,y,f"{fid[2:]}  {name}",fontsize=9.2,transform=key.transAxes,color=INK);y-=.039
        y-=.03
    fig.legend(handles=[Patch(facecolor=c,label=d) for d,c in DOMAIN_COLORS.items()],loc="lower center",bbox_to_anchor=(.5,.085),ncol=4,frameon=False,fontsize=10,
               title="Primary program domains · circle area proportional to documented rows")
    _heading(fig,"North Bay | Expanded service locations",f"{len(points)} of {len(sites)} core sites mapped at address or campus proxies · North Bay pilot",
             "Sources: locally curated program evidence and MOHSERLO coordinates; DA outlines for context. No pedestrian entrances or routes verified.")
    return _save(plt,fig,folder,"03_north_bay_service_map.png")


def straight_line_separation(points, origin_id="NB08"):
    """Projected Euclidean separation, NOT road or pedestrian path distance."""
    if points.crs is None or points.crs.to_epsg()!=MAP_CRS:
        raise ValueError("Separation requires Ontario Lambert projected metres")
    origin=points.loc[points.facility_id.eq(origin_id)]
    if len(origin)!=1:
        raise ValueError("Expected exactly one mapped origin proxy")
    others=points.loc[~points.facility_id.eq(origin_id)].copy()
    out=others[["facility_id","facility_name","coordinate_quality"]].copy()
    out["origin_id"]=origin_id
    out["straight_line_distance_m"]=others.geometry.distance(origin.geometry.iloc[0])
    out["distance_method"]="projected_euclidean_proxy_to_proxy_not_walking"
    return out.sort_values("straight_line_distance_m")


def _separation(plt, programs, points, folder):
    from matplotlib.patches import Patch
    distances=straight_line_separation(points)
    distances.to_csv(folder/"northern_pines_straight_line_separation.csv",index=False)
    fig,ax=plt.subplots(figsize=(12,7.2));fig.subplots_adjust(left=.32,right=.92,top=.84,bottom=.18)
    labels=[SHORT_NAMES.get(fid,name) for fid,name in zip(distances.facility_id,distances.facility_name)]
    colors=[]
    for fid in distances.facility_id:
        domains=programs.loc[programs.facility_id.eq(fid),"domain"].unique()
        colors.append(DOMAIN_COLORS[domains[0]] if len(domains)==1 else "#657887")
    d=distances.straight_line_distance_m/1000
    bars=ax.barh(labels,d,color=colors,height=.64);ax.invert_yaxis()
    ax.bar_label(bars,labels=[f"{v:.2f} km" for v in d],padding=5,fontsize=10)
    ax.set_xlim(0,max(d)*1.18);ax.set_xlabel("Straight-line distance between source-coordinate proxies (km)")
    ax.set_axisbelow(True);ax.grid(axis="x",alpha=.22);ax.tick_params(axis="y",length=0)
    ax.spines[["top","right","left"]].set_visible(False)
    used={c for c in colors}
    handles=[Patch(facecolor=c,label=k) for k,c in DOMAIN_COLORS.items() if c in used]
    if "#657887" in used: handles.append(Patch(facecolor="#657887",label="Multiple domains"))
    ax.legend(handles=handles,loc="upper center",bbox_to_anchor=(.5,-.13),ncol=3,frameon=False,fontsize=9)
    _heading(fig,"Northern Pines | Physical separation from other core sites",f"{len(distances)} other geocoded service/access proxies · Four Elms and other ungeocoded sites omitted",
             "Reconnaissance only — Euclidean separation is not walking distance, route feasibility, eligibility or guaranteed service access.")
    return _save(plt,fig,folder,"04_northern_pines_straight_line_separation.png")


def build_pilot_plots(root: Path,pilot_run_id: str | None=None) -> dict:
    try:
        import matplotlib
    except ImportError as exc:
        raise RuntimeError("Plotting requires the plots extra: uv sync --extra plots --extra dev") from exc
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _setup(plt)
    pilot,manifest,silver,core,sites,points,regions,da=_load(root,pilot_run_id)
    pilot_id=pilot.parent.name;plot_id=new_run_id()
    base=root/"data/gold/plots/north_bay";folder=base/pilot_id/plot_id
    folder.mkdir(parents=True,exist_ok=False)
    products=[_inventory(plt,core,folder),_matrix(plt,core,sites,folder),_map(plt,core,sites,points,regions,da,folder),_separation(plt,core,points,folder)]
    products.extend({"file":p.name,"format":"CSV",**fingerprint(p)} for p in sorted(folder.glob("*.csv")))
    result={"status":"complete_provisional","scope":"north_bay_pilot","source_run_id":manifest["source_run_id"],
            "pilot_run_id":pilot_id,"plot_run_id":plot_id,"created_utc":utc_now(),"directory":str(folder),
            "inputs":[{"manifest":str(p.relative_to(root)),"sha256":sha256_file(p)} for p in (pilot,silver)],
            "metrics":manifest["metrics"],"products":products,
            "limitations":"Program evidence is provisional; no verified walking entrances or pedestrian network. Separations are Euclidean only. Blank matrix cells are not confirmed absence."}
    write_json(folder/"manifest.json",result)
    write_json(base/"latest.json",{"plot_run_id":plot_id,"pilot_run_id":pilot_id,"directory":str(folder.relative_to(root)),"manifest":str((folder/"manifest.json").relative_to(root))})
    return result
