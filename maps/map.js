// Maps on davalerio.com. One module for the three ways a map appears:
//   .scrolly    essay passages that each turn a pinned map to a named view
//   .map-embed  a map set into an essay that readers can explore
//   .map-full   a map page
// Each element names its map (data-map); the page carries that map's
// definition as JSON (script#map-def-<name>), built from _writing/maps/<name>.yaml.
// Without WebGL 2, or if the map fails, the still images already in the page stay.

// The archive indexes need only PMTiles. Fetch them while the larger renderer loads.
const protocol = new pmtiles.Protocol();
const pages = document.querySelectorAll('.map-full[data-map]');
let opening = pages.length > 0;

// GitHub Pages marks every file as changed at each deploy. A browser that kept part of a map's data from before one
// asks for the next part, is sent the whole file, and the reader refuses it; so a request that fails is made
// once more past the browser's kept copy, which a passing network fault gets over too.
class Data extends pmtiles.FetchSource {
    // The opening view asks for many neighbouring tiles at once. Read touching ranges of
    // the same archive and version together, never the gaps between them. Once the map
    // is interactive, each pan or zoom can cancel individual requests as usual.
    pending = [];

    getBytes(offset, length, signal, etag) {
        if (!opening || offset === 0) return this.read(offset, length, signal, etag);
        return new Promise((resolve, reject) => {
            if (!this.pending.length) setTimeout(() => this.flush(), 0);
            this.pending.push({ offset, end: offset + length, signal, etag, resolve, reject });
        });
    }

    flush() {
        const reads = this.pending.splice(0).filter(r => {
            if (!r.signal?.aborted) return true;
            r.reject(r.signal.reason);
            return false;
        }).sort((a, b) => a.offset - b.offset);
        for (let i = 0; i < reads.length;) {
            const first = reads[i], { offset, etag } = first;
            let end = first.end, j = i + 1;
            while (j < reads.length && reads[j].etag === etag && reads[j].offset <= end) {
                end = Math.max(end, reads[j++].end);
            }
            const shared = j > i + 1;
            const result = this.read(offset, end - offset, shared ? undefined : first.signal, etag);
            for (; i < j; i++) {
                const r = reads[i];
                result.then(bytes => {
                    // A worker takes ownership of its buffer. No two tiles may share one.
                    if (r.signal?.aborted) r.reject(r.signal.reason);
                    else r.resolve(shared ? { ...bytes, data: bytes.data.slice(r.offset - offset, r.end - offset) } : bytes);
                }, r.reject);
            }
        }
    }

    async read(offset, length, signal, etag) {
        try {
            return await super.getBytes(offset, length, signal, etag);
        } catch (e) {
            if (signal?.aborted) throw e;
            this.mustReload = true;
            return super.getBytes(offset, length, signal, etag);
        }
    }
}

const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
const params = new URLSearchParams(location.search);
const stillView = params.get('still');

function definition(name) {
    return JSON.parse(document.getElementById('map-def-' + name).textContent);
}

// Replace every "--token" string in a paint block with the page's current value.
function resolve(value, css) {
    if (typeof value === 'string' && value.startsWith('--')) return css.getPropertyValue(value).trim();
    if (Array.isArray(value)) return value.map(v => resolve(v, css));
    if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, resolve(v, css)]));
    return value;
}

function archive(name, source) {
    const url = new URL(source.url, location.origin + '/maps/' + name + '/').href;
    if (!protocol.get(url)) protocol.add(new pmtiles.PMTiles(new Data(url)));
    return protocol.get(url);
}

function style(name, def, css) {
    const sources = {};
    for (const [id, s] of Object.entries(def.sources)) {
        sources[id] = { ...s, url: 'pmtiles://' + archive(name, s).source.getKey() };
    }
    const layers = [{ id: 'paper', type: 'background', paint: { 'background-color': css.getPropertyValue('--paper').trim() } }];
    for (const l of def.layers) {
        layers.push({ ...l, layout: { ...(l.layout || {}), visibility: 'none' }, paint: resolve(l.paint || {}, css) });
    }
    return { version: 8, sources, layers };
}

