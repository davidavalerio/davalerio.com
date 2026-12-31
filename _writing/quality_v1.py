"""Local, report-only pilot proofs. No publishing; no external browser requests."""
import base64
import math
import os
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit, unquote
import mimetypes


import mapedition_v1 as ed


def run(folder, script, deep=False, data_env="MAPS_GIS"):
    """Use the edition's copy, not today's answer key. Never export these proofs."""
    root = folder.parent / "quality" / folder.name
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with ed.locked(root):
        kind = "rebuild" if deep else "draft"
        pointer = root/(kind+".json")
        ed.write(pointer, {"status":"incomplete"})
        rec = ed.checked(folder)
        if "code/"+script not in rec["inputs"]:
            raise ValueError("Quality checks require a new draft")
        target = Path(tempfile.mkdtemp(prefix=kind+"-", dir=root))
        env = dict(os.environ, PROJ_NETWORK="OFF")
        env[data_env] = str(folder/"inputs/data")
        cmd = [sys.executable, "-B", folder/"inputs/code"/script,folder,target,kind]
        with subprocess.Popen(cmd,env=env,cwd=target,start_new_session=True) as child:
            try:
                child.wait(timeout=1200 if deep else 300)
            except BaseException:
                if child.poll() is None:
                    try:
                        os.killpg(child.pid,signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                raise
        ed.require(child.returncode==0,"Quality run incomplete: "+str(target))
        ed.require(ed.checked(folder)==rec,"Edition changed during quality run")
        report = ed.read(target/"report.json")
        ed.require(report["record"]==ed.fingerprint(folder/"edition.json"),"Unrelated report")
        ed.write(pointer, {"run":target.name, "status":"completed", "hashes":ed.hashes(ed.files(target))})
        print("Quality:", target/"Report.md")
        for issue in report["issues"]:
            print("Check:", issue)
        return report


def redraw(render, original, work, proof, success):
    try:
        render()
        ed.compare(original,work/"outputs")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        proof.issues.append("Rebuild: "+str(exc))
        return "Reproduction failed. See discrepancies."
    return success


def compact(s):
    return " ".join(s.split())


def white_contrast(color):
    # Screening against paper, not proof of contrast on a textured background.
    from PIL import ImageColor
    rgb = ImageColor.getrgb(color)[:3]
    c = [x/255 for x in rgb]
    linear = [x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4 for x in c]
    return round(1.05 / (.05+sum(w*x for w,x in zip((.2126,.7152,.0722),linear))), 2)


def print_metrics(pdf):
    def xml(fmt):
        return ET.fromstring(subprocess.check_output(["mutool","draw","-q","-F",fmt,pdf]))
    text = xml("stext")
    sizes = [float(f.get("size")) for f in text.iter("font")]
    colors = {c.get("color") for c in text.iter("char") if c.get("color")}
    strokes = []
    # Discard paths as we go; relief and contour maps can contain millions of vertices.
    with tempfile.TemporaryFile() as trace:
        subprocess.run(["mutool","draw","-q","-F","trace",pdf],stdout=trace,check=True)
        trace.seek(0)
        for line in trace:
            if b"<stroke_path " not in line:
                continue
            path = ET.fromstring(line.strip().rstrip(b">")+b"/>")
            a,b,c,d,*_ = map(float,path.get("transform","1 0 0 1 0 0").split())
            strokes.append(float(path.get("linewidth"))*math.sqrt(abs(a*d-b*c)))
    return dict(type_pt=round(min(sizes),2), stroke_pt=round(min(strokes),3) if strokes else None,
                paper_contrast=min(white_contrast(c) for c in colors))


# Use actual text runs, not the computed style of the enclosing legend.
TEXT = """roots => {
    const all = new Set(roots.flatMap(root=>[root,...root.querySelectorAll('*')]));
    const nodes = [...all].filter(n => n.getClientRects().length &&
        getComputedStyle(n).visibility==='visible' &&
        [...n.childNodes].some(c=>c.nodeType===3 && c.textContent.trim()));
    return nodes.map(n=>{
        const s=getComputedStyle(n);
        let transparent=s.color.startsWith('rgba');
        for(let a=n;a;a=a.parentElement) transparent ||= Number(getComputedStyle(a).opacity)<1;
        return [parseFloat(s.fontSize), s.color, transparent];
    });
}"""


def text_metrics(samples):
    if not samples:
        return 0,0,False
    return (min(s for s,_,_ in samples),
            min((white_contrast(c) for _,c,t in samples if not t), default=0),
            any(t for _,_,t in samples))


class Proof:
    def __init__(self, dest):
        self.dest = dest
        self.sheets = []
        self.issues, self.flags, self.tests, self.metrics = [], [], [], {}

    def check(self, name, ok):
        self.tests.append(name)
        if not ok:
            self.issues.append(name)

    def paper(self, pdf, scale, limits):
        key = pdf.stem
        self.sheets.append(pdf)
        stats = print_metrics(pdf)
        self.metrics[key] = dict(scale=scale, minimum=limits, **stats)
        for (name, value), floor in zip(stats.items(), limits, strict=True):
            if value is None or value < floor:
                self.flags.append(f"{key}: {name} {value}, review floor {floor}")
        return subprocess.check_output(["pdftotext","-layout",pdf,"-"],text=True)

    def save(self, folder, questions, answers, sources, replay):
        (self.dest/"Reader.md").write_text("# Reader Questions\n\n"+questions+
            "\n\nFor each answer, identify the view, label, or table that supports it.\n")
        data = dict(edition=folder.name, record=ed.fingerprint(folder/"edition.json"),
                    mode="Report Only", comprehension="Untested", review="Pending",
                    replay=replay, sources=sources, metrics=self.metrics, issues=self.issues,
                    flags=self.flags, checks=self.tests)
        ed.write(self.dest/"report.json",data)
        def bullets(lines):
            return "\n".join("- "+s for s in lines) or "None."
        (self.dest/"Report.md").write_text(
            f"# Map Quality\n\n{folder.name} · Report Only\n\n{replay}\n\n"
            f"## Discrepancies\n\n{bullets(self.issues)}\n\n## Visual Review\n\n{bullets(self.flags)}\n\n"
            "Inspect crowded areas, lost features, hierarchy, and uncertainty at actual print size "
            "and in the desktop and phone proofs, including grayscale and simulated deuteranopia. "
            "Contrast against white is a screen for review, not a measurement over imagery.\n\n"
            "## Reader Check\n\nUntested. Give an authorized unfamiliar reader only the questions "
            "and the corresponding maps. Record answers, evidence, and missed questions separately "
            "with this edition. Retest critical misses after revision.\n\n"+answers+"\n\n"
            "## Source Record\n\n"+bullets(sources)+"\n\nSee report.json for measurements and checks.\n")

    def selection(self, tab, point, name, expected, center=False):
        """Click or tap the real canvas, not a synthetic MapLibre feature event."""
        from playwright.sync_api import TimeoutError as BrowserTimeout
        close = tab.locator(".maplibregl-popup-close-button")
        if close.count():
            close.first.click()
        if center:
            tab.evaluate("p => window.proofMap.jumpTo({center:p,zoom:14}) && true", point)
            ready(tab)
        canvas = tab.locator(".maplibregl-canvas").first
        canvas.scroll_into_view_if_needed()
        pos = tab.evaluate("""p => {
            const m=window.proofMap, r=m.getCanvas().getBoundingClientRect(), q=m.project(p);
            return [r.x+q.x,r.y+q.y];
        }""",point)
        if tab.viewport_size["width"] < 600:
            # Avoid turning two independent reader questions into a double-tap zoom.
            tab.wait_for_timeout(400)
            tab.touchscreen.tap(*pos)
        else:
            tab.mouse.click(*pos)
        popup = tab.locator(".maplibregl-popup-content").first
        try:
            popup.wait_for(state="visible", timeout=1500)
            answer = compact(popup.inner_text())
            size,contrast,transparent = text_metrics(popup.evaluate_all(TEXT))
            self.metrics[name] = dict(type_px=size,white_contrast=contrast,transparent=transparent,
                                      zoom=tab.evaluate("()=>proofMap.getZoom?.() ?? null"))
            if size<12 or contrast<4.5 or transparent:
                self.flags.append(name+": review popup type or contrast")
            self.check(name, all(compact(t) in answer for t in expected))
            if name in self.issues:
                self.metrics[name].update(answer=answer, expected=expected)
            if popup.evaluate("""e=>{const r=e.getBoundingClientRect(),
                 m=window.proofMap.getContainer().getBoundingClientRect();
                 return r.left<m.left-1 || r.right>m.right+1 || r.top<m.top-1 || r.bottom>m.bottom+1}"""):
                self.flags.append(name+": popup extends outside map")
                tab.screenshot(path=self.dest/(name+" Popup.png"))
        except BrowserTimeout:
            self.check(name, False)

    def print_views(self, browser):
        """Simulate the same vision conditions over rasterized final pages, without serving a PDF."""
        tab = browser.new_page(viewport={"width":1440,"height":1100})
        session = tab.context.new_cdp_session(tab)
        for pdf in self.sheets:
            with tempfile.TemporaryDirectory(dir=self.dest) as tmp:
                subprocess.run(["pdftoppm","-scale-to","1440","-png",pdf,Path(tmp)/"sheet"],check=True)
                for page in Path(tmp).glob("sheet-*.png"):
                    uri = base64.b64encode(page.read_bytes()).decode("ascii")
                    tab.set_content('<body style="margin:0"><img src="data:image/png;base64,'+uri+'"></body>')
                    tab.evaluate("()=>document.images[0].decode()")
                    for mode in ("achromatopsia","deuteranopia"):
                        session.send("Emulation.setEmulatedVisionDeficiency",{"type":mode})
                        tab.locator("img").screenshot(path=self.dest/f"{pdf.stem} {page.stem} {mode}.png")
        tab.close()
        self.sheets.clear()

    def screen(self, tab, key, line, labels, limits):
        ready(tab)
        stats = tab.evaluate("""([line,labels])=>{
          const m=window.proofMap, z=m.getZoom(), w=m.getPaintProperty(line,'line-width');
          const nodes=Array.from(document.querySelectorAll(labels)).filter(n=>n.getClientRects().length);
          const rects=nodes.map(n=>n.getBoundingClientRect());
          let overlaps=0;
          rects.forEach((a,i)=>rects.slice(i+1).forEach(b=>{
            if(Math.min(a.right,b.right)>Math.max(a.left,b.left)+1 &&
               Math.min(a.bottom,b.bottom)>Math.max(a.top,b.top)+1) overlaps++;
          }));
          return {zoom:z, line:w, overlaps};
        }""",[line,labels])
        width = stats.pop("line")
        if isinstance(width,list):
            # The pilot uses exponential zoom stops, not data-dependent line weights.
            op, (curve, base), arg, *stops = width
            if (op,curve,arg) != ("interpolate","exponential",["zoom"]):
                raise ValueError("Unrecognized line style")
            z = stats["zoom"]
            width = stops[1]
            for i in range(2,len(stops),2):
                lo, hi = stops[i-2], stops[i]
                if z <= lo:
                    break
                fraction = (base**(min(z,hi)-lo)-1)/(base**(hi-lo)-1)
                width = stops[i-1]+fraction*(stops[i+1]-stops[i-1])
        size,contrast,transparent = text_metrics(tab.locator(labels).evaluate_all(TEXT))
        if transparent:
            self.flags.append(key+": check translucent text against the map")
        values = [size, round(width,2), contrast]
        self.metrics[key] = dict(**stats, minimum=limits, type_px=values[0], line_px=values[1],
                                 white_contrast=values[2])
        if stats["overlaps"] or any(v < minimum for v,minimum in zip(values,limits)):
            self.flags.append(key+": check spacing, type, stroke, and contrast")
        session = tab.context.new_cdp_session(tab)
        for mode in ("none","achromatopsia","deuteranopia"):
            session.send("Emulation.setEmulatedVisionDeficiency",{"type":mode})
            tab.wait_for_timeout(120)
            tab.screenshot(path=self.dest/f"{key} {mode}.png",full_page=True)
        session.send("Emulation.setEmulatedVisionDeficiency",{"type":"none"})
        session.detach()


def ready(tab):
    tab.wait_for_function("() => window.proofMap?.loaded() && !window.proofMap.isMoving()",timeout=30000)
    tab.evaluate("async () => {await document.fonts.ready; await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}")


def screens(proof, root, url, visit, viewer=None):
    """Serve only the disposable map tree and, if supplied, the archived viewer cache."""
    def serve(route):
        req = route.request
        u = urlsplit(req.url)
        if u.netloc != "proof.invalid":
            if viewer and u.scheme == "https":
                viewer(route)
            else:
                route.abort()
            return
        f = (root/unquote(u.path).lstrip("/")).resolve()
        if not f.is_relative_to(root) or not f.is_file():
            route.fulfill(status=404,body="not found")
            return
        mime = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix in (".mjs",".js"):
            mime = "text/javascript"
        if f.suffix==".pmtiles" and "range" in req.headers:
            start, end = req.headers["range"][6:].split("-")
            size = f.stat().st_size
            a,b = int(start), min(int(end) if end else size-1,size-1)
            with f.open("rb") as src:
                src.seek(a)
                route.fulfill(status=206,body=src.read(b-a+1),content_type=mime,
                              headers={"Content-Range":f"bytes {a}-{b}/{size}","Accept-Ranges":"bytes"})
            return
        route.fulfill(path=f,content_type=mime)

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome",args=["--use-angle=swiftshader","--disable-gpu-rasterization"])
        if proof.sheets:
            proof.print_views(browser)
        for device,w,h in [("Desktop",1280,900),("Phone",390,844)]:
            tab = browser.new_page(viewport={"width":w,"height":h},has_touch=w<600,
                                   is_mobile=w<600,reduced_motion="reduce",service_workers="block")
            tab.context.route("**/*",serve)
            tab.set_default_timeout(10000)
            tab.on("pageerror",lambda err: proof.issues.append("Browser: "+str(err)))
            try:
                tab.goto("https://proof.invalid/"+url)
                ready(tab)
                visit(tab,device)
            except Exception as exc:
                proof.issues.append(f"{device} incomplete: {exc}")
                tab.screenshot(path=proof.dest/f"{device} incomplete.png")
            finally:
                tab.close()
        browser.close()
