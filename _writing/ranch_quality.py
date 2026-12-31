"""Elkhorn reader and reproduction pilot; nothing is staged by this command."""
import csv
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

import geopandas as gpd
import shapely
from pyproj import Transformer

import edition
import mapedition_v1 as ed
import quality_v1 as q

KEY = edition.RANCH
sys.path.insert(0, str(Path(__file__).parent/"maps"/KEY))
import land

QUESTIONS = """Find Tracts 1 through 8 on the exhibit and the interactive map.
What did the government buy? What do the mineral records show under Tracts 4 and 5?
Can those records establish the current mineral owner?
Which acres come from the purchase records and which are measured on the map?
What information is absent from the wall map, and where is it available?"""

ANSWERS = """The national forest surface was acquired in two purchases. Deed reservations are not a current title opinion.
Tract 4 spans both kinds of reservation; part of Tract 5 has no mineral record in this layer.
The wall labels are measured, rounded areas. Mineral detail is in the interactive view and the tract schedule.
Record acres apply to purchases, not individual tracts."""
# Fixed reader key, independent of the renderer, from the two land status cases.
TOTALS = ("1,910.4 acres by GIS, 1,915.72 acres of record",
          "3,217.9 acres by GIS, 3,233.98 acres of record",
          "5,128.3 acres by GIS, 5,149.70 acres of record")
TO_LL = Transformer.from_crs(26913,4326,always_xy=True)


def prepare(inputs, proof):
    folder = inputs/"data/Elkhorn Ranchlands"
    db = folder/"Elkhorn Ranchlands.gpkg"
    raw = inputs/"evidence/forest.gpkg"
    base = {k:gpd.read_file(db,layer=k) for k in ("ranchlands","minerals","tracts")}
    if not raw.exists():
        proof.flags.append("Original Forest Service extract unavailable. Prepared inputs only.")
        return base["tracts"],base["minerals"],False
    def read(layer):
        frame = gpd.read_file(raw,layer=layer).to_crs(land.CRS)
        return frame[frame.intersects(shapely.box(600000,5220000,620000,5240000))].copy()
    phases, tracts, extent = land.purchases(read)
    minerals = land.rights_below(read,extent)
    ed.require(len(tracts)==8 and list(base["tracts"].tract)==list(range(1,9)),"Tract identity")
    tracts["label"] = tracts.tract.astype(str)
    tracts["title"] = [f"Tract {t}, {p}" for t,p in zip(tracts.tract,tracts.phase)]
    tracts["acres_text"] = [f"{a:,.1f} acres by GIS" for a in tracts.gis_acres]
    tracts["surface"] = [f"United States, National Forest System (purchased {y})" for y in tracts.year]
    tracts["minerals"] = [land.mineral_text(g,minerals) for g in tracts.geometry]
    tracts["record"] = ["Forest Service land status case "+c for c in tracts.case_id]
    tracts["source"] = land.EDW+"EDW_SurfaceOwnership_01/MapServer/0"
    for column in ("legal","burdens"):
        tracts[column] = base["tracts"][column]
    rebuilt = {"ranchlands":phases,"tracts":tracts,"minerals":minerals}
    with sqlite3.connect(db) as conn:
        descriptions = dict(conn.execute("select table_name,description from gpkg_contents"))
    for name, frame in rebuilt.items():
        old = base[name]
        frame = frame[old.columns].reset_index(drop=True)
        a,b = old.drop(columns="geometry"),frame.drop(columns="geometry")
        proof.check(name+" records",a.to_dict("records")==b.to_dict("records"))
        proof.check(name+" geometry",old.crs==frame.crs and len(old)==len(frame) and
                    all(x.equals(y) for x,y in zip(old.geometry,frame.geometry)))
        frame.to_file(db,layer=name,driver="GPKG",engine="pyogrio",promote_to_multi=bool(old.geom_type.str.startswith("Multi").all()))
    with sqlite3.connect(db) as conn:
        for name in rebuilt:
            conn.execute("update gpkg_contents set description=? where table_name=?",(descriptions[name],name))
        ed.require(conn.execute("pragma integrity_check").fetchone()==("ok",),"Invalid rebuilt package")
    path = folder/"Tract Schedule.csv"
    with path.open(newline="") as stream:
        old = list(csv.reader(stream))
    land.schedule(folder,tracts,phases)
    with path.open(newline="") as stream:
        proof.check("Schedule rows, fields, and acreage",old==list(csv.reader(stream)))
    return tracts,minerals,True


def check_totals(proof,text):
    for total in TOTALS:
        proof.check("Schedule: "+total, total in q.compact(text))