// Views are framed for a 1200 × 800 map; a narrower or shorter map zooms out to keep
// the framed ground in view across both its width and height, by at most 0.8 zoom levels,
// or by the view's own `fit` when it names one (a close view that must hold its ground on a phone).
function camera(v, el) {
    const fit = el ? Math.log2(Math.min(el.clientWidth / 1200, el.clientHeight / 800)) : 0;
    return { center: v.center, zoom: v.zoom + Math.max(-(v.fit ?? 0.8), Math.min(0, fit)), pitch: v.pitch || 0, bearing: v.bearing || 0 };
}

function makeMap(el, name, opts = {}) {
    const def = definition(name);
    const css = getComputedStyle(document.documentElement);
    const canvas = document.createElement('div');
    canvas.className = 'map-canvas';
    el.prepend(canvas);
    const first = def.views[opts.view || def.start || Object.keys(def.views)[0]];
    const map = new maplibregl.Map({
        container: canvas,
        style: style(name, def, css),
        ...camera(first, el),
        maxBounds: def.bounds ? [[def.bounds[0], def.bounds[1]], [def.bounds[2], def.bounds[3]]] : undefined,
        minZoom: def.minzoom,      // where the map's tiles begin, when its bounds would let a small screen go farther out
        maxPitch: 75,
        attributionControl: false,
        cooperativeGestures: !!opts.cooperative,
        interactive: opts.interactive !== false,
        fadeDuration: 0,
    });
    const labels = {};
    for (const [id, l] of Object.entries(def.labels || {})) {
        const div = document.createElement('div');
        div.className = 'map-label off ' + (l.kind || '');
        div.textContent = l.text;
        labels[id] = new maplibregl.Marker({ element: div, anchor: 'center' }).setLngLat(l.at).addTo(map);
    }
    const dotLayers = def.layers.filter(l => l.type === 'circle').map(l => l.id);
    if (def.labels) {
        const items = Object.entries(def.labels).map(([id, l]) => ({ l, marker: labels[id], el: labels[id].getElement() }));
        const tidy = () => {
            // where a small screen opens much farther out than the view is framed, the names marked `close` wait for the reader to come closer
            const far = map.getZoom() < (def.views[state.current]?.zoom ?? 0) - 1.5;
            for (const it of items) it.el.classList.toggle('far', far && !!it.l.close);
            placeLabels(map, canvas, items, dotLayers);
        };
        document.fonts.ready.then(() => {
            map.on('resize', () => items.forEach(it => (it.w = 0)));      // a name's size can change with the screen's
            ['move', 'resize', 'idle'].forEach(e => map.on(e, tidy));
        }).then(tidy);
    }
    const state = { map, def, labels, current: null, chosen: def.picture || null };
    if (def.layers.some(l => l.metadata?.cuts || l.metadata?.picture)) {
        state.note = document.createElement('div');
        state.note.className = 'map-picture-note';
        canvas.append(state.note);
        map.on('move', () => pictured(state));
    }
    if (def.names) state.named = names(map, canvas, new URL(def.names, location.origin + '/maps/' + name + '/').href, dotLayers);
    if (def.popup && opts.popups) [].concat(def.popup).forEach(p => popups(map, p));
    return state;
}

// Every dot now drawn (the features of the map's circle layers), as [x, y, radius] on the screen.
function dotsOf(map, dotLayers) {
    try {
        return map.queryRenderedFeatures({ layers: dotLayers.filter(id => map.getLayer(id)) }).map(f => {
            const p = map.project(f.geometry.coordinates), paint = f.layer.paint || {};
            return [p.x, p.y, (+paint['circle-radius'] || 5) + (+paint['circle-stroke-width'] || 0)];
        });
    } catch {
        return [];          // the style is still loading: names are placed again once the map is idle
    }
}

const touch = (r, q) => r[0] < q[2] && q[0] < r[2] && r[1] < q[3] && q[1] < r[3];
const covers = (r, [x, y, rad]) => Math.hypot(x - Math.max(r[0], Math.min(x, r[2])), y - Math.max(r[1], Math.min(y, r[3]))) < rad;
// where a name of width w and height h goes when it stands `gap` from the point p on the side [ux, uy]
const beside = (p, w, h, [ux, uy, gap]) => [
    ux > 0.1 ? p.x + ux * gap : ux < -0.1 ? p.x + ux * gap - w : p.x - w / 2,
    uy > 0.1 ? p.y + uy * gap : uy < -0.1 ? p.y + uy * gap - h : p.y - h / 2];
// a label's `anchor` names the side of the name its point is on
const ANCHORED = { left: [1, 0, 5], right: [-1, 0, 5], top: [0, 1, 5], bottom: [0, -1, 5] };

