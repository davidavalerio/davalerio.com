"""Local map editions. No deployment, downloads (except initial regional terrain), or changes in Drive."""
import argparse
import datetime as dt
import re
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

import geopandas as gpd
import pyogrio
import rasterio
import shapely
import mapedition_v1 as ed

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE/"maps"))
from drive import gis

RANCH = "elkhorn-ranchlands"
BASIN = "basin-exploded"
PROJECTS = {RANCH: ("Elkhorn Ranchlands", 26913), "nd-geology": ("North Dakota Geology",32614),
            "nd-data-centers": ("North Dakota Data Centers",32614), "blacktail-creek-spill": ("Blacktail Creek Spill",32613),
            "byzantine-parishes": ("Byzantine Catholic Parishes",4326), BASIN: ("Basin Exploded",None)}
REGION = {RANCH: ((-104.08,46.86,-103.01,47.58),26913,57),
          "nd-geology": ((-106.9,44.3,-93.7,50.6),32614,600),
          "blacktail-creek-spill": ((-104.2,47.85,-103.0,48.8),32613,57)}
HOME = Path(os.environ.get("MAP_EDITION_HOME", Path.home()/".local/share/maps/editions")).resolve()


def printed(key):
    if key == RANCH:
        return [key, "elkhorn-tract-exhibit", "elkhorn-gravel-exhibit"]
    return [] if key == "blacktail-creek-spill" else [key]


def regional(key, home):
    """Freeze the existing tile builder’s undated surrounding ground once, never fetch on replay."""
    from maptiles import coarse
    target = home/"regional"
    args = REGION[key]
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            p = Path(tmp)
            tiff = coarse(*args, tmp, "surround")
            capture = p/"input"
            capture.mkdir()
            shutil.copyfile(tiff, capture/"ground.tif")
            ed.write(capture/"source.json", {"source":"USGS 3DEP ImageServer, surrounding relief only",
                     "query":args, "retrieved":dt.date.today().isoformat()})
            capture.rename(target)
    return target


def package(key):
    # The geology project retains its original source package beside the checked map copy.
    return "North Dakota Geology Map.gpkg" if key == "nd-geology" else PROJECTS[key][0]+".gpkg"


def sources(key, home):
    project = Path(gis(PROJECTS[key][0]))
    paths = {}
    for file in ("mark.svg","mark-paper.svg","writing/style.css","maps/map.css","maps/map.js","maps/model.js",
                 "_writing/edition.py","_writing/mapedition_v1.py","_writing/build.py","_writing/favicon.txt",
                 "_writing/stills.mjs","_writing/serve.mjs","_writing/maps/drive.py","_writing/maps/maptiles.py",
                 "_writing/print/uv.lock","_writing/print/pyproject.toml",f"_writing/maps/{key}.yaml"):
        paths["code/"+file] = ROOT/file
    for pattern in ("fonts/*", "maps/lib/**/*", "_writing/print/*.py", "_writing/print/fonts/*"):
        for p in ROOT.glob(pattern):
            if p.is_file() and p.suffix in (".woff2",".js",".mjs",".css",".py",".ttf",".md"):
                paths["code/"+str(p.relative_to(ROOT))] = p
    for name in {key,*printed(key)}:
        for file in ("map.py","settings.json","tiles.py"):
            p = HERE/"maps"/name/file
            if p.exists():
                paths["code/"+str(p.relative_to(ROOT))] = p
    for pattern in ("*.gpkg","*.tif","*.csv","Control.json","Sources.json","Imagery/* NAIP.tif",
                    "Web/*.bin","Web/*.jpg","Web/model.json","Render/*.json","Render/final.png","Render/final.png.citation.txt"):
        for p in project.glob(pattern):
            if p.suffix == ".gpkg":
                if key == "nd-geology" and p.name != package(key):
                    continue
                ed.require(not any(Path(str(p)+s).exists() for s in ("-wal","-shm","-journal")), "Open database: "+p.name)
            paths[f"data/{project.name}/"+str(p.relative_to(project))] = p
    if key == RANCH:
        for name in ("quality_v1.py", "ranch_quality.py", f"maps/{RANCH}/land.py"):
            paths["code/_writing/"+name] = HERE/name
        land = Path(gis("Western North Dakota Land Status","Forest Service Dakota Prairie Grasslands.gpkg"))
        if land.is_file() and not any(Path(str(land)+s).exists() for s in ("-wal","-shm","-journal")):
            paths["evidence/forest.gpkg"] = land
    if key in REGION:
        region = home/"regional"
        for name in ("ground.tif", "source.json"):
            paths["regional/"+name] = region/name
    ed.require(any(k.startswith("data/") for k in paths), "No project inputs")
    return paths


