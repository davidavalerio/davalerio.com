#!/usr/bin/env python3
"""Build davalerio.com/writing/ from the sources in _writing/posts/.

Each source is a file with YAML frontmatter (title, date, kind, optional
subtitle / image / image_alt / image_caption / image_frame, map) followed by the body: .html
bodies are used as they are, .md bodies go through Pandoc. The filename is
the slug. Run with no arguments; output lands in ../writing/, ../maps/ and
../sitemap.xml, and the homepage's Maps tiles and featured Writing (each between
its own markers in ../index.html) are refreshed. /maps/ lists every map and /writing/
every piece once, the featured ones (_writing/featured.yaml) first and the podcasts last.

Maps are defined in _writing/maps/<name>.yaml; each gets a page at
/maps/<name>/ when its definition says `page: true`, and a tile on the Maps page and,
among the newest, on the homepage, by its date, with the picture of how its page opens.
A piece with `map: <name>` in its frontmatter can turn passages into map steps
(`::: {.map-step view=<view>}`) or set in a map (`::: {.map-embed view=<view>}`).

It also writes the two subscription landing pages under ../subscribe/ (Posts by Email;
_writing/send.py sends), and the Page Not Found page, ../404.html.

`--drafts` also builds the pieces in _writing/drafts/ into ../_preview/<slug>/,
which is never published, for reading on a local server (_writing/serve.mjs).
"""
import argparse
import datetime
import email.utils
import hashlib
import html
import json
import os
import re
import subprocess
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(HERE, "posts")
DRAFTS = os.path.join(HERE, "drafts")
OUT = os.path.join(ROOT, "writing")
MAP_SRC = os.path.join(HERE, "maps")
MAP_OUT = os.path.join(ROOT, "maps")
PREVIEW = os.path.join(ROOT, "_preview")
SITE = "https://davalerio.com"
KINDS = [("essay", "Essays"), ("paper", "Papers"), ("conversation", "Conversations")]
KIND_LABEL = {"essay": "Essay", "paper": "Paper", "conversation": "Conversation"}

FAVICON = open(os.path.join(HERE, "favicon.txt")).read().strip()


def asset(path):
    """A link to one of the site's own stylesheets or scripts, marked with a hash of its contents,
    so a browser fetches it again when it changes instead of keeping its copy for GitHub Pages' 10 minutes."""
    with open(os.path.join(ROOT, path.lstrip("/")), "rb") as f:
        return "{}?v={}".format(path, hashlib.sha256(f.read()).hexdigest()[:10])


# Every page opens on the homepage's letterhead (index.html), as does the signup service's page
# (_subscribe/worker.js); keep the three in step. {subscribe} is the page's own signup form, or the homepage's
# on a page without one.
HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="color-scheme" content="light">
    <title>{title}</title>
    <meta name="description" content="{description}">
    <link rel="canonical" href="{url}">
    <meta property="og:type" content="{og_type}">
    <meta property="og:title" content="{og_title}">
    <meta property="og:description" content="{description}">
    <meta property="og:url" content="{url}">{og_image}
    <link rel="alternate" type="application/rss+xml" title="David A. Valerio – Writing" href="/writing/feed.xml">
    <link rel="icon" type="image/svg+xml" href="{favicon}">
    <link rel="icon" type="image/png" sizes="64x64" href="/favicon.png">
    <link rel="apple-touch-icon" href="/apple-touch-icon.png">
    <link rel="preload" href="/fonts/source-serif-4-normal-latin.woff2" as="font" type="font/woff2" crossorigin>
    <link rel="stylesheet" href="__FONTS__">
    <link rel="stylesheet" href="{style}">{extra_head}
</head>
<body{body_class}>
    <header class="letterhead">
        <div>
            <a href="/" class="head">
                <img src="/mark.svg" alt="Horizon mark: a V standing on the curve of the Earth" class="mark" width="60" height="60">
                <div>
                    <p class="name">David A. Valerio</p>
                    <p class="tagline">Catholic writer and cartographer in western North Dakota</p>
                </div>
            </a>
            <nav>
                <ul class="links">
                    <li><a href="/writing/">Writing</a></li>
                    <li><a href="/maps/">Maps</a></li>
                    <li><a href="{subscribe}">Subscribe</a></li>
                    <li><a href="mailto:david@davalerio.com">Email</a></li>
                </ul>
            </nav>
        </div>
    </header>