// The labels a definition places by hand (`labels`) keep clear of the map's dots and of one another. A water name
// or any other that is not a town or place stays where it is set. A town or place stays where it is set (centred
// on its point, or beside it on its `anchor` side) while that covers no dot but its own and no other label;
// otherwise it moves to the nearest place around its point that covers neither, on the same side of the point when
// it has an `anchor` and never off the map's edge, and if there is none it stays. A name the map's edge would cut moves the same way.
function placeLabels(map, canvas, items, dotLayers) {
    const z = map.getZoom(), W = canvas.clientWidth, H = canvas.clientHeight, dots = dotsOf(map, dotLayers), placed = [];
    const moves = it => it.l.kind === 'town' || it.l.kind === 'place';
    for (const it of [...items.filter(it => !moves(it)), ...items.filter(moves)]) {
        if (it.el.classList.contains('off') || it.el.classList.contains('far')) continue;
        if (!it.w) {
            it.w = it.el.offsetWidth;
            it.h = it.el.offsetHeight;
        }
        const p = map.project(it.l.at), set = ANCHORED[it.l.anchor] || [0, 0, 0];
        const room = spot => {
            const [x, y] = beside(p, it.w, it.h, spot);
            return [x - 2, y - 1, x + it.w + 2, y + it.h + 1];
        };
        let pick = set;
        if (moves(it)) {
            // While the zoom and dots hold, try the previous position first. A name pinned to one
            // side of its point (a border town's, kept inside its state) never crosses to the other.
            const side = SPOTS.filter(([ux, uy]) => !it.l.anchor || ux * set[0] + uy * set[1] > 0);
            // If the named side falls outside a narrow frame, try directly above or below
            // the point before accepting a clipped label. Keep the preferred side otherwise.
            const edge = room(set);
            const vertical = set[0] && (edge[0] < 0 || edge[2] > W) ? SPOTS.filter(([ux]) => !ux) : [];
            pick = [...(it.spot && it.z === z && it.n === dots.length ? [it.spot] : []), set, ...side, ...vertical].find(spot => {
                const r = room(spot), own = spot === set && it.l.anchor;         // set beside its own dot, a name may touch it
                if (r[0] < 0 || r[1] < 0 || r[2] > W || r[3] > H) return false;      // nor off the map's edge
                return !placed.some(q => touch(r, q)) && !dots.some(d => !(own && Math.hypot(d[0] - p.x, d[1] - p.y) < 2) && covers(r, d));
            }) || set;
        }
        placed.push(room(pick));
        it.spot = pick;
        it.z = z;
        it.n = dots.length;
        let [x, y] = beside(p, it.w, it.h, pick);
        // an eparchy's name stays where it is set, but slides in from the map's side while its point is in view
        if (it.l.kind === 'eparchy' && p.x >= 0 && p.x <= W) x = Math.max(3, Math.min(x, W - it.w - 3));
        const off = [Math.round(x + it.w / 2 - p.x), Math.round(y + it.h / 2 - p.y)];
        if (!it.off || it.off[0] !== off[0] || it.off[1] !== off[1]) it.marker.setOffset(it.off = off);
    }
}

// Names too many to place by hand (a map's `names` file: each a text, a longitude and latitude, a kind and the
// least zoom it shows at, in the order they claim their room) are set as page text like the labels. At every move
// those in view at the zoom are placed in the file's order. A city's name stands off from its point,
// in the nearest place around it that covers none of the map's dots (`dotLayers`, its circle
// layers) and no name already placed; any other name is centred on its point, and shows only where it covers neither.
// A name with no room is left out, and so is one that a label set by hand is showing; names keep clear of those labels.
const AROUND = [[1, 0], [1, -1], [1, 1], [-1, 0], [-1, -1], [-1, 1], [0, -1], [0, 1]].map(([x, y]) => [x / Math.hypot(x, y), y / Math.hypot(x, y)]);
const SPOTS = [9, 15, 22].flatMap(gap => AROUND.map(([x, y]) => [x, y, gap]));

