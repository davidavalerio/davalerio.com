"""End-to-end trial on private copies. No website or project writes."""
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
import edition as app
import mapedition_v1 as ed


def test_retired_file():
    with tempfile.TemporaryDirectory(dir=app.HOME) as tmp:
        root = Path(tmp)
        web, remote = root/"outputs/web", root/"site"
        web.mkdir(parents=True)
        remote.mkdir()
        (remote/"withdrawn.csv").write_text("old")
        (web/"index.html").write_text("map")
        (web/"tiles").write_text("new")
        app.replace_web(root,remote,root/"before")
        ed.require(not (remote/"withdrawn.csv").exists(), "Obsolete download remains")
        ed.require((root/"before/withdrawn.csv").exists(), "Old version lost")
        (remote/"index.html").write_text('map, Revised <time datetime="2026-12-31">2026-12-31</time>')
        app.same_site(root,remote)
        (remote/"index.html").write_text("unrelated")
        try:
            app.same_site(root,remote)
        except ValueError:
            return
        raise AssertionError("Different page accepted")


def pilot(action):
    key=app.RANCH
    home=app.HOME/key
    base=ed.current(home,"draft")
    rec=ed.checked(base)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        root=Path(tmp)
        inputs=root/"inputs"
        ed.capture(app.sources(key,home),inputs)
        src=inputs/"code/_writing/maps"/key
        jobs=app.dependencies(key,ed.hashes(ed.files(inputs)),rec["date"],inputs)
        if action=="label":
            path=src/"settings.json"
            data=ed.read(path)
            pins=next(s["value"] for s in data["settings"] if s["key"]=="labels")
            pins.append({"layer":"summits","key":"Anderson Butte","pin":"place","offset":[8,9]})
            ed.write(path,data)
            expected={key}
        elif action=="palette":
            path=inputs/"code/maps/map.css"
            ed.require("--map-water: #6F8FA6;" in path.read_text(),"Missing water test input")
            path.write_text(path.read_text().replace("--map-water: #6F8FA6;","--map-water: #274865;"))
            expected={key,"elkhorn-gravel-exhibit","elkhorn-tract-exhibit","views"}
        elif action=="mineral":
            path=next((inputs/"data").glob("*/*.gpkg"))
            with sqlite3.connect(path) as db:
                for fn in ("ST_IsEmpty","ST_MinX","ST_MinY","ST_MaxX","ST_MaxY"):
                    db.create_function(fn,1,lambda x: 0)
                db.execute("update minerals set status='Fixture' where rowid=(select min(rowid) from minerals)")
            expected={"tiles","views"}
        else:
            raise ValueError(action)
        new=app.dependencies(key,ed.hashes(ed.files(inputs)),rec["date"],inputs)
        skip={k for k in jobs if jobs[k]==new[k]}
        ed.require(jobs.keys()-skip==expected, str(jobs.keys()-skip))
        print("Rebuilding",expected,flush=True)
        app.render(inputs,root/"select",key,rec["date"],base/"outputs",skip)
        app.render(inputs,root/"clean",key,rec["date"])
        ed.compare(root/"select",root/"clean")
        proof=ed.changes(base/"outputs",root/"select",root/"proof")
        if action=="mineral":
            ed.require(len(proof["changed"])==1 and not any(k.startswith(key+"/") for k in proof["images"]),str(proof)[:300])
        else:
            ed.require(any(k.startswith(key+"/") and change.get("bounds_px") for k,change in proof["images"].items()),"Print did not change")
        print(action,"passed",list(proof["images"]),list(proof["changed"])[:5])


if __name__=="__main__":
    import sys
    os.umask(0o077)
    test_retired_file()
    if sys.argv[1] != "stage":
        pilot(sys.argv[1])
