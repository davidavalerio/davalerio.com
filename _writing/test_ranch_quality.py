"""Exercise the pilot on disposable copies only, including actual blocked browser clicks."""
import os
import tempfile
import subprocess
from unittest.mock import patch
from pathlib import Path
from playwright.sync_api import sync_playwright

import edition
import mapedition_v1 as ed
import quality_v1 as q
import ranch_quality as pilot


def test(folder, dest):
    proof = q.Proof(dest)
    exhibit = next((folder/"outputs/elkhorn-tract-exhibit").glob("*.pdf"))
    original = proof.paper(exhibit, "Letter exhibit", (6,.2,4.5))
    for swapped in (True,False):
        check = q.Proof(dest)
        text = original.replace("acres by GIS","acres of record") if swapped else original
        pilot.check_totals(check,text)
        ed.require(len(check.issues)==(3 if swapped else 0),"Acreage label test")
    print("Detected mislabeled acreages; corrected schedule passed")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        tab = browser.new_page(viewport={"width":1280,"height":900})
        tab.set_content("""<canvas class="maplibregl-canvas"></canvas>
             <div id="block" style="position:fixed;inset:0;background:white"></div>
             <script>
             const c=document.querySelector('canvas');
             window.proofMap={getContainer:()=>c,getCanvas:()=>c,project:()=>({x:100,y:60})};
             c.onclick=()=>document.body.insertAdjacentHTML('beforeend',
                '<div class="maplibregl-popup-content">Tract 4</div>');
             </script>""")
        for covered in (True,False):
            if not covered:
                tab.locator("#block").evaluate("el=>el.remove()")
            check = q.Proof(dest)
            check.selection(tab,[0,0],"Tract access",["Tract 4"])
            ed.require(bool(check.issues)==covered,"Selection fault not distinguished")
        browser.close()
    print("Detected an intercepted click; unobscured selection passed")
    rec = ed.checked(folder)
    ed.require(rec["project"]==edition.RANCH,"Wrong pilot")
    # No successful pointer can survive interruption of a rerun.
    fake = dest/"edition-test"
    pointer = dest/"quality"/fake.name/"draft.json"
    ed.write(pointer,{"status":"completed"})
    with patch.object(ed,"checked",return_value=rec), patch.object(q.subprocess,"Popen") as spawn:
        proc = spawn.return_value.__enter__.return_value
        proc.wait.side_effect = subprocess.TimeoutExpired("proof",300)
        proc.poll.return_value = None
        with patch.object(q.os,"killpg") as kill:
            try:
                q.run(fake,"_writing/ranch_quality.py")
            except subprocess.TimeoutExpired:
                pass
            else:
                raise AssertionError("Timeout was not reported")
            kill.assert_called_once_with(proc.pid,q.signal.SIGKILL)
        ed.require(ed.read(pointer)=={"status":"incomplete"},"Stale quality result")
    print("Timed-out run leaves no successful pointer")


if __name__=="__main__":
    os.umask(0o077)
    home = edition.HOME/edition.RANCH
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        test(ed.current(home,"draft"),Path(tmp))