function names(map, canvas, url, dotLayers) {
    const box = document.createElement('div');
    box.className = 'map-names';
    canvas.append(box);
    return Promise.all([fetch(url).then(r => r.json()), document.fonts.ready]).then(([list]) => {
        const items = list.map(([text, lon, lat, kind, zoom, layer]) => ({ text, at: [lon, lat], kind, zoom, layer }));
        const place = () => {
            const z = map.getZoom(), w = canvas.clientWidth, h = canvas.clientHeight;
            const dots = dotsOf(map, dotLayers), at = canvas.getBoundingClientRect();
            const labels = [...canvas.querySelectorAll('.map-label:not(.off, .far)')], set = new Set(labels.map(l => l.textContent));
            const placed = labels.map(l => l.getBoundingClientRect()).map(r => [r.left - at.left - 2, r.top - at.top - 1, r.right - at.left + 2, r.bottom - at.top + 1]);
            const clear = r => r[0] >= 0 && r[2] <= w
                && !placed.some(q => touch(r, q)) && !dots.some(d => covers(r, d));
            for (const it of items) {
                let on = false;
                // a name that names a layer shows only while that layer does
                if (z >= it.zoom && !set.has(it.text) && (!it.layer || map.getLayoutProperty(it.layer, 'visibility') !== 'none')) {
                    const p = map.project(it.at);
                    if (p.x >= 0 && p.x <= w && p.y >= 0 && p.y <= h) {          // a name shows while its point is in view
                        if (!it.el) {
                            it.el = document.createElement('div');
                            it.el.className = 'map-name ' + it.kind;
                            it.el.textContent = it.text;
                            box.append(it.el);
                            it.w = it.el.offsetWidth;
                            it.h = it.el.offsetHeight;
                        }
                        let x, y;
                        if (it.kind === 'city') {
                            // while the zoom holds, the place it held last is tried first, so a name stays put as the map is dragged
                            for (const spot of it.spot && it.z === z ? [it.spot, ...SPOTS] : SPOTS) {
                                const [bx, by] = beside(p, it.w, it.h, spot);
                                const r = [bx - 2, by - 1, bx + it.w + 2, by + it.h + 1];
                                if (r[1] < 0 || r[3] > h || !clear(r)) continue;
                                placed.push(r);
                                it.spot = spot;
                                it.z = z;
                                x = bx;
                                y = by;
                                on = true;
                                break;
                            }
                        } else {
                            x = p.x - it.w / 2;
                            y = p.y - it.h / 2;
                            const r = [x - 3, y - 1, x + it.w + 3, y + it.h + 1];
                            if (x >= 0 && x + it.w <= w && y >= 0 && y + it.h <= h && clear([Math.max(r[0], 0), r[1], Math.min(r[2], w), r[3]])) {
                                placed.push(r);
                                on = true;
                            }
                        }
                        if (on) it.el.style.transform = 'translate(' + Math.round(x) + 'px,' + Math.round(y) + 'px)';
                    }
                }
                if (it.el) it.el.classList.toggle('off', !on);
            }
        };
        map.on('move', place);
        map.on('resize', place);
        map.on('idle', place);
        place();
    }).catch(e => console.warn('map names:', e.message));
}

