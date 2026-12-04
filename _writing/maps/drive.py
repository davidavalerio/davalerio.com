"""Where the maps' data lives: the GIS folder in Drive, which holds one project folder per map (its GeoPackages,
rasters and research tables) while the code that builds the map lives here, in the repo, in the map's own folder.

The folder is named on the machine that builds the maps, in ~/.local/share/workbench/config.json ({"gis": "<folder>"}),
or by WORKBENCH_GIS, which overrides it for testing. Plain Python, so every script can import it, whichever
interpreter runs it (QGIS's, the print engine's, Blender's).
"""
import json
import os

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def gis(*parts):
    """A path inside the GIS folder: gis('North Dakota Data Centers', 'Data Centers.csv')."""
    root = os.environ.get('WORKBENCH_GIS')
    if not root:
        with open(os.path.expanduser('~/.local/share/workbench/config.json')) as f:
            root = json.load(f)['gis']
    return os.path.join(root, *parts)
