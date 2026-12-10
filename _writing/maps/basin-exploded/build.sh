#!/bin/zsh
# Rebuild "The Basin, Exploded". Usage: build.sh <working_dir> <output_dir>
# Shape, light, colours and camera come from settings.json beside this script, tuned in the workbench.
# Needs QGIS (its bundled Python) and Blender on the mini, and the print engine in the davalerio.com repo, which
# builds the page from map.py here. The working directory gets downloads/, work/ and web/; the output directory
# gets Render/ (the render the page is built from), the PDF, the PNG and Web/, the turnable model's files for
# davalerio.com. Check the output, then move Render/, the PDF, the PNG and Web/ into the Basin Exploded project in Drive.
set -e
HERE=${0:A:h}; W=$1; OUT=$2
PY=$(ls -d /Applications/QGIS-final-*.app | tail -1)/Contents/MacOS/python
mkdir -p "$W/downloads" "$W/work" "$W/web"
$PY "$HERE/fetch.py" "$W/downloads"                                   # state, county, river and lake lines, from dated products
$PY "$HERE/prep.py" "$W/downloads" "$W/work"                          # crop, trims, meshes, textures, depths
blender -b --python "$HERE/render.py" -- "$W/work" "$W/work/test.png" 4 48        # test render, about 20 seconds
$PY "$HERE/gray.py" "$W/work/test.png" "$W/work/test_gray.png"       # the grayscale bowl test
blender -b --python "$HERE/render.py" -- "$W/work" "$W/work/final.png" 12.963 128 # final, 350 dpi at page size
$PY "$HERE/finish.py" "$W/work" "$W/work/final.png" "$OUT"            # the render and where things fall in it, into $OUT/Render
P=$HERE/../../print; uv run -q --project "$P" python "$P/build.py" "$HERE" --project "$OUT" --png --move   # the page: PDF and PNG into $OUT
$PY "$HERE/prep.py" "$W/downloads" "$W/web" notex 290                  # the sheets again at web resolution
$PY "$HERE/web.py" "$W/work" "$W/web" "$OUT/Web"                       # the model's files: sheets, colours, model.json