// Clicking a feature of the named layer shows its title and, as a bulleted list, its lines, each a template of
// {field} names; a line that comes out empty is left out.
function popups(map, { layer, title, lines = [], link }) {
    const fill = (t, p) => t.replace(/\{(\w+)\}/g, (_, k) => p[k] ?? '').replace(/^[\s,·]+|[\s,·]+$/g, '');
    // `layer` may be a list of layers that share one popup (a parish and a mission at one address show together).
    const ids = [].concat(layer);
    ids.forEach(id => map.on('click', id, e => {
        // A click that a popup layer listed earlier has already answered opens no second popup.
        if (e.originalEvent.mapPopup) return;
        e.originalEvent.mapPopup = true;
        // Several features can share a point (two parishes at one address): each gets its own block.
        const box = document.createElement('div');
        const seen = new Set();
        for (const f of ids.length > 1 ? map.queryRenderedFeatures(e.point, { layers: ids }) : e.features) {
            const key = JSON.stringify(f.properties);
            if (seen.has(key)) continue;
            seen.add(key);
            const block = document.createElement('div');
            block.className = 'map-popup-item';
            const list = document.createElement('ul');
            list.className = 'map-popup-lines';
            [[title, 'map-popup-title'], ...lines.map(l => [l, 'map-popup-line'])].forEach(([t, cls]) => {
                // A line given as {text, href} is a link (a website, a phone number), left out when its address comes out empty.
                const text = fill(t.text || t, f.properties);
                const href = t.href && fill(t.href, f.properties);
                if (!text || (t.href && !/^(https?:\/\/|tel:)./.test(href))) return;
                const row = document.createElement(cls === 'map-popup-line' ? 'li' : 'div');
                row.className = cls;
                if (t.href && href.startsWith('tel:')) {
                    // a record with two numbers gets a link for each
                    text.split(/\s*;\s*/).filter(Boolean).forEach((n, i) => {
                        const a = document.createElement('a');
                        a.href = 'tel:' + n.replace(/[^\d+]/g, '');
                        a.textContent = n;
                        row.append(i ? '; ' : '', a);
                    });
                } else if (t.href) {
                    const a = document.createElement('a');
                    Object.assign(a, { href, target: '_blank', rel: 'noopener', textContent: text });
                    row.append(a);
                } else row.textContent = text;
                (cls === 'map-popup-line' ? list : block).append(row);
            });
            if (list.children.length) block.append(list);
            // `link` is a template for an address: the item ends with a Source link to it
            const href = link && fill(link, f.properties);
            if (href && /^https?:\/\//.test(href)) {
                const a = document.createElement('a');
                a.className = 'map-popup-link';
                a.href = href;
                a.target = '_blank';
                a.rel = 'noopener';
                a.textContent = 'Source';
                block.append(a);
            }
            box.append(block);
        }
        // two thirds of a small map at most, so it never runs past the map's side
        const wide = 'min(18rem, ' + Math.floor(map.getContainer().clientWidth * 2 / 3) + 'px)';
        new maplibregl.Popup({ maxWidth: wide }).setLngLat(e.lngLat).setDOMContent(box).addTo(map);
    }));
    ids.forEach(id => {
        map.on('mouseenter', id, () => (map.getCanvas().style.cursor = 'pointer'));
        map.on('mouseleave', id, () => (map.getCanvas().style.cursor = ''));
    });
}

// A picture's note stands in the map's corner, and the map's names are set off from it, while the picture is in
// view: under its cuts, from the zoom its layer begins at, and with some of the ground the definition's `pictures` box names on screen.
function pictured(state) {
    const box = state.def.pictures, b = state.map.getBounds();          // the ground the pictures cover: west, south, east, north
    const on = !!state.picture && state.map.getZoom() >= (state.pictureFrom || 0)
        && (!box || (b.getWest() < box[2] && b.getEast() > box[0] && b.getSouth() < box[3] && b.getNorth() > box[1]));
    if (state.note) state.note.textContent = on ? state.picture : '';
    state.map.getContainer().parentElement.classList.toggle('pictured', on);
}

// The layers, labels and terrain a view shows
function layers(state, v) {
    const { map, def, labels } = state;
    for (const l of def.layers) map.setLayoutProperty(l.id, 'visibility', v.show.includes(l.id) ? 'visible' : 'none');
    if (def.timeline) {
        // A timeline's views are cuts in order: a timed layer draws the features whose first-to-last cuts hold this one.
        const n = Object.values(def.views).indexOf(v) + 1;
        const now = [['<=', ['get', 'first'], n], ['>=', ['get', 'last'], n]];
        for (const l of def.layers) if (l.metadata?.timed) map.setFilter(l.id, ['all', ...(l.filter ? [l.filter] : []), ...now]);
        // A picture (a raster layer with `cuts`, the first and last it lies under) shows under its cuts alone, unless
        // the reader has switched the imagery off, and its note, which dates it, stands in the map's corner.
        let note = '';
        for (const l of def.layers) {
            if (!l.metadata?.cuts) continue;
            const on = v.show.includes(l.id) && !state.plain && n >= l.metadata.cuts[0] && n <= l.metadata.cuts[1];
            map.setLayoutProperty(l.id, 'visibility', on ? 'visible' : 'none');
            if (on) {
                note = l.metadata.note || '';
                state.pictureFrom = l.minzoom || 0;
            }
        }
        state.picture = note;
        pictured(state);
    } else if (def.layers.some(l => l.metadata?.picture)) {
        // Pictures the reader chooses among (raster layers with `picture`, the label of its button): the chosen one
        // lies under every view that shows it, and its note stands in the map's corner.
        let note = '';
        for (const l of def.layers) {
            if (!l.metadata?.picture) continue;
            const on = v.show.includes(l.id) && l.id === state.chosen;
            map.setLayoutProperty(l.id, 'visibility', on ? 'visible' : 'none');
            if (on) {
                note = l.metadata.note || '';
                state.pictureFrom = l.minzoom || 0;
            }
        }
        state.picture = note;
        pictured(state);
    }
    for (const [id, m] of Object.entries(labels)) m.getElement().classList.toggle('off', !v.show.includes(id));
    map.setTerrain(v.terrain ? { source: 'terrain', exaggeration: def.exaggeration || 1 } : null);
    key(state, v);
}