""".replace("__FONTS__", asset("/fonts/fonts.css"))

# A map's own face, preloaded where the map's text uses it
SANS = '\n    <link rel="preload" href="/fonts/source-sans-3-normal-latin.woff2" as="font" type="font/woff2" crossorigin>'

HEAD = HEAD.replace("{style}", asset("/writing/style.css"))

# The plum band at the foot of every page, carrying the Horizon mark in paper; the homepage has its own copy
# (index.html), as does the signup service's page (_subscribe/worker.js).
FOOT = """    <footer class="band"><a href="/" aria-label="Home"><img src="/mark-paper.svg" alt="Horizon mark" width="48" height="48"></a></footer>
</body>
</html>
"""

# Posts by Email: the signup form at the foot of every essay, paper and map page.
# The homepage carries a hand-made copy below its lists (index.html); keep the two in step,
# and the name in step with _subscribe/worker.js and send.py.
SUBSCRIBE_NAME = "Posts by Email"
SUBSCRIBE = """<form class="subscribe" id="subscribe" action="https://subscribe.davalerio.com/" method="post">
            <label for="subscribe-email">{}</label>
            <div class="row"><input id="subscribe-email" type="email" name="email" placeholder="you@example.com" autocomplete="email" required><button type="submit">Subscribe</button></div>
            <input class="trap" type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true">
        </form>""".format(SUBSCRIBE_NAME)

# The pages a subscriber lands on after the signup service (_subscribe/) redirects.
NOTICES = {
    "sent": ("Check Your Inbox", "A confirmation link is on its way. Open it and confirm, and new writing will arrive by email."),
    "confirmed": ("You’re Subscribed", "New writing will arrive by email. Every email carries a link to unsubscribe."),
}


def esc(s):
    return html.escape(s or "", quote=True)


# A piece's markdown (.md in posts/ and drafts/) is read as Obsidian writes it: CommonMark, a single
# line break kept as a break, quotes and dashes left as typed. The editor (_writing/editor/editor.mjs)
# shows a note through the same reading, so its page and the published one match; keep the two in step.
POST_MD = "commonmark+footnotes+fenced_divs+attributes+bracketed_spans+pipe_tables+strikeout+hard_line_breaks"


# A map's note and credits are markdown: each new line a line break, a blank line a new
# paragraph, lines starting "- " a list, "## " a heading, "> " a quotation, [text](url) a link, and a full web address (https://…)
# a link. Raw HTML is not let through.
TEXT_MD = "markdown+hard_line_breaks+autolink_bare_uris+lists_without_preceding_blankline-raw_html"


def md(s):
    """A map's note or credits as HTML blocks."""
    if not s:
        return ""
    return subprocess.run(["pandoc", "-f", TEXT_MD, "-t", "html", "--wrap=none"], input=s,
                          capture_output=True, text=True, check=True).stdout.strip()


def md_inline(s):
    """The same text run into one line, for a caption: paragraphs and list items joined, links kept."""
    out = re.sub(r"</(p|li)>\s*", " ", md(s))
    out = re.sub(r"<br\s*/?>", " ", re.sub(r"</?(p|ul|ol|li)>", "", out))
    return re.sub(r"\s+", " ", out).strip()


def md_plain(s):
    """The same text as plain words, for a page's description."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", md(s)))).strip()


def opening(text, most=300):
    """The whole sentences a text opens with, as many as fit, for a page's description."""
    ends = [m.end() for m in re.finditer(r"(?<![.\s][A-Z])[.!?](?=\s|$)", text) if m.end() <= most]
    return text if len(text) <= most else text[:ends[-1]] if ends else text[:most - 1].rsplit(" ", 1)[0] + "…"


def load(maps=None, folder=SRC, draft=False):
    maps = load_maps() if maps is None else maps
    posts = []
    if not os.path.isdir(folder):
        return posts
    for name in sorted(os.listdir(folder)):
        slug, ext = os.path.splitext(name)
        if ext not in (".html", ".md"):
            continue
        raw = open(os.path.join(folder, name), encoding="utf-8").read()
        _, fm, body = raw.split("---\n", 2)
        meta = yaml.safe_load(fm)
        if ext == ".md":
            body = subprocess.run(["pandoc", "-f", POST_MD, "-t", "html", "--wrap=none"], input=body,
                                  capture_output=True, text=True, check=True).stdout
        date = meta["date"]
        if not isinstance(date, datetime.date):
            date = datetime.date.fromisoformat(str(date)[:10])
        kind = meta.get("kind", "essay")
        assert kind in KIND_LABEL, "{}: unknown kind {}".format(name, kind)
        # A podcast player is named for screen readers by its piece
        body = re.sub(r"<iframe(?![^>]*\stitle=)", lambda _: '<iframe title="{}"'.format(esc("Podcast Player: " + meta["title"])), body)
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body))).strip()
        map_name = meta.get("map")
        if map_name:
            assert map_name in maps, "{}: no map named {} in _writing/maps/".format(name, map_name)
            body = map_body(body, map_name, maps[map_name], slug, strict=not draft,
                            page="/_preview/{}/".format(slug) if draft else None)
        posts.append({
            "slug": slug, "title": meta["title"], "date": date, "kind": kind,
            "subtitle": meta.get("subtitle"), "image": meta.get("image"),
            "image_alt": meta.get("image_alt"), "image_caption": meta.get("image_caption"),
            "image_frame": meta.get("image_frame"),
            "map": map_name, "credits": maps[map_name].get("credits") if map_name else None,
            "share_image": (still_url(map_name, first_view(body)) if map_name and first_view(body) else None) or meta.get("image"),
            "body": body.strip(),
            "description": meta.get("subtitle") or (text[:157] + "…" if len(text) > 158 else text),
        })
    posts.sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    return posts


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


# The share card, for every page with no picture of its own; index.html names it too.
CARD = "/og-image.jpg"


def og_image(path=None):
    path = path or CARD
    return '\n    <meta property="og:image" content="{}{}">\n    <meta name="twitter:card" content="summary_large_image">'.format(SITE, esc(path))


def post_page(p, maps):
    url = "{}/writing/{}/".format(SITE, p["slug"])
    out = HEAD.format(title=esc(p["title"]) + " – David A. Valerio", og_title=esc(p["title"]),
                      description=esc(p["description"]), url=url, og_type="article",
                      og_image=og_image(p["share_image"]), favicon=FAVICON, subscribe="/#subscribe" if p["kind"] == "conversation" else "#subscribe",
                      extra_head=map_head(p["map"], maps) if p["map"] else "", body_class=' class="writing"')
    out += '    <main>\n        <article>\n            <header class="post">\n'
    out += '                <p class="meta">{}, <time datetime="{}">{}</time></p>\n'.format(
        KIND_LABEL[p["kind"]], p["date"].isoformat(), p["date"].isoformat())
    out += '                <h1>{}</h1>\n'.format(esc(p["title"]))
    if p["subtitle"]:
        out += '                <p class="subtitle">{}</p>\n'.format(esc(p["subtitle"]))
    out += '            </header>\n'
    if p["image"]:
        out += '            <figure class="feature"><img src="{}" alt="{}">'.format(esc(p["image"]), esc(p["image_alt"]))
        if p["image_caption"]:
            out += '<figcaption>{}</figcaption>'.format(p["image_caption"])
        out += '</figure>\n'
    out += '            <div class="body">\n{}\n            </div>\n        </article>\n'.format(p["body"])
    back = ("/writing/#podcasts", "Podcasts") if p["kind"] == "conversation" else ("/writing/", "Writing")
    form = "" if p["kind"] == "conversation" else SUBSCRIBE + "\n        "
    out += '        <footer class="post">\n        {}<a href="{}">← {}</a>\n        </footer>\n    </main>\n'.format(form, *back)
    return out + FOOT