def paper(inputs, out, proof, tracts):
    config = ed.read(inputs/"code/_writing/maps"/KEY/"settings.json")
    disabled = {x["key"] for x in config["settings"] if x["value"] is False}
    proof.check("Wall mineral layers off",all("layer.minerals-"+k in disabled
                                            for k in ("reserved","coal","federal","none")))
    wall = q.compact(proof.paper(next((out/KEY).glob("*.pdf")),"1:24,000",(6,.18,4.5)))
    exhibit = proof.paper(next((out/"elkhorn-tract-exhibit").glob("*.pdf")),"Letter exhibit",(6,.2,4.5))
    check_totals(proof,exhibit)
    for t in tracts.itertuples():
        proof.check(f"Wall label {t.tract}", f"{t.phase}, {t.year}, {t.gis_acres:,.0f} acres" in wall)
        proof.check(f"Schedule row {t.tract}",any(
            q.compact(line).startswith(f"{t.tract} {t.phase}, {t.year} ")
            and f"{t.gis_acres:,.1f}" in line and "United States" in line for line in exhibit.splitlines()))
    proof.check("Schedule mineral qualifications", all(x in q.compact(exhibit) for x in
                ("no mineral record in the layer","not who holds the minerals today","unstated share of")))
    for number, words in ((4,("1,305.0 ac by GIS","1,111.6 ac by GIS","unstated share of")),
                          (5,("439.7 ac by GIS","40.1 ac by GIS: no mineral record"))):
        lines = [q.compact(s) for s in exhibit.splitlines()]
        start = next((i for i,s in enumerate(lines) if s.startswith(f"{number} Phase II,")),None)
        finish = next((i for i,s in enumerate(lines) if s.startswith(f"{number+1} Phase II,")),None)
        proof.check(f"Mineral records for tract {number}", start is not None and finish is not None
                    and all(s in " ".join(lines[start:finish]) for s in words))


def point(geom):
    p = geom.representative_point()
    return list(TO_LL.transform(p.x,p.y))


def interactive(inputs,out,proof,work,tracts,minerals):
    root = work/"proof"
    shutil.copytree(inputs/"code/maps",root/"maps")
    shutil.copytree(inputs/"code/fonts",root/"fonts")
    shutil.copytree(inputs/"code/writing",root/"writing")
    shutil.copytree(out/"web",root/"maps"/KEY)
    for name in ("mark.svg","mark-paper.svg"):
        shutil.copyfile(inputs/"code"/name,root/name)
    js = root/"maps/map.js"
    js.write_text(js.read_text().replace("const map = new maplibregl.Map({",
                                       "const map = window.proofMap = new maplibregl.Map({fadeDuration:0,"))
    def visit(tab,device):
        for view in ("surface","minerals"):
            tab.locator(f'.map-presets.live button[data-view="{view}"]').click()
            if view=="surface":
                opening = tab.evaluate("()=>[proofMap.getCenter().toArray(),proofMap.getZoom()]")
            else:
                tab.evaluate("p=>{proofMap.jumpTo({center:p[0],zoom:p[1]})}",opening)
            q.ready(tab)
            key = device+" "+view
            proof.screen(tab,key,"ranchlands",".map-label:not(.off,.far),.map-legend",(11,1,4.5))
            present = tab.evaluate("""()=>[...new Set(proofMap.queryRenderedFeatures({layers:['tracts']})
                                                  .map(f=>Number(f.properties.tract)))]""")
            missing = sorted(set(range(1,9))-set(present))
            if missing:
                proof.flags.append(f"{key}: not rendered at overview {missing}")
            if view=="surface":
                for t in tracts.itertuples():
                    proof.selection(tab,point(t.geometry),f"{key} tract {t.tract}",
                                    [t.title,t.acres_text,t.surface,t.minerals],True)
            else:
                for i,m in enumerate(minerals.itertuples(),1):
                    proof.selection(tab,point(m.geometry),f"{key} mineral {i}",
                                    ["Minerals of record",m.status,m.acres_text,m.case_id],True)
    q.screens(proof,root,f"maps/{KEY}/index.html",visit)


def main(folder,dest,mode):
    rec = ed.checked(folder)
    proof = q.Proof(dest)
    sources = ["Forest Service EDW surface ownership and mineral rights, 2026-11-22 local extract. Original service response not retained. Rights not independently confirmed; local checks only.",
               "Preparation and reconstruction share land.py. Fixed purchase totals and selected mineral answers are independent checks, not independent geographic validation.",
               "Selections use zoom 14 after centering. Opening views test feature visibility, not the ability to tap a small tract at that scale.",
               "Reproject to NAD83 UTM 13N in meters. Split purchases by part, largest first. Divide square meters by 4,046.8564224; round tracts to tenths before summing. Preserve official acres separately.",
               "Clip mineral records to purchases; omit pieces ≤100 square meters, mark uncovered areas over 5 acres, list overlaps of at least one acre.",
               "Prepared only: section descriptions, encumbrances, other layers and raster backgrounds. See edition.json inputs for fingerprints and outputs/sources.json for citations."]
    replay = "No full drawing from reconstructed land records in this run."
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp)
        inputs, out = work/"inputs", folder/"outputs"
        ed.capture(ed.files(folder/"inputs"),inputs)
        tracts,minerals,available = prepare(inputs, proof)
        match = not proof.issues
        paper(inputs,out,proof,tracts)
        interactive(inputs,out,proof,work,tracts,minerals)
        if mode=="rebuild" and available and match:
            ed.require(rec["environment"]==edition.environment(),"Recorded software required")
            replay = q.redraw(lambda: edition.render(inputs,work/"outputs",KEY,rec["date"]),
                              out,work,proof,"Matched Forest Service extract through final outputs, with prepared context. Not a replay of all original downloads.")
    answers = ANSWERS+"\n\n"+"\n".join("- "+s for s in TOTALS)
    answers += "\n\n"+"\n".join(f"- {t.title}: {t.acres_text}. {t.minerals}." for t in tracts.itertuples())
    proof.save(folder,QUESTIONS,answers,sources,replay)


if __name__=="__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