// A map page's key holds what the view on screen shows: an item that names layers is left out while none of them
// is shown, and a group left with no items goes with them.
function key(state, v) {
    const legend = state.map.getContainer().closest('.map-keyed')?.querySelector('.map-legend');
    if (!legend) return;
    for (const li of legend.querySelectorAll('li[data-layers]')) li.hidden = !li.dataset.layers.split(' ').some(id => v.show.includes(id));
    for (const group of legend.children) group.hidden = !group.querySelector('li:not([hidden])');
}

function show(state, viewName, animate) {
    const { map, def } = state;
    const v = def.views[viewName];
    if (!v) return;
    state.current = viewName;
    layers(state, v);
    const cam = camera(v, map.getContainer());
    if (animate && !reduceMotion.matches) map.flyTo({ ...cam, duration: 2200, essential: false });
    else map.jumpTo(cam);
}

// While an essay embed loads, its still stands in the map's box at the scale and centre the map opens at, so the
// hand-over adds ground at the edges at most, never a jump in scale. The still is the view as a 1200 × 800 map
// shows it, held inside the map's bounds as MapLibre holds it (worked out here for a flat view); the live
// map's own opening camera, also held inside its bounds, places it. On screen only: print keeps the still whole.
const mx = lng => (lng + 180) / 360;
const my = lat => {
    const s = Math.sin((lat * Math.PI) / 180);
    return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
};
const lat = y => (Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180) / Math.PI;
function stillCamera(v, b, w, h) {
    let zoom = v.zoom, x = mx(v.center[0]), y = my(v.center[1]);
    if (b) {
        const [x1, x2, y1, y2] = [mx(b[0]), mx(b[2]), my(b[3]), my(b[1])];
        zoom = Math.max(zoom, Math.log2(Math.max(w / (512 * (x2 - x1)), h / (512 * (y2 - y1)))));
        const ws = 512 * 2 ** zoom;
        x = Math.min(Math.max(x, x1 + w / 2 / ws), x2 - w / 2 / ws);
        y = Math.min(Math.max(y, y1 + h / 2 / ws), y2 - h / 2 / ws);
    }
    return { zoom, center: [x * 360 - 180, lat(y)] };
}
function placeStill(el, viewName, map) {
    const fig = el.querySelector('.still'), img = fig?.querySelector('img'), def = definition(el.dataset.map);
    const v = def.views[viewName];
    if (!img || !v) return;
    const w = +img.getAttribute('width'), h = +img.getAttribute('height');
    const cam = stillCamera(v, def.bounds, w, h);
    const s = 2 ** (map.getZoom() - cam.zoom), at = map.project(cam.center);
    fig.style.setProperty('--still-w', w * s + 'px');
    fig.style.setProperty('--still-h', h * s + 'px');
    fig.style.setProperty('--still-x', at.x + 'px');
    fig.style.setProperty('--still-y', at.y + 'px');
    fig.classList.add('placed');
}
const unplaceStill = el => el.querySelector('.still')?.classList.remove('placed');

// A failure before the first drawing restores the still. Later a failed tile leaves only a gap.
function whenDrawn(state, el) {
    state.map.once('idle', async () => {
        if (el.classList.contains('map-full')) {
            opening = false;
            // The data for names and the fonts can arrive after the last tile. Reveal the controls
            // and the drawing together, unless an error has already restored the still.
            await Promise.all([window.mapFonts, document.fonts.ready, state.named]);
            if (!el.classList.contains('live')) return;
            if (stillView) document.documentElement.dataset.still = 'ready';
            else presets(state, el.dataset.map);
        }
        el.classList.add('ready');
    });
    state.map.on('error', e => {
        console.warn('map:', e.error?.message || e);
        if (!e.sourceId && !e.tile) return;
        if (el.classList.contains('ready')) {
            // a chosen photograph that fails is put away, so its date never stands over ground it does not show
            const failed = state.def.layers.find(l => l.id === state.chosen && l.source === e.sourceId);
            if (failed) document.querySelector('button.picture[data-layer="' + failed.id + '"]')?.click();
        } else {
            el.classList.remove('ready', 'live');
            unplaceStill(el);
            state.map.remove();
            el.querySelector('.map-canvas')?.remove();
        }
    });
}