def notice_page(slug, title, text):
    out = HEAD.format(title=esc(title) + " – David A. Valerio", og_title=esc(title), description=esc(text),
                      url="{}/subscribe/{}/".format(SITE, slug), og_type="website", og_image=og_image(), favicon=FAVICON, subscribe="/#subscribe",
                      extra_head='\n    <meta name="robots" content="noindex">', body_class="")
    out += '    <main>\n        <header class="post">\n            <h1>{}</h1>\n        </header>\n'.format(esc(title))
    out += '        <div class="body">\n            <p>{}</p>\n        </div>\n'.format(esc(text))
    out += '        <footer class="post"><a href="/">← Home</a></footer>\n    </main>\n'
    return out + FOOT


def missing_page():
    """404.html, which GitHub Pages shows for any address that holds nothing."""
    out = HEAD.format(title="Page Not Found – David A. Valerio", og_title="Page Not Found", description="There is no page at this address.",
                      url=SITE + "/404.html", og_type="website", og_image=og_image(), favicon=FAVICON, subscribe="/#subscribe",
                      extra_head='\n    <meta name="robots" content="noindex">', body_class="")
    out += '    <main>\n        <header class="post">\n            <h1>Page Not Found</h1>\n        </header>\n'
    out += ('        <div class="body">\n            <p>There is no page at this address. The <a href="/maps/">maps</a> and the '
            '<a href="/writing/">writing</a> are each listed in full.</p>\n        </div>\n')
    out += '        <footer class="post"><a href="/">← Home</a></footer>\n    </main>\n'
    return out + FOOT


def offline(p):
    """A piece's body as it reads away from the site (the feed and email), with a map's
    credits once, at the end."""
    body = re.sub(r'\s*<(div|span) class="map-credits">.*?</\1>', "", p["body"], flags=re.S)
    if p.get("credits"):
        body += '\n<div class="map-credits">{}</div>'.format(md(p["credits"]))
    return body


# Maps

STEP = re.compile(r'<div class="map-step" data-view="([^"]+)">\n?(.*?)</div>', re.S)
EMBED = re.compile(r'<div class="map-embed" data-view="([^"]+)">\n?(.*?)</div>', re.S)
STILL_SIZE = (1200, 800)


def load_maps():
    maps = {}
    if os.path.isdir(MAP_SRC):
        for name in sorted(os.listdir(MAP_SRC)):
            if name.endswith(".yaml"):
                m = yaml.safe_load(open(os.path.join(MAP_SRC, name), encoding="utf-8"))
                d = m["date"]
                m["date"] = d if isinstance(d, datetime.date) else datetime.date.fromisoformat(str(d))
                m["revised"] = revised(name[:-5], m["date"])
                maps[name[:-5]] = m
    return maps


def revised(name, published):
    """The day a map last changed, from its own files (definition, tile script, tiles, stills, image, model; not its
    generated page): today while any of them has uncommitted changes, otherwise the date of the last commit to touch
    them. None when that is not after the published date, or when git cannot say."""
    paths = ["_writing/maps/{}.yaml".format(name), "_writing/maps/{}/tiles.py".format(name), "maps/{}".format(name),
             ":(exclude)maps/{}/index.html".format(name)]
    git = lambda *a: subprocess.run(["git", "-C", ROOT, *a, "--", *paths], capture_output=True, text=True)
    try:
        status = git("status", "--porcelain")
        if status.returncode:
            return None
        if status.stdout.strip():
            day = datetime.date.today()
        else:
            last = git("log", "-1", "--format=%cs").stdout.strip()
            day = datetime.date.fromisoformat(last) if last else None
    except (OSError, ValueError):
        return None
    return day if day and day > published else None


def still_url(map_name, view):
    return "/maps/{}/stills/{}.jpg".format(map_name, view)


def opening_picture(name, m):
    """A map as its page opens, and its alt text: the still of its opening view, a model's still, or a print map's image.
    It is the picture on the map's tile, on its share card and in its email."""
    if "views" in m:
        return still_url(name, m["start"]), m["views"][m["start"]].get("alt")
    if m.get("model"):
        return still_url(name, "model"), m.get("model_alt") or m.get("alt")
    return "/maps/{}/{}".format(name, m["image"]), m.get("alt")


def first_view(body):
    m = re.search(r'data-view="([^"]+)"', body)
    return m.group(1) if m else None


