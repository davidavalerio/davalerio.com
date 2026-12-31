"""Map editions v1. Standard inputs, change proofs and release comparisons.
No paths, project policy, network, or publication logic. Vendor by version.
"""
import fcntl
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import shutil
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import shapely
from PIL import Image, ImageChops
from pyproj import Geod

VERSION = "1.0.1"
EARTH = Geod(ellps="WGS84")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + uuid.uuid4().hex)
    tmp.write_text(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
    tmp.replace(path)


def fingerprint(path):
    require(path.is_file() and not path.is_symlink(), f"Missing or linked input: {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def files(root):
    return {str(p.relative_to(root)): p for p in sorted(root.rglob("*"))
            if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts}


def hashes(paths):
    return {k: fingerprint(p) for k, p in paths.items()}


def capture(paths, target):
    """Snapshot before rendering. Do not build against a live synced folder."""
    before = hashes(paths)
    for key, src in paths.items():
        require(not Path(key).is_absolute() and ".." not in Path(key).parts, key)
        dst = target / key
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    require(hashes(files(target)) == before, "Input changed during copy")
    return before


def environment(*commands):
    env = {"library": VERSION, "python": platform.python_version(), "platform": platform.platform(),
           "packages": {d.name: d.version for d in importlib.metadata.distributions()}}
    for cmd in commands:
        env[cmd[0]] = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True).splitlines()[0]
    return env


@contextmanager
def locked(home):
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (home / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def current(home, which="released"):
    pointer = home / (which + ".json")
    if pointer.exists():
        entry = read(pointer)
        name = entry["name"] if isinstance(entry,dict) else entry
        require(Path(name).name == name and name.startswith("edition-"), "Bad edition pointer")
        if isinstance(entry,dict):
            require(fingerprint(home/name/"edition.json") == entry["record"], "Edition record changed")
        return home / name


def point(home, which, folder):
    write(home/(which+".json"), {"name":folder.name,"record":fingerprint(folder/"edition.json")})


def checked(folder):
    receipt = read(folder / "edition.json")
    for part in ("inputs", "outputs"):
        require(hashes(files(folder / part)) == receipt[part], f"Changed {part} in {folder}")
    if "proof" in receipt:
        require(hashes(files(folder/"proof")) == receipt["proof"], "Comparison proof changed")
    return receipt


def finish(home, stage, receipt):
    receipt["outputs"] = hashes(files(stage / "outputs"))
    require(receipt["outputs"], "No outputs")
    write(stage / "edition.json", receipt)
    checked(stage)
    base = current(home)
    if base:
        checked(base)
        changes(base / "outputs", stage / "outputs", stage / "proof")
    else:
        write(stage / "proof/changes.json", {"baseline": "No recorded release; first edition"})
    receipt["proof"] = hashes(files(stage/"proof"))
    write(stage/"edition.json", receipt)
    dest = home / ("edition-" + uuid.uuid4().hex)
    stage.rename(dest)
    point(home, "draft", dest)
    return dest


def geometry_check(frame, name, epsg=None):
    require(frame.crs is not None, f"{name}: missing coordinate system")
    if epsg:
        require(frame.crs.to_epsg() == epsg, f"{name}: unexpected datum or grid")
    if frame.crs.is_projected:
        require(all(a.unit_name == "metre" for a in frame.crs.axis_info[:2]), f"{name}: expected metres")
    bad = frame.geometry.isna() | frame.geometry.is_empty | ~frame.geometry.is_valid
    require(not bad.any(), f"{name}: invalid or empty geometry at {list(frame.index[bad][:8])}")
    require(not len(frame) or np.isfinite(frame.total_bounds).all(), f"{name}: nonfinite bounds")


def control(features, points):
    for key, ref in points.items():
        tol = float(ref["tolerance_m"])
        require(math.isfinite(tol) and tol >= 0 and bool(ref["source"]), f"Invalid control {key}")
        require(key in features, f"Missing control feature {key}")
        dist = EARTH.inv(*features[key]["xy"], *ref["lonlat"])[2]
        require(math.isfinite(dist) and dist <= tol, f"{key}: outside control by {dist:.2f} m (limit {tol})")


def feature(records, key, geom, props, uncertainty=None):
    """Coordinates are WGS84. Geometry fingerprints include full shapes, not just centroids."""
    require(key not in records, f"Duplicate feature identity: {key}")
    require(not geom.is_empty and geom.is_valid, f"Invalid geometry: {key}")
    p = geom.centroid
    require(-180 <= p.x <= 180 and -90 <= p.y <= 90, f"Outside earth: {key}")
    if uncertainty is not None:
        require(math.isfinite(uncertainty) and uncertainty >= 0, f"Bad accuracy: {key}")
    records[key] = {"point": geom.geom_type == "Point", "xy": [p.x, p.y], "shape": hashlib.sha256(shapely.normalize(geom).wkb).hexdigest(),
                    "attributes": props, "accuracy_m": uncertainty}


def feature_changes(a, b):
    result = {"added": sorted(b.keys()-a.keys()), "removed": sorted(a.keys()-b.keys()), "changed": {}}
    for key in sorted(a.keys() & b.keys()):
        x, y = a[key], b[key]
        change = {}
        if x["shape"] != y["shape"]:
            d = EARTH.inv(*x["xy"], *y["xy"])[2]
            change["centroid_shift_m"] = round(d, 4)
            u = [i["accuracy_m"] for i in (x, y)]
            change["within_reported_accuracy"] = (d <= max(u) if x.get("point") and y.get("point") and None not in u else None)
        for field in ("attributes", "accuracy_m"):
            if x[field] != y[field]:
                change[field] = [x[field], y[field]]
        if change:
            result["changed"][key] = change
    return result


def pixels(left, right, proof=None):
    with Image.open(left) as a, Image.open(right) as b:
        if a.size == b.size and ("A" in a.getbands() or "A" in b.getbands()):
            alpha = ImageChops.difference(a.convert("RGBA").getchannel("A"), b.convert("RGBA").getchannel("A"))
            if alpha.getbbox():
                return {"alpha_changed": True}
        a, b = a.convert("RGB"), b.convert("RGB")
        if a.size != b.size:
            return {"size_changed": [a.size, b.size]}
        delta = ImageChops.difference(a, b)
        changed = delta.getbbox()
        if proof and changed:
            proof.parent.mkdir(parents=True, exist_ok=True)
            w, h = a.size
            sheet = Image.new("RGB", (3*w, h), "white")
            for i, im in enumerate((a, b, delta)):
                sheet.paste(im, (i*w, 0))
            sheet.save(proof)
        from scipy.ndimage import label
        regions, count = label(np.asarray(delta).max(axis=2) > 0)
        largest = int(np.bincount(regions.ravel())[1:].max()) if count else 0
        return {"bounds_px": changed, "largest":largest, "peak": max(p[1] for p in delta.getextrema()),
                "mean": float(np.mean(np.asarray(delta)))}


def changes(old, new, dest):
    a, b = files(old), files(new)
    report = feature_changes(read(old / "features.json"), read(new / "features.json"))
    report.update(added_files=sorted(b.keys()-a.keys()), removed_files=sorted(a.keys()-b.keys()), images={})
    for name in sorted(a.keys() & b.keys()):
        if name.lower().endswith((".png", ".jpg")) and fingerprint(a[name]) != fingerprint(b[name]):
            report["images"][name] = pixels(a[name], b[name], dest / (name+".png"))
    write(dest / "changes.json", report)
    return report


def compare(expected, actual):
    """Archive replay: PDFs by text + rendered pages, web/3D images by fixed tolerance.
    All other outputs (including geometry and data) must match exactly."""
    a, b = files(expected), files(actual)
    require(a.keys() == b.keys(), f"Output set changed: {a.keys() ^ b.keys()}")
    results = {}
    for name, src in a.items():
        dst = b[name]
        if fingerprint(src) == fingerprint(dst):
            results[name] = "exact"
        elif name.endswith(".pdf"):
            with tempfile.TemporaryDirectory() as t:
                left, right = Path(t)/"a", Path(t)/"b"
                for f, root in [(src,left), (dst,right)]:
                    root.mkdir()
                    subprocess.run(["pdftotext", "-layout", f, root/"text.txt"], check=True)
                    subprocess.run(["pdftoppm", "-scale-to", "1800", "-png", f, root/"page"], check=True)
                require(hashes(files(left)) == hashes(files(right)), f"PDF text or drawing changed: {name}")
            results[name] = "text and page proofs match"
        elif name.endswith((".jpg", ".png")):
            score = pixels(src, dst)
            # GPU rasterisation can vary at edges; never tolerate changed geometry or page sizes.
            require(score.get("mean", math.inf) <= 0.25 and score["peak"] <= 32 and score["largest"] <= 64, f"Image changed: {name} {score}")
            results[name] = score
        else:
            raise ValueError(f"Reproduction differs: {name}")
    return results
