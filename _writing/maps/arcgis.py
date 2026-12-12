"""Pull a layer of an ArcGIS REST service to a GeoJSON file with esridump.

For the maps' pull scripts, run in the print engine's Python. esridump pages the layer, retries a failed request
with growing waits, and builds the GeoJSON; this file sets the pause before every request, since these are public
servers, and keeps certificate checking on, where esridump would retry a certificate error unchecked.
"""
import json
from pathlib import Path

import requests
from esridump.dumper import EsriDumper

assert hasattr(EsriDumper, "_request"), "esridump has changed where it makes its requests: read it again before pulling"


class Dumper(EsriDumper):
    def _request(self, method, url, **kwargs):
        return requests.request(method, url, timeout=self._http_timeout, **kwargs)


def pull(url, out, pause=30, sr=4326, **query):
    """Every feature of the layer at `url` (…/MapServer/<n>) that matches `query` (where, geometry and so on), written
    as one FeatureCollection in spatial reference `sr`; `pause` seconds pass before each request. A file already
    there is kept. Returns how many features it holds."""
    out = Path(out)
    if not out.exists():
        dump = Dumper(url, extra_query_args=query or None, outSR=str(sr), pause_seconds=pause, requests_to_pause=1, timeout=240)
        feats = list(dump)
        tmp = out.with_suffix(out.suffix + ".part")
        tmp.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
        tmp.rename(out)
    return len(json.loads(out.read_text())["features"])