def still(map_name, m, view, strict, link=None, caption=None, fallback=False):
    """The image of one view, which is all a reader sees without the live map:
    in email, in the feed, in print, and with JavaScript off. Its inline styles
    are the ones an email client needs."""
    assert view in m.get("views", {}), "map {} has no view named {}".format(map_name, view)
    path = os.path.join(ROOT, still_url(map_name, view).lstrip("/"))
    if not os.path.exists(path):
        assert not strict, "missing still {} (run _writing/stills.mjs {})".format(path, map_name)
        print("note: still not made yet:", still_url(map_name, view))
    v = m["views"][view]
    img = '<img src="{}" alt="{}" width="{}" height="{}" style="display: block; width: 100%; max-width: 100%; height: auto;">'.format(
        still_url(map_name, view), esc(v.get("alt")), STILL_SIZE[0], STILL_SIZE[1])
    if fallback:
        img = img.replace('<img ', '<img loading="lazy" ', 1)
    if link:
        img = '<a href="{}">{}</a>'.format(link, img)
    caption = caption if caption is not None else esc(v.get("caption", ""))
    cap = "<figcaption>{}</figcaption>".format(caption) if caption else ""
    return '<figure class="still" style="margin: 1.6em 0;">{}{}</figure>'.format(img, cap)


def map_body(body, map_name, m, slug, strict, page=None):
    """Group consecutive map steps around one pinned map, give each change of
    view a still and an anchor, and turn embeds into maps with stills. A step
    holds plain prose: a fenced div or code block inside one would end it early."""
    page = page or "/writing/{}/".format(slug)
    out, pos, group, anchors = [], 0, [], {}
    credits = '<div class="map-credits">{}</div>'.format(md(m["credits"])) if m.get("credits") else ""

    def flush():
        if not group:
            return
        html_steps, previous = [], None
        for view, inner in group:
            ident, fig = "", ""
            if view != previous:
                anchors[view] = anchors.get(view, 0) + 1
                anchor = "view-" + view + ("-{}".format(anchors[view]) if anchors[view] > 1 else "")
                ident = ' id="{}"'.format(anchor)
                fig = still(map_name, m, view, strict, link=page + "#" + anchor)
            html_steps.append('<section class="map-step" data-view="{}"{}>\n{}{}</section>'.format(view, ident, fig, inner))
            previous = view
        out.append('<div class="scrolly" data-map="{}">\n<div class="map-stage"></div>\n<div class="steps">\n{}\n</div>\n</div>\n{}'.format(
            map_name, "\n".join(html_steps), credits))
        group.clear()

    for match in STEP.finditer(body):
        between = body[pos:match.start()]
        if group and between.strip():
            flush()
        if between.strip() or not group:
            out.append(between)
        group.append((match.group(1), match.group(2)))
        pos = match.end()
    flush()
    out.append(body[pos:])
    body = "".join(out)
    def embed(e):
        view, caption = e.group(1), e.group(2).strip()
        img = still(map_name, m, view, strict, caption="")
        img = img.replace('<figure class="still" style="margin: 1.6em 0;">', '<div class="still">').replace("</figure>", "</div>")
        credit = '<span class="map-credits">{}</span>'.format(md_inline(m["credits"])) if m.get("credits") else ""
        cap = " ".join(x for x in (re.sub(r"</?p>", "", caption), credit) if x)
        cap = "<figcaption>{}</figcaption>".format(cap) if cap else ""
        return '<figure style="margin: 1.6em 0;"><div class="map-embed" data-map="{}" data-view="{}">{}</div>{}</figure>'.format(
            map_name, view, img, cap)

    body = EMBED.sub(embed, body)
    note = '<p class="map-note"><em>This piece is told with maps. <a href="{}">Read it on davalerio.com</a> to explore them.</em></p>\n'.format(page)
    return note + body


def map_head(map_name, maps):
    data = json.dumps({k: maps[map_name][k] for k in ("start", "bounds", "minzoom", "exaggeration", "sources", "layers", "labels", "names", "views", "popup", "timeline", "pictures", "moves", "picture")
                       if k in maps[map_name]}, separators=(",", ":"))
    return (SANS +
            '\n    <link rel="modulepreload" href="/maps/lib/maplibre-gl.mjs">'
            '\n    <link rel="stylesheet" href="/maps/lib/maplibre-gl.css">\n    <link rel="stylesheet" href="{}">'
            '\n    <script src="/maps/lib/pmtiles.js" defer></script>\n    <script type="module" src="{}"></script>'
            '\n    <script type="application/json" id="map-def-{}">{}</script>').format(
                asset("/maps/map.css"), asset("/maps/map.js"), map_name, data.replace("</", "<\\/"))


def legend(groups, shown=None):
    """The key beneath a map page's map: groups of swatches, each a fill, a dot or a line
    (`shape`, with `dash` dashed or dotted), a ring (with an optional `fill`) or a target (a ring round a dot),
    coloured with a hex value or a --map token. An item that names `layers` is in the key only while the view on
    screen shows one of them. Start with the opening view; map.js updates the same items for later views."""
    def visible(item):
        return shown is None or not item.get("layers") or not shown.isdisjoint(item["layers"])

    css = lambda c: "var({})".format(c) if c.startswith("--") else c
    out = '        <div class="map-legend">\n'
    for g in groups:
        out += '            <div{}>\n'.format("" if any(map(visible, g["items"])) else " hidden")
        if g.get("heading"):
            out += '                <h3>{}</h3>\n'.format(esc(g["heading"]))
        out += '                <ul>\n'
        for item in g["items"]:
            color = item["color"]
            color = "var({})".format(color) if color.startswith("--") else color
            shape = item.get("shape", "fill")
            cls = "swatch" + ("" if shape == "fill" else " " + shape) + (" " + item["dash"] if item.get("dash") else "")
            if shape == "line":
                style = "border-top-color: {}".format(color) + ("; border-top-width: {}px".format(round(item["weight"] * 2, 1)) if item.get("weight") else "")
            elif shape == "ring":
                style = "border-color: {}; background: {}".format(color, css(item.get("fill", "--paper")))
            elif shape == "target":
                style = "border-color: {0}; background: radial-gradient(circle, {0} 0 32%, var(--paper) 36%)".format(color)
            else:
                style = "background: {}".format(color)
            code = '<span class="code">{}</span>'.format(esc(item["code"])) if item.get("code") else ""
            attrs = ' data-layers="{}"'.format(esc(" ".join(item["layers"]))) if item.get("layers") else ""
            if not visible(item):
                attrs += " hidden"
            out += '                    <li{}><span class="{}" style="{}"></span>{}<span>{}</span></li>\n'.format(
                attrs, cls, style, code, esc(item["label"]))
        out += '                </ul>\n            </div>\n'
    return out + '        </div>\n'


