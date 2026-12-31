# davalerio.com

David A. Valerio's maps and writing, served as static files by GitHub Pages.

## Maps

Each map on the site is built from the code in [`_writing/maps/`](_writing/maps/). `<name>.yaml` is the map's definition (its layers, colours, legend, note and credits), and the folder `<name>/` holds the scripts that build it: where the data was pulled, `pull.py` and `data.py`, which fetch the public sources and rebuild the map's GeoPackage with every layer's citation in it; `tiles.py`, which turns that data into the tiles the web map reads; and, for a map that is also printed, `map.py` and `settings.json`, which the print engine in [`_writing/print/`](_writing/print/) builds into a PDF (none is published here). The data itself is kept outside the repo; every script names its sources, and the datasets compiled for a map can be downloaded from its page.

## License

- **Code:** MIT, in [LICENSE](LICENSE).
- **Datasets compiled for the maps** (the files a map page offers to download, such as `maps/nd-data-centers/data-centers.csv`): [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), credited to David A. Valerio, davalerio.com.
- **Third-party illustrations and photographs:** The original creators retain their rights where applicable. Individual image credits link to sources and licenses. Images used by permission are not licensed for further use.
- **David’s writing, map images, and other original work:** © David A. Valerio, all rights reserved.
- **Vendored libraries and fonts** keep their own licenses, filed beside them.

## How It Was Made

The code was written at David's direction by Anthropic's Claude models (Opus and Fable) in Claude Code and OpenAI's GPT-6.3 Astra in Pi. OpenAI's GPT models (Astra) have also reviewed code through Codex.