function supported() {
    try {
        return !!document.createElement('canvas').getContext('webgl2');
    } catch {
        return false;
    }
}

function scrolly(el) {
    const name = el.dataset.map;
    const stage = el.querySelector('.map-stage');
    const steps = [...el.querySelectorAll('.map-step')];
    el.classList.add('live');
    const state = makeMap(stage, name, { view: (location.hash && steps.find(s => s.id === location.hash.slice(1)) || steps[0]).dataset.view, interactive: true });
    const { map } = state;
    const handlers = ['dragPan', 'scrollZoom', 'boxZoom', 'dragRotate', 'keyboard', 'doubleClickZoom', 'touchZoomRotate', 'touchPitch'];
    const lock = on => handlers.forEach(h => (on ? map[h].disable() : map[h].enable()));
    lock(true);
    const nav = new maplibregl.NavigationControl({ visualizePitch: true });
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'map-explore';
    button.textContent = 'Explore Map';
    stage.append(button);
    // A link to a passage (#view-…) opens the map on that passage's view.
    const linked = location.hash && steps.find(s => s.id === location.hash.slice(1));
    let active = (linked || steps[0]).dataset.view;
    let ready = false;
    button.addEventListener('click', () => {
        const exploring = el.classList.toggle('exploring');
        button.textContent = exploring ? 'Return to Story' : 'Explore Map';
        lock(!exploring);
        if (exploring) map.addControl(nav, 'top-right');
        else {
            map.removeControl(nav);
            show(state, active, false);
        }
        map.resize();
    });
    // Whatever passage is current when the map finishes loading is the one shown.
    map.once('load', () => {
        ready = true;
        show(state, active, false);
    });
    whenDrawn(state, el);
    // A passage takes over the map as it crosses the middle of the screen, or,
    // on a phone, the middle of the text below the pinned map.
    const seen = new IntersectionObserver(entries => {
        for (const e of entries) {
            if (!e.isIntersecting) continue;
            active = e.target.dataset.view;
            if (ready && !el.classList.contains('exploring') && state.current !== active) show(state, active, true);
        }
    }, { rootMargin: matchMedia('(max-width: 899px)').matches ? '-58% 0px -37% 0px' : '-45% 0px -45% 0px' });
    steps.forEach(s => seen.observe(s));
}

function embed(el) {
    el.classList.add('live');
    const state = makeMap(el, el.dataset.map, { view: el.dataset.view, cooperative: true, popups: true });
    placeStill(el, el.dataset.view, state.map);
    state.map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right');
    state.map.once('load', () => show(state, el.dataset.view, false));
    whenDrawn(state, el);
}

function full(el) {
    const view = stillView || el.dataset.view;
    if (stillView) document.documentElement.classList.add('still-mode');
    el.classList.add('live');
    // On a touch screen the page must still scroll past the map, so moving it takes two fingers.
    const state = makeMap(el, el.dataset.map, { view, interactive: !stillView, cooperative: matchMedia('(pointer: coarse)').matches, popups: !stillView });
    if (!stillView) state.map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right');
    // Turn on the opening layers as soon as the style accepts changes, not after
    // the renderer finishes loading an empty first frame.
    state.map.once('style.load', () => show(state, view, false));
    whenDrawn(state, el);
}