def environment():
    env = ed.environment(["pdftotext","-v"], ["node","-v"], ["tippecanoe","--version"], ["pandoc","--version"])
    env["chrome"] = ed.fingerprint(Path("/Applications/Google Chrome.app/Contents/Info.plist"))
    env["playwright-core"] = ed.read(Path.home()/".local/share/site-stills/node_modules/playwright-core/package.json")["version"]
    return env


def inspect(project, key, out):
    records, citations, extents = {}, {}, []
    if key != BASIN:
        path = project/package(key)
        with sqlite3.connect(path.as_uri()+"?immutable=1",uri=True) as conn:
            ed.require(conn.execute("pragma integrity_check").fetchall() == [("ok",)], "Damaged GeoPackage")
            citations.update(conn.execute("select table_name,description from gpkg_contents"))
        for layer, kind in pyogrio.list_layers(path):
            if not kind:
                continue
            ed.require((citations.get(layer) or "").strip(), "Uncited: "+layer)
            df = gpd.read_file(path, layer=layer, engine="pyogrio", fid_as_index=True, IMMUTABLE="YES", NOLOCK="YES")
            ed.geometry_check(df, layer, PROJECTS[key][1])
            if key == RANCH and layer == "tracts":
                ed.require(len(df)==8 and df.tract.is_unique, "Expected eight unique acquisition tracts")
                ranch = gpd.read_file(path,layer="ranchlands").geometry.union_all()
                ed.require(df.geometry.representative_point().within(ranch).all(), "Tract outside acquisitions")
            id_col = next((n for n in ("globalid","tract","file_no","case_id","id","code","name")
                           if n in df and df[n].is_unique and df[n].notna().all()), None)
            if len(df):
                import json
                degrees = df.to_crs(4326)
                extents.append(shapely.box(*degrees.total_bounds))
                features = json.loads(degrees.to_json(default=str))["features"]
                for f in features:
                    props = f["properties"]
                    fid = props[id_col] if id_col else f["id"]
                    ed.feature(records, f"{layer}/{fid}", shapely.geometry.shape(f["geometry"]), props)
        for tif in project.rglob("*.tif"):
            with rasterio.open(tif) as image:
                ed.require(image.crs and image.width and image.height, f"Missing raster grid {tif.name}")
                from rasterio.warp import transform_bounds
                box = shapely.box(*transform_bounds(image.crs, "EPSG:4326", *image.bounds))
                ed.require(any(box.intersects(extent) for extent in extents), f"Raster outside all layers: {tif.name}")
                valid = float((image.dataset_mask(out_shape=(256,256)) > 0).mean())
                ed.require(valid >= .01, f"Empty or nearly blank raster: {tif.name}")
                citations[tif.name] = {"crs":str(image.crs),"valid_sample":valid,
                    "description":image.tags().get("TIFFTAG_IMAGEDESCRIPTION","unknown")}
    else:
        ed.require(any((project/"Web").glob("*.bin")), "Basin model missing")
        citations["Basin"] = (project/"Render/final.png.citation.txt").read_text()
    if (project/"Control.json").exists():
        ed.control(records, ed.read(project/"Control.json"))
    ed.write(out/"features.json",records)
    ed.write(out/"sources.json", {"citations":citations,"control":(project/"Control.json").exists(),
             "rights_and_dates":ed.read(project/"Sources.json") if (project/"Sources.json").exists()
             else "Only as cited; other rights and retrieval dates unknown. No redistribution of inputs."})


def dependencies(key, hashes, day, inputs=None):
    """Every input is assigned to jobs. Unclassified runtime changes invalidate everything."""
    common, data, tiles, web, engine = {}, {}, {}, {}, {}
    per = {n:{} for n in printed(key)}
    for path, digest in hashes.items():
        name = Path(path).parent.name
        if path.startswith("data/"):
            group = data
        elif path.startswith("regional/") or path.endswith(("tiles.py","maptiles.py")):
            group = tiles
        elif name in per and Path(path).name in ("map.py","settings.json"):
            group = per[name]
        elif path.startswith("code/_writing/print/") and not path.endswith(("uv.lock","pyproject.toml")):
            group = engine
        elif path.endswith((".js",".mjs","favicon.txt","_writing/build.py",".woff2")):
            group = web
        else:
            group = common
        group[path] = digest
    jobs = {"tiles":common|tiles|data, "views":common|tiles|web|data}
    # Design affects print and web, but never changes the tile payload.
    for p in list(jobs["tiles"]):
        if p.endswith((".yaml",".css",".svg")):
            del jobs["tiles"][p]
    for name in per:
        jobs[name] = common|data|engine|per[name]|{"print_date":day}
    if key == RANCH and inputs:
        # A changed mineral record has no effect on print when all mineral layers are off.
        # Hash actual rows, schema and credits of all other tables, not SQLite page layout.
        import hashlib
        src = next((inputs/"data").glob("*/*.gpkg"))
        mask = hashlib.sha256()
        with sqlite3.connect(src.as_uri()+"?immutable=1", uri=True) as db:
            for table, definition in db.execute("select name,sql from sqlite_master where type='table' order by name"):
                if table.startswith("rtree_") or table in ("minerals","sqlite_sequence","gpkg_ogr_contents"):
                    continue
                mask.update(repr((table,definition)).encode())
                query = 'SELECT * FROM "' + table.replace('"','""') + '"'
                for row in db.execute(query):
                    if table == "gpkg_contents" and row[0] == "minerals":
                        continue
                    mask.update(repr(row).encode())
        settings = ed.read(inputs/"code/_writing/maps"/key/"settings.json")["settings"]
        disabled = {v["key"] for v in settings if v["value"] is False}
        for name in per:
            if name != RANCH or all("layer.minerals-"+k in disabled for k in ("reserved","coal","federal","none")):
                jobs[name][str(src.relative_to(inputs))] = mask.hexdigest()
    if key == BASIN:
        jobs["views"].update(jobs[key])
    return jobs