CODE_URL = "https://github.com/davidavalerio/davalerio.com/tree/main/_writing/maps/"


def downloads(name, m):
    """Beneath a map page's credits, in the column beside the map or model where it has a key, a headed section each, Code and then Data: the data compiled for it (`data`: a list of
    `label`, `files` in maps/<name>/, each file linked by its format, and an optional markdown `note`, such as where
    it was drawn from), and the code that builds it, when the map has a folder of its own in _writing/maps/."""
    code, data = [], []
    if os.path.isdir(os.path.join(MAP_SRC, name)):
        code.append('<a href="{}{}">Code available here</a>, free to reuse'.format(CODE_URL, name))    # the license is in the repo
    if m.get("data"):
        sets = ['{} ({}){}'.format(esc(d["label"]), ", ".join('<a href="/maps/{}/{}">{}</a>'.format(
            name, f, f.rsplit(".", 1)[-1].upper().replace("GEOJSON", "GeoJSON")) for f in d["files"]),
            ", " + md_inline(d["note"]) if d.get("note") else "") for d in m["data"]]
        listed = sets[0] if len(sets) == 1 else ", ".join(sets[:-1]) + " and " + sets[-1]
        data.append('Download the data: {}, free to reuse with credit (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)'.format(listed))
    return "".join('            <div class="map-downloads">\n                <h3>{}</h3>\n                <ul>\n{}                </ul>\n            </div>\n'.format(
            heading, "".join('                    <li>{}</li>\n'.format(l) for l in lines)) for heading, lines in (("Code", code), ("Data", data)) if lines)

def about(m):
    """A map's note, beneath the map, set as an essay is: one column of an essay's width and type, centred on the
    page, holding whatever the markdown says (paragraphs, headings, lists, quotations, links)."""
    if not m.get("note"):
        return ""
    return '        <div class="body map-about">\n{}\n        </div>\n'.format(md(m["note"]))


