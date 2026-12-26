"""Municipal North Bay service map using set-valued, equal-sector site bubbles."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .north_bay_plots import SHORT_NAMES
from .plots import INK, MUTED, _heading, _save

DOMAIN_CODES = ("A", "M", "H")
DOMAIN_LABELS = {"A": "Addiction", "M": "Mental health", "H": "Homelessness / housing"}
DOMAIN_COLORS = {"A": "#D18B37", "M": "#4776A8", "H": "#4E9069", "unknown": "#A4AFB8"}
WALK_COLOR = "#77999C"
HIGHWAY_COLOR = "#A44E51"
BRIDGE_COLOR = "#6C4B91"
NONPUBLIC = "not_public_endpoint"


def service_domain_sets(audit: pd.DataFrame, membership: pd.DataFrame):
    """Join reviewed program membership and derive the union at candidate access sites."""
    if not audit.program_id.is_unique or not membership.program_id.is_unique:
        raise ValueError("Duplicate program IDs in domain mapping")
    if set(audit.program_id) != set(membership.program_id):
        raise ValueError("Domain registry does not reconcile to core program inventory")
    data = audit.merge(membership, on="program_id", validate="one_to_one")
    def parse(value):
        if pd.isna(value) or not value:
            return ()
        tokens = value.split("|")
        if len(tokens) != len(set(tokens)) or not set(tokens).issubset(DOMAIN_CODES):
            raise ValueError(f"Invalid domain membership: {value}")
        return tuple(code for code in DOMAIN_CODES if code in tokens)
    data["_codes"] = data.domain_membership.map(parse)
    if data.rationale.fillna("").str.strip().eq("").any():
        raise ValueError("Every domain classification needs a rationale")
    data["domain_membership"] = data._codes.map("|".join)
    data["membership_status"] = data._codes.map(lambda x: "documented" if x else "undetermined")
    for code in DOMAIN_CODES:
        data[f"has_{code}"] = data._codes.map(lambda v: code in v)
    candidate = data.loc[data.endpoint_class.ne(NONPUBLIC) & data.facility_id.fillna("").ne("")]
    rows = []
    for fid, group in candidate.groupby("facility_id", sort=True):
        codes = tuple(c for c in DOMAIN_CODES if group[f"has_{c}"].any())
        unknown = int(group.membership_status.eq("undetermined").sum())
        rows.append({"facility_id": fid, "site_name":SHORT_NAMES.get(fid,fid),
                     "domain_set":"|".join(codes),
                     "domain_labels":" | ".join(DOMAIN_LABELS[c] for c in codes),
                     "membership_status":"undetermined" if not codes else "partial" if unknown else "documented",
                     "domain_count":len(codes), "candidate_program_entries":len(group),
                     "unclassified_program_entries":unknown,
                     "candidate_program_ids":"|".join(group.program_id),
                     **{f"has_{c}":c in codes for c in DOMAIN_CODES}})
    return data.drop(columns="_codes"), pd.DataFrame(rows)


def bubble(ax, xy, codes, size=15, offset=(0, 0), coords="data", zorder=8):
    """Fixed-size equal-area wedges; membership, not intensity or capacity."""
    from matplotlib.offsetbox import AnnotationBbox, DrawingArea
    from matplotlib.patches import Wedge, Circle

    codes = tuple(codes) or ("unknown",)
    box = DrawingArea(size+2, size+2, clip=False)
    center = (size/2+1, size/2+1)
    for j,code in enumerate(codes):
        start = 90+j*360/len(codes)
        end = 90+(j+1)*360/len(codes)
        box.add_artist(Wedge(center,size/2,start,end,facecolor=DOMAIN_COLORS[code],
                             edgecolor="white",linewidth=.7))
    box.add_artist(Circle(center,size/2,facecolor="none",edgecolor="white",linewidth=1.1))
    a = AnnotationBbox(box,xy,xybox=offset,xycoords=coords,boxcoords="offset points",
                       frameon=False,pad=0,zorder=zorder,
                       arrowprops={"arrowstyle":"-","color":MUTED,"lw":.6} if offset!=(0,0) else None)
    ax.add_artist(a)


def repel_bubbles(centers, spacing, bounds):
    """Nudge overlapping display positions; the data coordinates stay unchanged."""
    xy=np.asarray(centers,dtype=float).copy()
    for _ in range(100):
        worst=0.
        for a in range(len(xy)):
            for b in range(a):
                delta=xy[a]-xy[b]; d=np.linalg.norm(delta)
                if d>=spacing-.05:continue
                worst=max(worst,spacing-d)
                direction=delta/d if d>1e-9 else np.array([1.,0.])
                shift=direction*(spacing-d)/2
                xy[a]+=shift;xy[b]-=shift
        xy=np.clip(xy,bounds[:2],bounds[2:])
        if worst<.05:break
    return xy


def place_number(center, centers, size, preferred, occupied, bounds):
    """Select a nearby label location clear of other bubbles and labels."""
    directions=np.array([(1,1),(-1,1),(1,-1),(-1,-1),(1,0),(-1,0),(0,1),(0,-1)],dtype=float)
    preferred=np.asarray(preferred,dtype=float)
    directions=directions[np.argsort(-(directions @ preferred)/np.linalg.norm(directions,axis=1))]
    radius=size/2
    for extra in (3,6,10,15,22,30):
        for dx,dy in directions:
            x,y=center+np.array([dx,dy])*(radius+extra)
            ha="left" if dx>0 else "right" if dx<0 else "center"
            va="bottom" if dy>0 else "top" if dy<0 else "center"
            w,h=14.,11.
            l=x if ha=="left" else x-w if ha=="right" else x-w/2
            bot=y if va=="bottom" else y-h if va=="top" else y-h/2
            rect=np.array([l,bot,l+w,bot+h])
            if np.any(rect[:2]<bounds[:2]) or np.any(rect[2:]>bounds[2:]):continue
            nearest=np.clip(centers,rect[:2],rect[2:])
            if np.any(np.linalg.norm(nearest-centers,axis=1)<radius+1):continue
            if any(rect[0]<r[2]+2 and rect[2]>r[0]-2 and rect[1]<r[3]+2 and rect[3]>r[1]-2 for r in occupied):continue
            occupied.append(rect)
            return (x-center[0],y-center[1]),ha,va
    return (radius+3,radius+3),"left","bottom"


def render_candidate_map(plt, folder, endpoint, site_sets, mixed_edges, corridors, road_nodes, local_rules):
    from matplotlib import patheffects
    from matplotlib.lines import Line2D

    display_sites = endpoint.merge(site_sets,on="facility_id",validate="one_to_one")
    if len(display_sites)!=len(endpoint):
        raise ValueError("Candidate map sites do not reconcile with domain membership")
    fig, (overview, central, key) = plt.subplots(
        1, 3, figsize=(19, 9.1), gridspec_kw={"width_ratios":[1,1.18,.85]})
    fig.subplots_adjust(left=.045,right=.975,top=.83,bottom=.13,wspace=.10)
    excluded=corridors.loc[corridors.corridor_class.isin({"excluded_highway_11_17","beyond_premier"})]
    bridge=corridors.loc[corridors.corridor_class.eq("chippewa_pedestrian_bridge")]
    # Label the dense downtown cluster only on the inset. Two near-overlapping
    # bubbles are nudged for reading, with leader lines to their actual proxies.
    central_offsets={"NB03":(-14,12),"NB04":(-13,-15),"NB05":(12,17),
                     "NB06":(10,-13),"NB07":(-11,9),"NB08":(-11,14),
                     "NB09":(-11,14),"NB10":(11,10),"NB11":(-12,11),
                     "NB12":(-10,-13),"NB14":(14,-5),"NB15":(-14,-8),
                     "NB16":(10,-10),"NB18":(-12,-11)}
    # Show the membership bubbles in both panels, but leave the full numbering
    # to the central inset except for the geographically outlying landmarks.
    for i,ax in enumerate((overview,central)):
        excluded.plot(ax=ax,color=HIGHWAY_COLOR,linestyle="--",linewidth=1.2,zorder=1)
        mixed_edges.plot(ax=ax,color=WALK_COLOR,linewidth=.65,zorder=2)
        bridge.plot(ax=ax,color=BRIDGE_COLOR,linewidth=3,zorder=4)
        display=display_sites if i==0 else display_sites.loc[~display_sites.facility_id.isin({"NB01","NB13"})]
        bx=display.total_bounds; padding=520 if i==0 else 300
        if i==0:
            pts=[road_nodes[local_rules["premier_lakeshore_node_id"]],
                 *(road_nodes[n] for n in local_rules["mckeown_airport_node_ids"])]
            bx=np.array([min(bx[0],*(p[0] for p in pts)),min(bx[1],*(p[1] for p in pts)),
                         max(bx[2],*(p[0] for p in pts)),max(bx[3],*(p[1] for p in pts))])
            for name,p,dy in (("Premier / Lakeshore",pts[0],-16),("McKeown / Airport",pts[1],12)):
                ax.scatter(*p,s=17,color="#43515E",zorder=5)
                a=ax.annotate(name,p,xytext=(-7,dy) if dy<0 else (7,dy),textcoords="offset points",
                              fontsize=8,zorder=9,ha="right" if dy<0 else "left",
                              arrowprops={"arrowstyle":"-","color":MUTED,"lw":.5})
                a.set_path_effects([patheffects.withStroke(linewidth=2,foreground="white")])
        else:
            bb=bridge.total_bounds
            bx=np.array([min(bx[0],bb[0]),min(bx[1],bb[1]),max(bx[2],bb[2]),max(bx[3],bb[3])])
            b=bridge.geometry.iloc[0].interpolate(.5,normalized=True)
            a=ax.annotate("Pedestrian bridge",(b.x,b.y),xytext=(-12,14),
                          textcoords="offset points",ha="right",fontsize=9,color=BRIDGE_COLOR,zorder=9,
                          arrowprops={"arrowstyle":"-","color":BRIDGE_COLOR,"lw":.8})
            a.set_path_effects([patheffects.withStroke(linewidth=2,foreground="white")])
        ax.set_xlim(bx[0]-padding,bx[2]+padding);ax.set_ylim(bx[1]-padding,bx[3]+padding)
        ax.set_aspect("equal");ax.set_axis_off()
        ax.set_title("Urban extent" if i==0 else "Central service cluster",loc="left",fontsize=13,fontweight="bold")
        ax.apply_aspect()
        # Work in display points rather than metres: preserve constant bubble
        # size at either map scale and avoid collisions among nearby addresses.
        factor=72/fig.dpi; size=10 if i==0 else 14
        points=np.array([(r.geometry.x,r.geometry.y) for r in display.itertuples()])
        original=ax.transData.transform(points)*factor
        extent=ax.get_window_extent().extents * factor
        bounds=extent+np.array([size/2,size/2,-size/2,-size/2])
        centers=repel_bubbles(original,size+2,bounds)
        occupied=[]
        for j,(_,r) in enumerate(display.iterrows()):
            fid=r.facility_id; xy=(r.geometry.x,r.geometry.y)
            codes=tuple(r.domain_set.split("|")) if r.domain_set else ()
            bo=tuple(np.round(centers[j]-original[j],2))
            bubble(ax,xy,codes,size=size,offset=bo)
            if i==0 and fid not in {"NB01","NB08","NB09","NB13"}:continue
            dx,dy=central_offsets.get(fid,(10,10)) if i==1 else (10,9)
            name=fid[2:]
            if fid in {"NB08","NB09"} and i==0:dx,dy=-10,10
            offset,ha,va=place_number(centers[j],centers,size,(dx,dy),occupied,extent)
            center_xy=ax.transData.inverted().transform(centers[j]/factor)
            a=ax.annotate(name,center_xy,xytext=offset,textcoords="offset points",
                          fontsize=9.5,fontweight="bold",zorder=10,ha=ha,va=va,
                          arrowprops={"arrowstyle":"-","color":MUTED,"lw":.6,"shrinkB":size/2+1,"shrinkA":1})
            a.set_path_effects([patheffects.withStroke(linewidth=2.4,foreground="white")])
        x0,x1=ax.get_xlim();y0,y1=ax.get_ylim(); length=1000 if i==0 else 500
        x=x0+.05*(x1-x0);y=y0+.04*(y1-y0)
        ax.plot([x,x+length],[y,y],color=INK,lw=2,zorder=8)
        ax.text(x+length/2,y+.012*(y1-y0),f"{length/1000:g} km",fontsize=8,ha="center",color=INK,
                path_effects=[patheffects.withStroke(linewidth=2,foreground="white")],zorder=8)

    key.set_axis_off(); key.set_xlim(0,1);key.set_ylim(0,1)
    key.text(0,1.0,"Service domains",fontsize=13,fontweight="bold",va="top")
    for j,code in enumerate((*DOMAIN_CODES,"unknown")):
        y=.947-j*.041
        bubble(key,(.035,y),(code,),size=12,coords="axes fraction")
        key.text(.10,y,DOMAIN_LABELS.get(code,"Domain not established"),fontsize=10,va="center")
    key.text(0,.773,"Equal sectors = domains present",fontsize=9,color=MUTED)
    key.text(0,.705,f"Site key  |  {len(site_sets)} candidate sites",fontsize=13,fontweight="bold",va="bottom")
    key.plot([0,1],[.692,.692],lw=.7,color="#CED5D9")
    for j,record in enumerate(site_sets.sort_values("facility_id").itertuples(index=False)):
        y=.669-j*.0377
        codes=tuple(record.domain_set.split("|")) if record.domain_set else ()
        bubble(key,(.035,y),codes,size=12,coords="axes fraction")
        key.text(.09,y,record.facility_id[2:],fontsize=10,fontweight="bold",va="center")
        key.text(.18,y,record.site_name,fontsize=9.6,va="center")
    handles=[Line2D([0],[0],color=WALK_COLOR,lw=2,label="Assumed pedestrian link"),
             Line2D([0],[0],color=HIGHWAY_COLOR,lw=2,ls="--",label="Excluded highway corridor"),
             Line2D([0],[0],color=BRIDGE_COLOR,lw=3,label="Pedestrian bridge")]
    fig.legend(handles=handles,loc="lower center",bbox_to_anchor=(.42,.072),ncol=3,frameon=False,fontsize=10)
    _heading(fig,"North Bay | Core service access network",
             "Service sites grouped by documented addiction, mental health and homelessness functions; ordinary streets assumed traversable.",
             "© OpenStreetMap contributors (ODbL). Bubbles show domain membership, not program counts or capacity. Access-point proxies; not walking guidance. Local-only.")
    _save(plt,fig,folder,"03_assumed_pedestrian_street_network.png")