def render(inputs, out, key, day, reuse=None, skip=()):
    """Always run archived source in a disposable work tree, not the current checkout."""
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp)/"code"
        shutil.copytree(inputs/"code",root)
        env = dict(os.environ, MAPS_GIS=str(inputs/"data"), EDITION_PAGE_READY="1", PYTHONDONTWRITEBYTECODE="1")
        if key in REGION:
            env["EDITION_COARSE"] = str(inputs/"regional/ground.tif")
        subprocess.run([sys.executable, root/"_writing/edition.py","_draw",key,day,out,reuse or "-",*skip],
                       cwd=root, env=env, check=True)


def draw(key, day, out, reuse, skip):
    import build as site
    project = Path(gis(PROJECTS[key][0]))
    web = ROOT/"maps"/key
    web.mkdir(parents=True)
    out.mkdir()
    inspect(project,key,out)
    if "tiles" in skip:
        shutil.copytree(reuse/"web",web,dirs_exist_ok=True,ignore=shutil.ignore_patterns("index.html","stills"))
    elif key == BASIN:
        shutil.copytree(project/"Web", web/"model")
    else:
        subprocess.run([sys.executable,HERE/"maps"/key/"tiles.py",ROOT/"scratch"],check=True)
    for name in printed(key):
        dest = out/name
        if name in skip:
            shutil.copytree(reuse/name,dest)
            continue
        # Run the print engine with a fixed edition date, independent of the replay date.
        subprocess.run([sys.executable,HERE/"print/build.py",name,"--project",project,"--out",ROOT/name,
                        "--png","--edition-date",day],check=True)
        dest.mkdir()
        for p in (ROOT/name).glob(day+"-*"):
            if p.suffix in (".pdf",".png"):
                shutil.copyfile(p,dest/p.name[len(day)+1:])
        ed.require(any(dest.glob("*.pdf")) and any(dest.glob("*.png")), "Missing print: "+name)
    if key == BASIN:
        shutil.copyfile(next((out/key).glob("*.png")),web/(key+".png"))
    if "views" in skip:
        shutil.copytree(reuse/"web/stills",web/"stills")
        shutil.copyfile(reuse/"web/index.html",web/"index.html")
    else:
        m = site.load_maps()[key]
        for capture in (True,False):
            site.write(str(web/"index.html"),site.map_page(key,m))
            if capture:
                subprocess.run(["node",HERE/"stills.mjs",key],check=True)
        ed.require(any((web/"stills").glob("*.jpg")), "No still images")
    shutil.copytree(web,out/"web")


def replay(folder):
    rec = ed.checked(folder)
    ed.require(rec["environment"] == environment(), "Software changed; restore recorded versions")
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        other = Path(tmp)/"outputs"
        render(folder/"inputs",other,rec["project"],rec["date"])
        report = ed.compare(folder/"outputs",other)
        print("Reproduced",len(report),"files")
        return report


def verify(rec, home):
    ed.require(ed.hashes(sources(rec["project"],home)) == rec["inputs"] and environment() == rec["environment"],
               "Inputs or software changed; rebuild")