def map_page(name, m):
    url = "{}/maps/{}/".format(SITE, name)
    interactive = "views" in m
    head = map_head(name, {name: m}) if interactive else SANS + '\n    <link rel="stylesheet" href="{}">'.format(asset("/maps/map.css"))
    if m.get("model"):
        head += ('\n    <link rel="modulepreload" href="/maps/lib/three.module.min.js">'
                 '\n    <link rel="modulepreload" href="/maps/lib/OrbitControls.js">'
                 '\n    <script type="module" src="{}"></script>').format(asset("/maps/model.js"))
    early = m["model"] + "/model.json" if m.get("model") else m.get("names")
    if early:
        head += '\n    <link rel="preload" as="fetch" crossorigin href="/maps/{}/{}">'.format(name, esc(early))
    if interactive or m.get("model"):
        # The map can draw behind the scenes, but the page only appears with settled fonts.
        # Keep the fallback out of sight through a dynamic import, including a failed import.
        head += """
    <script>
        const root = document.documentElement;
        root.classList.add('map-loading');
        document.addEventListener('DOMContentLoaded', async () => {
            await Promise.allSettled([window.mapFonts, window.mapEngine]);
            root.classList.remove('map-loading');
        });
        window.mapFonts = Promise.allSettled([
            document.fonts.load('600 16px "Source Serif 4"', 'A'),
            document.fonts.load('400 16px "Source Sans 3"', 'A')
        ]).then(() => root.classList.remove('map-typesetting'));
        root.classList.add('map-typesetting');
    </script>"""
    out = HEAD.format(title=esc(m["title"]) + " – David A. Valerio", og_title=esc(m["title"]),
                      description=esc(opening(md_plain(m.get("note")))), url=url, og_type="article", og_image=og_image(opening_picture(name, m)[0]),
                      favicon=FAVICON, subscribe="#subscribe", extra_head=head, body_class=' class="wide"')
    out += '    <main>\n        <header class="post">\n'
    rev = ', Revised <time datetime="{0}">{0}</time>'.format(m["revised"].isoformat()) if m.get("revised") else ""
    out += '            <p class="meta">Map, <time datetime="{0}">{0}</time>{1}</p>\n'.format(m["date"].isoformat(), rev)
    out += '            <h1>{}</h1>\n'.format(esc(m["title"]))
    out += '        </header>\n'
    keyed = False
    if interactive:
        # Views that name a preset get a button each above the map: it shows that view's layers, the camera left alone.
        # A timeline's views are cuts in order, and its bar goes beneath the map: Previous, the cuts and Next
        # in one row, then on a row of their own Play and its `scales` (each a label, a centre and a zoom), a button apiece
        # that moves the camera and leaves the cut alone.
        presets = [(k, v["preset"]) for k, v in m["views"].items() if v.get("preset")]
        bar = ""
        if len(presets) > 1:
            buttons = "".join(
                '<button type="button" data-view="{}" aria-pressed="{}">{}</button>'.format(k, "true" if k == m["start"] else "false", esc(label))
                for k, label in presets)
            if m.get("timeline"):
                buttons = ('<button type="button" class="step" data-step="-1">Previous</button><span class="now">{}</span>'.format(esc(m["views"][m["start"]]["preset"])) + buttons +
                           '<button type="button" class="step" data-step="1">Next</button><span class="break"></span><button type="button" class="play">Play</button>')
                buttons += "".join('<button type="button" class="scale" data-center="{},{}" data-zoom="{}"{}>{}</button>'.format(
                    s["center"][0], s["center"][1], s["zoom"], ' data-fit="{}"'.format(s["fit"]) if s.get("fit") else "", esc(s["label"])) for s in m.get("scales", []))
                if any((l.get("metadata") or {}).get("cuts") for l in m["layers"]):      # dated pictures lie under its cuts
                    buttons += '<button type="button" class="imagery" aria-pressed="true">Imagery</button>'
            else:
                # Pictures the reader chooses among (raster layers with `picture`, its button's label) take a row of their own.
                chosen = [(l["id"], l["metadata"]["picture"]) for l in m["layers"] if (l.get("metadata") or {}).get("picture")]
                if chosen:
                    buttons += '<span class="break"></span><span class="label">Aerial Photograph</span>' + "".join(
                        '<button type="button" class="picture" data-layer="{}" aria-pressed="{}">{}</button>'.format(
                            i, "true" if i == m.get("picture") else "false", esc(label)) for i, label in chosen)
            bar = '        <div class="map-presets{}" role="group" aria-label="{}" data-map="{}">{}</div>\n'.format(
                " timeline" if m.get("timeline") else "", "Timeline" if m.get("timeline") else "Views", name, buttons)
        under = bool(m.get("timeline") and m.get("legend"))      # a timeline's bar and its cuts' texts go beneath the map
        out += "" if under else bar
        # The map and its key side by side (maps/map.css stacks them on a narrow screen).
        keyed = bool(m.get("legend"))
        out += '        <div class="map-keyed">\n' if keyed else ''
        out += '        <div class="map-full" data-map="{}" data-view="{}">{}</div>\n'.format(
            name, m["start"], still(name, m, m["start"], strict=False, fallback=True).replace(' style="margin: 1.6em 0;"', ""))
        if under:
            # Beneath the map its bar, then what each cut says: the live map shows the current cut's text, and
            # without it (print, no JavaScript) the texts stand in order as the whole account.
            out += bar
            out += '        <div class="map-cuts" data-map="{}">\n{}        </div>\n'.format(name, "".join(
                '            <section data-view="{}"{}>\n                <h3>{}, {}</h3>\n{}\n            </section>\n'.format(
                    k, ' class="on"' if k == m["start"] else "", esc(v["preset"]), esc(v["heading"]), md(v["text"]))
                for k, v in m["views"].items() if v.get("preset")))
        out += about(m)      # in the map's grid when it has a key, so it runs beneath the map and the key together
        if keyed:
            # The key, and beneath it in the same column and the same type the sources and the downloads; the column
            # can scroll beside the map, so it takes a tab stop.
            out += '        <div class="map-side" role="region" tabindex="0" aria-label="Key and Sources">\n'
            out += legend(m["legend"], set(m["views"][m["start"]]["show"]))
            if m.get("credits"):
                out += '            <div class="map-credits">\n                <h3>Sources</h3>\n{}</div>\n'.format(md(m["credits"]))
            out += downloads(name, m) + '        </div>\n        </div>\n'
    else:
        # A model (a turnable stack drawn by maps/model.js) takes the image's place once it draws.
        figure = '<figure class="showpiece"><a href="{0}"><img src="{0}" alt="{1}"{2}></a></figure>'.format(
            "/maps/{}/{}".format(name, m["image"]), esc(m.get("alt")), ' loading="lazy"' if m.get("model") else '')
        if m.get("model"):
            figure = '<div class="model-view" data-model="/maps/{}/{}/">{}</div>'.format(name, m["model"], figure)
        out += '        {}\n'.format(figure) + about(m)
    if m.get("legend") and not interactive:
        out += legend(m["legend"])
    if not (interactive and keyed):
        if m.get("credits"):
            out += '        <div class="map-credits">{}</div>\n'.format(md(m["credits"]))
        out += downloads(name, m)
    out += '        <footer class="post">\n        {}\n        <a href="/maps/">← Maps</a>\n        </footer>\n    </main>\n'.format(SUBSCRIBE)
    return out + FOOT


# The homepage's Maps tiles and featured Writing each sit between their own markers in index.html.
MARKERS = {name: ("<!-- {}:start (generated by _writing/build.py — do not edit by hand) -->".format(name),
                  "<!-- {}:end -->".format(name)) for name in ("maps", "writing")}


