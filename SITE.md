# Site Reference

## Files

- `mark-paper.svg` — the same mark in paper (`#FDFCFA`), for the plum band at the foot of every page
- `headshot.jpg` — professional headshot, kept as the person image in the homepage's structured data
- `favicon.png`, `apple-touch-icon.png` — Horizon favicon fallbacks
- `CNAME` — points to davalerio.com
- `_writing/posts/` — one source file per piece; the filename is the slug. YAML frontmatter (`title`, `date`, `kind`: essay | paper | conversation, optional `subtitle`, optional `map`), then the body. `.html` bodies are used as they are (the pieces carried over from Ghost); `.md` bodies go through Pandoc.
- `_writing/featured.yaml` — the slugs David selected for the homepage and the Writing page, displayed newest first by publication date
- `_writing/appearances.yaml` — podcast episodes David appeared on as a guest (show, title, date, Apple Podcasts episode link), merged by date into the Writing page's Podcasts list
- `_writing/build.py` — builds `writing/` (one page per piece, `feed.xml`, the Writing page at `/writing/`) and `maps/` (one page per map, the Maps page at `/maps/`), the two subscription landing pages under `subscribe/`, the Page Not Found page (`404.html`), refreshes the homepage's Maps tiles and featured Writing, and writes `sitemap.xml`. The underscore folder is not published.
- `_writing/send.py`, `.github/workflows/newsletter.yml`, `_subscribe/` — Posts by Email (below)
- `_writing/drafts/` — pieces not yet published; `build.py --drafts` builds them into `_preview/<slug>/`, which is git-ignored, for reading on the local server `node _writing/serve.mjs` (http://127.0.0.1:8642/_preview/<slug>/). A piece is published by moving its file into `posts/`.
- `_writing/editor/` — the essay editor (**The Essay Editor**, below): `editor.mjs` serves it, `editor.js` and `editor.css` are its page
- `_writing/print/` — the print-map engine (`MAPS.md`, **Print Maps**): its own uv-locked Python environment (which also reads the Basin's horizon grids, with xarray and rioxarray, and for their NAD 27 coordinates needs NOAA's shift grid on the machine, put there once with `uv run pyproj sync --file us_noaa_conus.tif`), the eight static TrueType files of Source Serif 4 and Source Sans 3 with their licenses, two static instances of the semibold serif at display optical sizes for titles (`DisplaySerif-Semibold-Opsz48.ttf` and `-Opsz60.ttf`, made from `fonts/`' variable serif with fontTools' instancer and named apart from the Reserved Font Name, as `DisplaySerif-LICENSE.md` notes), and Playwright's own pinned Chromium, which prints the pages
- `maps/` — the published map side: `lib/` (MapLibre GL JS, the PMTiles reader, and three.js with its orbit controls, whose import is pointed at the local copy; all vendored with their licenses), `map.js`, `model.js` and `map.css`, and a folder per map holding its page, tiles and `stills/`, or its image and model
- `writing/style.css` — the writing section's stylesheet; `writing/files/` — downloadable PDFs the pieces link to and the images they show

## The Essay Editor

The editor opens on Drafts (`/`). Ideas (`/ideas/`) and Published (`/published/`) have their own pages. A note links back to its current list. Drafts and ideas sort by title, published pieces by date, newest first.

Delete on a draft or idea asks for confirmation, then moves that one note from Strata’s Essays folder to the mini’s Trash. The editor refuses if the note has changed since the list loaded. Published pieces, notes with a publication address, and conversations cannot be deleted here.

The lists draw from the vault's Essays and Conversations folders. Guest notes keep their original `date`; the editor shows and sorts by `published_date` for these episodes. A guest note's editor address carries a `Conversations/` prefix so renaming or saving it stays in its own folder. The website address stays fixed. The vault note is the one copy of the text: the page saves into it a moment after each change, and a change made in Obsidian shows on the page within a few seconds; if both changed at once the page asks which to keep. Only the part that was edited is written again, so the rest of a note stays as it was typed, character for character. A new title is saved to the note's `title` and renames its file. What the editor cannot write as markdown it shows and leaves alone, to be edited in Obsidian: an image, an embed, a footnote, a formula, raw HTML. Pasted text comes in plain.

A new piece takes its address from its title and today's date, and the note gets `status: published`, its `date` and its `url`, the property that ties a note to its page from then on, so a later change of title keeps the address. The bar says whether a published note reads as its live page does (Live) or has changes not yet published.

## Posts by Email

The form posts to a Cloudflare Worker at subscribe.davalerio.com (`_subscribe/worker.js`), which turns away anything filling the hidden `website` field, caps posts at a few a minute per sender, and allows one confirmation email per address a day (a repeat lands on the same page, sending nothing) and 50 a day in all. It emails a link whose token carries the address and the time encrypted, so the address never shows in the link, and sends the reader to `/subscribe/sent/`. The link works for seven days and opens a Confirm Subscription button, which can be pressed once; only that click adds the address to the Writing segment in Resend and lands on `/subscribe/confirmed/`. Resend's unsubscribe covers the whole account, so the click subscribes again someone who once unsubscribed only when Writing is their only segment; anyone in another segment keeps the opt-out and is told to write to david@. Nothing is added to Resend before the click. The caps live in the Worker's Caps Durable Object, whose calls run one at a time; it holds only fingerprints of addresses, for a day, and a count per day, and the Worker never logs addresses, though the confirmation email itself passes through Resend, which keeps its own logs.