def build(key,home,mode):
    if key in REGION:
        regional(key,home)
    day = dt.date.today().isoformat()
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        stage = Path(tmp)/"stage"
        inputs = ed.capture(sources(key,home), stage/"inputs")
        jobs = dependencies(key,inputs,day,stage/"inputs")
        env = environment()
        old = ed.current(home,"draft")
        prev = ed.checked(old) if old else {}
        skip = [k for k in jobs if env == prev.get("environment") and jobs[k] == prev.get("jobs",{}).get(k)]
        if "tiles" not in skip and "views" in skip:
            skip.remove("views")
        print("Predicted rebuild:", sorted(jobs.keys()-set(skip)),flush=True)
        rules = {k:v for k,v in inputs.items() if k.endswith((".py",".mjs","uv.lock"))}
        qualified = prev.get("qualified") == rules and prev.get("environment") == env
        if mode == "draft" and not qualified:
            mode = "trial"
        if mode == "full":
            skip = []
        render(stage/"inputs",stage/"outputs",key,day,old/"outputs" if old else None,skip)
        receipt = {"project":key,"date":day,"inputs":inputs,"jobs":jobs,"environment":env,
                   "reused":skip,"boundary":"Prepared GIS layers; Basin starts at prepared model and render."}
        if mode == "trial" and old:
            clean = Path(tmp)/"clean"
            render(stage/"inputs",clean,key,day)
            ed.compare(stage/"outputs",clean)
            if skip and len(skip) < len(jobs):
                receipt["qualified"] = rules
            print("Selective and clean builds match")
        elif mode == "draft":
            receipt["qualified"] = rules
        verify(receipt,home)
        return ed.finish(home,stage,receipt)


def same_site(folder, remote):
    built = ed.hashes(ed.files(folder/"outputs/web"))
    actual = ed.hashes(ed.files(remote))
    for group in (built,actual):
        group.pop("index.html",None)
    ed.require(actual == built, "Site assets differ from this edition")
    def page(p):
        return re.sub(r', Revised <time datetime="(\d{4}-\d\d-\d\d)">\1</time>', '', p.read_text())
    ed.require(page(remote/"index.html") == page(folder/"outputs/web/index.html"), "Page differs from edition")


def replace_web(folder, remote, backup):
    """Move the whole clean tree aside, including retired assets; keep it recoverable."""
    ed.require(not remote.is_symlink(), "Linked web directory")
    remote.rename(backup)
    try:
        shutil.copytree(folder/"outputs/web",remote)
        same_site(folder,remote)
    except BaseException:
        if remote.exists():
            remote.rename(backup.with_name("failed"))
        backup.rename(remote)
        raise


def main():
    os.umask(0o077)
    if sys.argv[1:2] == ["_draw"]:
        _,_,key,day,out,old,*skip = sys.argv
        draw(key,day,Path(out),Path(old),skip)
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map",choices=PROJECTS)
    parser.add_argument("action",choices=["trial","full","draft","stage","record","replay","quality"],nargs="?",default="trial")
    parser.add_argument("--archive",type=Path)
    a = parser.parse_args()
    key, home = a.map, HOME/a.map
    with ed.locked(home):
        if a.action in ("trial","full","draft"):
            folder = build(key,home,a.action)
            print(folder)
            if key == RANCH:
                try:
                    import quality_v1
                    quality_v1.run(folder, "_writing/ranch_quality.py")
                except Exception as exc:
                    print("Quality checks incomplete:", exc, file=sys.stderr)
            return
        folder = a.archive.resolve() if a.archive else ed.current(home,"draft")
        ed.require(folder, "No checked edition")
        rec = ed.checked(folder)
        ed.require(rec["project"] == key, "Different project")
        if a.action == "quality":
            import quality_v1
            ed.require(key == RANCH, "Quality pilot covers Elkhorn only")
            result = quality_v1.run(folder, "_writing/ranch_quality.py", True)
            if result["issues"] or not result["replay"].startswith("Matched"):
                raise SystemExit(1)
            return
        if a.action == "replay":
            replay(folder)
            return
        remote = ROOT/"maps"/key
        if a.action == "stage":
            verify(rec,home)
            replay(folder)
            verify(rec,home)
            ed.require(not subprocess.check_output(["git","status","--porcelain","--",remote],cwd=ROOT),
                       "Web folder has local changes")
            ed.require(not subprocess.check_output(["git","status","--porcelain","--","maps","index.html","sitemap.xml"],cwd=ROOT),
                       "Local changes in pages the rebuild would touch")
            before = Path(tempfile.mkdtemp(prefix="before-",dir=home))
            replace_web(folder,remote,before/"web")
            subprocess.run([sys.executable,HERE/"build.py","--maps-only"],cwd=ROOT,check=True)
            same_site(folder,remote)
            ed.point(home,"staged",folder)
            print("Staged locally; review before deploy")
        else:
            ed.require(ed.current(home,"staged")==folder, "Only a full replay staged for release may be recorded")
            subprocess.run(["git","fetch","origin","main"],cwd=ROOT,check=True)
            same_site(folder,remote)
            ed.require(not subprocess.check_output(["git","status","--porcelain","--",remote],cwd=ROOT),
                       "Uncommitted site changes")
            ed.require(subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT) ==
                       subprocess.check_output(["git","rev-parse","origin/main"],cwd=ROOT), "Not on deployed revision")
            ed.point(home,"released",folder)
            print("Recorded",folder)


if __name__ == "__main__":
    main()