// A map page's preset buttons: each shows its view's layers and labels and leaves the camera where the reader has
// it, unless the definition says `moves: true`, when it also goes to the view's camera.
function presets(state, name) {
    const bar = document.querySelector('.map-presets[data-map="' + name + '"]');
    if (!bar) return;
    bar.classList.add('live');          // shown only once the map can answer them
    const buttons = [...bar.querySelectorAll('button[data-view]')];
    const cuts = document.querySelector('.map-cuts[data-map="' + name + '"]');
    cuts?.classList.add('live');
    buttons.forEach(b => b.addEventListener('click', () => {
        const v = state.def.views[b.dataset.view];
        if (!v) return;
        document.querySelectorAll('.maplibregl-popup-close-button').forEach(x => x.click());      // a popup of a layer about to be hidden
        state.current = b.dataset.view;
        layers(state, v);
        if (state.def.moves && !state.def.timeline) {
            const cam = camera(v, state.map.getContainer());
            if (reduceMotion.matches) state.map.jumpTo(cam);
            else state.map.flyTo({ ...cam, duration: 1600, essential: false });
        }
        buttons.forEach(o => o.setAttribute('aria-pressed', o === b ? 'true' : 'false'));
        // a timeline's column shows what the cut says
        cuts?.querySelectorAll('section').forEach(c => c.classList.toggle('on', c.dataset.view === b.dataset.view));
        const now = bar.querySelector('.now');
        if (now) now.textContent = b.textContent;
    }));
    // A timeline's Previous and Next step through its cuts, stopping at either end, and Play steps on every few
    // seconds until the last. Its scale buttons move the camera and leave the cut as it is.
    const step = d => {
        const next = buttons[buttons.findIndex(o => o.getAttribute('aria-pressed') === 'true') + d];
        next?.click();
        return !!next;
    };
    const play = bar.querySelector('button.play');
    let timer = null;
    const stop = () => {
        clearInterval(timer);
        timer = null;
        if (play) play.textContent = 'Play';
    };
    const last = () => buttons.at(-1).getAttribute('aria-pressed') === 'true';
    bar.querySelectorAll('button.step').forEach(b => b.addEventListener('click', () => {
        stop();
        step(+b.dataset.step);
    }));
    buttons.forEach(b => b.addEventListener('click', e => e.isTrusted && stop()));          // a cut the reader picks ends the play
    play?.addEventListener('click', () => {
        if (timer) return stop();
        if (!step(1)) buttons[0].click();          // from the last cut, play begins again at the first
        play.textContent = 'Pause';
        timer = setInterval(() => (step(1) && !last()) || stop(), 6000);
    });
    // Imagery switches the dated pictures under the cuts off and on.
    bar.querySelector('button.imagery')?.addEventListener('click', e => {
        state.plain = !state.plain;
        e.currentTarget.setAttribute('aria-pressed', state.plain ? 'false' : 'true');
        layers(state, state.def.views[state.current]);
    });
    // A picture's button puts that picture under the views; pressed again, it takes the pictures away.
    const pictures = [...bar.querySelectorAll('button.picture')];
    pictures.forEach(b => b.addEventListener('click', () => {
        state.chosen = state.chosen === b.dataset.layer ? null : b.dataset.layer;
        pictures.forEach(o => o.setAttribute('aria-pressed', o.dataset.layer === state.chosen ? 'true' : 'false'));
        layers(state, state.def.views[state.current]);
    }));
    bar.querySelectorAll('button.scale').forEach(b => b.addEventListener('click', () => {
        const cam = camera({ center: b.dataset.center.split(',').map(Number), zoom: +b.dataset.zoom, fit: b.dataset.fit ? +b.dataset.fit : undefined }, state.map.getContainer());
        if (reduceMotion.matches) state.map.jumpTo(cam);
        else state.map.flyTo({ ...cam, duration: 1600, essential: false });
    }));
}

// A map that cannot start leaves its element as it was built: stills only.
function start(fn) {
    return el => {
        try {
            fn(el);
        } catch (e) {
            console.warn('map:', e.message);
            el.classList.remove('live', 'ready');
            unplaceStill(el);
            el.querySelector('.map-canvas')?.remove();
        }
    };
}

const supportedHere = supported();
if (supportedHere) {
    for (const el of pages) {
        const name = el.dataset.map;
        const def = definition(name);
        const view = def.views[stillView || el.dataset.view];
        if (!view) continue;
        const used = new Set(def.layers.filter(l => view.show.includes(l.id) && !l.metadata?.picture).map(l => l.source));
        if (view.terrain) used.add('terrain');
        for (const id of used) {
            // The archive shares the pending read with the renderer, which handles errors normally.
            if (def.sources[id]) archive(name, def.sources[id]).getHeader().catch(() => {});
        }
    }
}

const maplibregl = await (window.mapEngine = import('./lib/maplibre-gl.mjs'));
if (supportedHere) {
    maplibregl.addProtocol('pmtiles', protocol.tile);
    document.querySelectorAll('.scrolly[data-map]').forEach(start(scrolly));
    document.querySelectorAll('.map-embed[data-map]').forEach(start(embed));
    pages.forEach(start(full));
}