def map_tiles(maps, shown=None, lead=False):
    """Every map with a page as a tile (the picture of how its page opens, its title and date beneath),
    newest first (maps of the same day in the order posts take), and how many there are in all. `shown` keeps
    the newest few, a multiple of three so the three-across grid closes; `lead` gives the newest a row to itself
    when the count is one over a multiple of three, its picture in the first column and its title, date and
    note across the other two."""
    items = sorted(((n, m) for n, m in maps.items() if m.get("page")), key=lambda x: (x[1]["date"], x[0]), reverse=True)
    # A map joins the tiles once its opening still is captured.
    missing = [n for n, m in items if not os.path.exists(os.path.join(ROOT, opening_picture(n, m)[0].lstrip("/")))]
    if missing:
        print("left out of the Maps tiles, no picture of its opening yet (_writing/stills.mjs captures it, unless the map is a print image): " + ", ".join(missing), file=sys.stderr)
    items = [x for x in items if x[0] not in missing]
    total = len(items)
    if shown:
        items = items[:max(3, min(shown, total) // 3 * 3)]

    def tile(i, name, m):
        (image, alt), href = opening_picture(name, m), "/maps/{}/".format(name)
        extra = ' loading="lazy"' if i > 2 else ""
        thumb = '<a class="thumb" href="{}" tabindex="-1"><img src="{}" alt="{}" width="1200" height="800"{}></a>'.format(
            href, esc(image), esc(alt), extra)
        text = '<a href="{0}">{1}</a><time datetime="{2}">{2}</time>'.format(href, esc(m["title"]), m["date"].isoformat())
        # One over a multiple of three: its picture in the first column, its title, date and note across the other two.
        if lead and i == 0 and len(items) % 3 == 1:
            note = '<div class="note">{}</div>'.format(md(m["note"])) if m.get("note") else ""
            return '            <li class="lead">{}<div>{}{}</div></li>\n'.format(thumb, text, note)
        return '            <li>{}{}</li>\n'.format(thumb, text)

    return '        <ul class="tiles">\n' + "".join(tile(i, n, m) for i, (n, m) in enumerate(items)) + '        </ul>\n', total


def featured_picture(p, lazy=False):
    """Use the same file as the post's opening picture or first local illustration."""
    src = p["image"]
    if not src:
        match = re.search(r'<img\b[^>]*?\ssrc="(/writing/files/[^"]+)"', p["body"])
        src = html.unescape(match[1]) if match else None
    loading = ' loading="lazy"' if lazy else ""
    frame = p.get("image_frame")
    style = ""
    if frame == "contain":
        style = ' style="object-fit:contain;background:var(--paper)"'
    elif frame:
        if not re.fullmatch(r"(?:100|[0-9]{1,2})% (?:100|[0-9]{1,2})%", frame):
            raise ValueError(f"Invalid image_frame for {p['slug']}: {frame}")
        style = f' style="object-position:{frame}"'
    return f'<img src="{esc(src)}" alt=""{style}{loading}>' if src else ""


def featured(posts):
    """David's selections, newest first, as dated tiles on the homepage and Writing page."""
    by_slug = {p["slug"]: p for p in posts}
    with open(os.path.join(HERE, "featured.yaml"), encoding="utf-8") as f:
        slugs = yaml.safe_load(f) or []
    unknown = [s for s in slugs if s not in by_slug]
    if unknown:
        sys.exit("_writing/featured.yaml names no piece: " + ", ".join(unknown))
    return sorted((by_slug[s] for s in slugs), key=lambda p: (p["date"], p["slug"]), reverse=True)


def writing_tiles(posts, lazy=False):
    """One cover, title, optional subtitle, and publication date per piece."""
    out = '        <ul class="tiles">\n'
    for p in posts:
        href, title = "/writing/{}/".format(p["slug"]), esc(p["title"])
        subtitle = esc(p["subtitle"]) if p["subtitle"] else ""
        sub = '<span class="subtitle">{}</span>'.format(subtitle) if subtitle else ""
        picture = featured_picture(p, lazy=lazy)
        cover = f'<span class="thumb">{picture}</span>' if picture else ""
        date = p["date"].isoformat()
        out += (f'            <li><a href="{href}">{cover}{title}{sub}'
                f'<time datetime="{date}">{date}</time></a></li>\n')
    return out + '        </ul>\n'


def homepage_sections(posts, maps):
    """The homepage's two sections: the newest maps as tiles (six, or three while there are fewer than six) and the featured pieces, each heading
    with a link to its full page."""
    tiles, _ = map_tiles(maps, shown=6)
    out = {"maps": ('    <section id="maps">\n        <h2 class="heading"><a href="/maps/">Maps</a></h2>\n'
                    '{}    </section>\n').format(tiles)}
    if posts is not None:
        out["writing"] = ('    <section id="writing">\n        <h2 class="heading"><a href="/writing/">Writing</a></h2>\n'
                          '{}    </section>\n').format(writing_tiles(featured(posts)))
    return out


def maps_index(maps):
    """/maps/: every map as a tile."""
    out = HEAD.format(title="Maps – David A. Valerio", og_title="Maps", description="Maps by David A. Valerio.",
                      url=SITE + "/maps/", og_type="website", og_image=og_image(), favicon=FAVICON, subscribe="#subscribe", extra_head="", body_class=' class="index"')
    out += '    <main>\n        <header class="post">\n            <h1>Maps</h1>\n        </header>\n'
    out += map_tiles(maps, lead=True)[0]
    out += '        <footer class="post">\n        {}\n        </footer>\n    </main>\n'.format(SUBSCRIBE)
    return out + FOOT


def writing_index(posts):
    """/writing/: the homepage selection, the remaining essays and papers, then podcasts."""
    selected = featured(posts)
    selected_slugs = {p["slug"] for p in selected}
    remaining = [p for p in posts if p["slug"] not in selected_slugs]

    def row(p):
        # A conversation is listed by its guest's name ("Candice Ammori on ..." becomes "Candice Ammori"),
        # an appearance on another show by the show's name, linked to its episode.
        if p["kind"] == "appearance":
            href, title = p["url"], p["show"]
        else:
            href = "/writing/{}/".format(p["slug"])
            title = p["title"].split(" on ")[0]
        return '            <li><a href="{}">{}</a><time datetime="{}">{}</time></li>\n'.format(
            href, esc(title), p["date"].isoformat(), p["date"].isoformat())

    def section(ident, title, inner):
        return '        <section class="index" id="{}">\n        <h2>{}</h2>\n{}        </section>\n'.format(ident, title, inner)

    def listing(items):
        return '        <ul class="list">\n' + "".join(row(p) for p in items) + '        </ul>\n'

    essays = [p for p in remaining if p["kind"] != "conversation"]
    podcasts = sorted([p for p in remaining if p["kind"] == "conversation"] + appearances(), key=lambda p: p["date"], reverse=True)
    out = HEAD.format(title="Writing – David A. Valerio", og_title="Writing",
                      description="Essays, papers, and conversations by David A. Valerio.", url=SITE + "/writing/",
                      og_type="website", og_image=og_image(), favicon=FAVICON, subscribe="#subscribe", extra_head="", body_class=' class="index"')
    out += '    <main>\n        <header class="post">\n            <h1>Writing</h1>\n        </header>\n'
    out += '        <section class="index" id="featured" aria-label="Featured">\n{}        </section>\n'.format(writing_tiles(selected))
    out += section("essays", "Essays and Papers", writing_tiles(essays, lazy=True))
    out += section("podcasts", "Podcasts", listing(podcasts))
    out += '        <footer class="post">\n        {}\n        </footer>\n    </main>\n'.format(SUBSCRIBE)
    return out + FOOT


def appearances():
    """Episodes of other shows David was a guest on (_writing/appearances.yaml)."""
    path = os.path.join(HERE, "appearances.yaml")
    if not os.path.exists(path):
        return []
    out = []
    for a in yaml.safe_load(open(path, encoding="utf-8")) or []:
        d = a["date"]
        out.append(dict(a, kind="appearance", date=d if isinstance(d, datetime.date) else datetime.date.fromisoformat(str(d))))
    return out


def update_homepage(posts, maps):
    path = os.path.join(ROOT, "index.html")
    page = open(path, encoding="utf-8").read()
    for name, html in homepage_sections(posts, maps).items():
        start, end = MARKERS[name]
        a, b = page.index(start) + len(start), page.index(end)
        page = page[:a] + "\n" + html + "    " + page[b:]
    write(path, page)


def feed(posts):
    items = ""
    for p in posts[:20]:
        url = "{}/writing/{}/".format(SITE, p["slug"])
        body = re.sub(r'(href|src)="/', r'\1="' + SITE + "/", offline(p)).replace("]]>", "]]&gt;")
        stamp = datetime.datetime.combine(p["date"], datetime.time(12), datetime.timezone.utc)
        items += ("    <item>\n      <title>{}</title>\n      <link>{}</link>\n      <guid>{}</guid>\n"
                  "      <pubDate>{}</pubDate>\n      <description>{}</description>\n"
                  "      <content:encoded><![CDATA[{}]]></content:encoded>\n    </item>\n").format(
            esc(p["title"]), url, url, email.utils.format_datetime(stamp), esc(p["description"]), body)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:atom="http://www.w3.org/2005/Atom">\n'
            '  <channel>\n    <title>David A. Valerio – Writing</title>\n    <link>{0}/writing/</link>\n'
            '    <atom:link href="{0}/writing/feed.xml" rel="self" type="application/rss+xml"/>\n'
            '    <description>Essays, papers, and conversations by David A. Valerio.</description>\n'
            '    <language>en</language>\n{1}  </channel>\n</rss>\n').format(SITE, items)


def sitemap(posts, maps):
    urls = [(SITE + "/", posts[0]["date"])]
    urls += [(SITE + "/maps/", None), (SITE + "/writing/", None)]
    urls += [("{}/writing/{}/".format(SITE, p["slug"]), p["date"]) for p in posts]
    urls += [("{}/maps/{}/".format(SITE, n), m.get("revised") or m["date"]) for n, m in sorted(maps.items()) if m.get("page")]
    rows = "".join("  <url><loc>{}</loc>{}</url>\n".format(
        u, "<lastmod>{}</lastmod>".format(d.isoformat()) if d else "") for u, d in urls)
    return '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + rows + '</urlset>\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--drafts", action="store_true", help="also build _writing/drafts/ into _preview/")
    parser.add_argument("--maps-only", action="store_true", help="build only the map pages, the Maps page, their sitemap dates and the homepage's Maps tiles (used by stills.mjs)")
    args = parser.parse_args()
    maps = load_maps()
    if args.maps_only:
        for name, m in maps.items():
            write(os.path.join(MAP_OUT, name, "index.html"), map_page(name, m))
        # the sitemap's map entries take the same dates, without rebuilding the writing
        path = os.path.join(ROOT, "sitemap.xml")
        if os.path.exists(path):
            text = open(path, encoding="utf-8").read()
            for name, m in maps.items():
                if m.get("page"):
                    text = re.sub(r"(<loc>{}/maps/{}/</loc><lastmod>)[0-9-]+(</lastmod>)".format(re.escape(SITE), re.escape(name)),
                                  lambda x: x.group(1) + (m.get("revised") or m["date"]).isoformat() + x.group(2), text)
            write(path, text)
        write(os.path.join(MAP_OUT, "index.html"), maps_index(maps))
        update_homepage(None, maps)
        return
    posts = load(maps)
    for p in posts:
        write(os.path.join(OUT, p["slug"], "index.html"), post_page(p, maps))
    for name, m in maps.items():
        write(os.path.join(MAP_OUT, name, "index.html"), map_page(name, m))
    write(os.path.join(MAP_OUT, "index.html"), maps_index(maps))
    write(os.path.join(OUT, "index.html"), writing_index(posts))
    for slug, (title, text) in NOTICES.items():
        write(os.path.join(ROOT, "subscribe", slug, "index.html"), notice_page(slug, title, text))
    write(os.path.join(ROOT, "404.html"), missing_page())
    update_homepage(posts, maps)
    write(os.path.join(OUT, "feed.xml"), feed(posts))
    write(os.path.join(ROOT, "sitemap.xml"), sitemap(posts, maps))
    print("built {} pieces and {} maps".format(len(posts), len(maps)))
    if args.drafts:
        for p in load(maps, DRAFTS, draft=True):
            write(os.path.join(PREVIEW, p["slug"], "index.html"), post_page(p, maps))
            print("draft: /_preview/{}/".format(p["slug"]))


if __name__ == "__main__":
    main()
