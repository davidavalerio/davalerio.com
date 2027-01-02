// The essay editor: a private page that shows an essay note from the Obsidian vault as the site
// sets it, edited in place. Every change is written into the note, so the page and Obsidian are
// one file; Publish copies the note into _writing/posts/, rebuilds the site and pushes it live.
//   EDITOR_ESSAYS=<the vault's essay folder> node _writing/editor/editor.mjs [port]
// It answers only requests Tailscale Serve marks as from the mini's owner. Publishing works in a
// checkout of its own (EDITOR_SITE, by default ~/.local/share/editor/site), a git worktree of this
// repo held at origin/main, so a session's branch or uncommitted work here is never touched.
import { createServer } from 'node:http';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { homedir } from 'node:os';
import { basename, dirname, join, normalize, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ROOT, sendFile } from '../serve.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const ESSAYS = process.env.EDITOR_ESSAYS;
const CONVERSATIONS = ESSAYS && join(dirname(ESSAYS), 'Conversations');
const GUEST = 'Conversations/';
const SITE = process.env.EDITOR_SITE || join(homedir(), '.local/share/editor/site');
const PORT = +(process.argv[2] || 8798);
const URL_BASE = 'https://davalerio.com/writing/';
// How a note's markdown is read; POST_MD in _writing/build.py is the same, kept in step.
const MD = 'commonmark+footnotes+fenced_divs+attributes+bracketed_spans+pipe_tables+strikeout+hard_line_breaks';

const run = (cmd, args, opts = {}) => execFileSync(cmd, args, { encoding: 'utf8', maxBuffer: 1 << 28, timeout: 300000, stdio: ['pipe', 'pipe', 'pipe'], ...opts });
const pandoc = (args, input) => run('pandoc', args, { input });
const git = (...args) => run('git', ['-C', SITE, ...args]);
const hash = raw => createHash('sha256').update(raw).digest('hex').slice(0, 16);
const today = () => new Date().toLocaleDateString('en-CA');

class Fail extends Error {
    constructor(status, message, data = {}) {
        super(message);
        this.status = status;
        this.data = data;
    }
}

// --- A note: frontmatter kept as text, so nothing in it is rewritten but the line that changes ---

function split(raw) {
    const m = /^---\n([\s\S]*?\n)?---(\n|$)/.exec(raw);
    return m ? { fm: m[1] || '', body: raw.slice(m[0].length) } : null;
}

function get(fm, key) {
    const m = new RegExp(`^${key}:[ \\t]*(.*)$`, 'm').exec(fm);
    if (!m) return '';
    const v = m[1].trim();
    if (v.startsWith('"')) {
        try { return String(JSON.parse(v)); } catch { return v.slice(1, -1); }
    }
    if (v.startsWith("'")) return v.slice(1, -1).replace(/''/g, "'");
    return v;
}

function scalar(v) {
    const plain = /^[^\s\-?:,[\]{}#&*!|>'"%@`]/.test(v) && v === v.trim() && !/\n|: |:$| #/.test(v)
        && !/^(true|false|null|yes|no|on|off|~|[-+.]?\d[\d.eE_+:-]*)$/i.test(v);
    return plain || /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : JSON.stringify(v);
}

function set(fm, key, value) {
    const line = value === '' ? `${key}:` : `${key}: ${key === 'image_alt' || key === 'picture_alt' ? JSON.stringify(value) : scalar(value)}`;
    const re = new RegExp(`^${key}:.*$`, 'm');
    return re.test(fm) ? fm.replace(re, () => line) : fm + line + '\n';
}

function drop(fm, key) {
    return fm.replace(new RegExp(`^${key}:.*\\n`, 'm'), '');
}

// Keep existing essay addresses. Only guest transcripts get a folder prefix.
function noteNames() {
    const names = dir => readdirSync(dir, { withFileTypes: true })
        .filter(f => f.isFile() && f.name.endsWith('.md') && !f.name.startsWith('.')).map(f => f.name);
    return names(ESSAYS).concat(names(CONVERSATIONS).map(name => GUEST + name));
}

function notePath(name) {
    const guest = typeof name === 'string' && name.startsWith(GUEST);
    const file = guest ? name.slice(GUEST.length) : name;
    if (typeof file !== 'string' || file !== basename(file) || !file.endsWith('.md') || file.startsWith('.')) throw new Fail(400, 'Not a writing note');
    const path = join(guest ? CONVERSATIONS : ESSAYS, file);
    if (!existsSync(path)) throw new Fail(404, 'This note is no longer in the vault under that name');
    return path;
}

function read(name) {
    const raw = readFileSync(notePath(name), 'utf8');
    const parts = split(raw);
    if (!parts) throw new Fail(422, 'This note has no properties block, so the editor cannot open it');
    const meta = Object.fromEntries(['title', 'subtitle', 'status', 'date', 'url'].map(k => [k, get(parts.fm, k)]));
    if (!meta.title) meta.title = basename(name, '.md');
    // Guest notes keep their original date separately from the episode's publication.
    if (name.startsWith(GUEST)) meta.date = get(parts.fm, 'published_date') || meta.date;
    return { name, raw, hash: hash(raw), ...parts, ...meta };
}

const slugOf = note => (new RegExp(`^${URL_BASE}([a-z0-9-]+)/$`).exec(note.url) || [])[1] || '';

const slugify = title => title.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/&/g, ' and ')
    .replace(/['’]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

// A published piece leaves out the images a note carries from elsewhere on the web (the site shows
// only images it holds itself) and Obsidian's own comments (%%…%%); the editor marks both as not shown.
const ELSEWHERE = String.raw`!\[[^\]]*\]\(\s*<?https?:\/\/(?!davalerio\.com\/)[^)\s>]*>?(?:\s+"[^"]*")?\s*\)`;
const forSite = md => md.replace(/%%[\s\S]*?%%/g, '').replace(new RegExp(String.raw`\[\s*${ELSEWHERE}\s*\]\([^)]*\)`, 'g'), '')
    .replace(new RegExp(ELSEWHERE, 'g'), '').replace(/\n[ \t]*\n(\s*\n)+/g, '\n\n');

// --- A note's body as blocks: each top-level piece of markdown with the HTML it becomes ---

const VOID = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr']);

function balance(html) {
    let n = 0;
    for (const m of html.replace(/<!--[\s\S]*?-->/g, '').matchAll(/<(\/?)([a-zA-Z][\w-]*)[^>]*?(\/?)>/g)) {
        if (VOID.has(m[2].toLowerCase()) || m[3]) continue;
        n += m[1] ? -1 : 1;
    }
    return n;
}

function blocks(body) {
    const whole = () => ({ head: '', tail: '', blocks: body.trim() ? [{ src: body, sep: '', html: pandoc(['-f', MD, '-t', 'html', '--wrap=none'], body), whole: true }] : [] });
    const placed = JSON.parse(pandoc(['-f', MD + '+sourcepos', '-t', 'json'], body)).blocks;
    const doc = JSON.parse(pandoc(['-f', MD, '-t', 'json'], body));
    // nothing to show: an empty note, or one holding only what shows nowhere (a definition), kept whole
    if (!placed.length) return body.trim() ? whole() : { head: body, tail: '', blocks: [] };
    const starts = placed.map(b => +(/"data-pos","[^"]*?(\d+):\d+-\d+:\d+"/.exec(JSON.stringify(b)) || [])[1]);
    if (placed.length !== doc.blocks.length || starts.some((s, i) => !s || (i && s <= starts[i - 1]))) return whole();
    const offs = [0];
    for (let i = body.indexOf('\n'); i !== -1; i = body.indexOf('\n', i + 1)) offs.push(i + 1);
    // one rendering of the whole body, a mark set between its blocks to cut it by
    const MARK = '<!--editor-block-->';
    doc.blocks = doc.blocks.flatMap(b => [{ t: 'RawBlock', c: ['html', MARK] }, b]);
    const parts = pandoc(['-f', 'json', '-t', 'html', '--wrap=none'], JSON.stringify(doc)).split(MARK).slice(1).map(p => p.trim());
    if (parts.length !== starts.length) return whole();
    const out = [];
    let sep = '', open = 0;
    starts.forEach((s, i) => {
        const text = body.slice(offs[s - 1], i + 1 < starts.length ? offs[starts[i + 1] - 1] : body.length);
        const trail = /\s*$/.exec(text)[0];
        const src = text.slice(0, text.length - trail.length);
        if (open > 0) {
            // raw HTML left open by the block before (a figure split by a blank line): one block with it
            const last = out[out.length - 1];
            last.src += sep + src;
            last.html += '\n' + parts[i];
        } else out.push({ src, sep, html: parts[i] });
        open = Math.max(0, open + balance(parts[i]));
        sep = trail;
    });
    // source lying above the first block (a definition at the head of the note) belongs with that block
    let head = body.slice(0, offs[starts[0] - 1]);
    if (head.trim()) {
        out[0].src = head + out[0].src;
        head = '';
    }
    for (const b of out) {
        // a link or footnote definition rides in the source of the block beside it and shows nowhere, and an
        // Obsidian comment is not published: such a block is kept as typed, never written again by the page
        if (/^ {0,3}\[[^\]]+\]:/m.test(b.src) || /%%/.test(b.src)) b.lock = true;
        if (/%%/.test(b.src)) b.off = true;
    }
    // the notes Pandoc gathers at the foot come after the last block: shown, and no part of it
    const last = out[out.length - 1], foot = last.html.search(/<(section|aside)[^>]*\bfootnotes\b/);
    if (foot !== -1) {
        out.push({ src: '', sep: '', html: last.html.slice(foot), lock: true });
        last.html = last.html.slice(0, foot).trim();
    }
    return { head, tail: sep, blocks: out };
}

// --- The site: a checkout held at origin/main, read for what is live and built from to publish ---

function refresh() {
    if (resolve(SITE) === resolve(ROOT)) throw new Error('EDITOR_SITE must be a checkout of its own, not this one');
    if (!existsSync(SITE)) {
        mkdirSync(dirname(SITE), { recursive: true });
        run('git', ['-C', ROOT, 'fetch', 'origin', 'main']);
        run('git', ['-C', ROOT, 'worktree', 'add', '--detach', SITE, 'origin/main']);
    }
    git('fetch', 'origin', 'main');
    git('checkout', '--detach', '-f', 'origin/main');
    git('clean', '-fdq');
}

function post(slug) {
    for (const ext of ['.md', '.html']) {
        const path = join(SITE, '_writing/posts', slug + ext);
        if (existsSync(path)) return { path, ext, ...split(readFileSync(path, 'utf8')) };
    }
    return null;
}

const plain = html => pandoc(['-f', 'html', '-t', 'plain', '--wrap=none'], html).replace(/\s+/g, ' ').trim();

// Whether a published note still reads as its live page does: 'live', 'changed', or '' when unpublished.
function live(note) {
    const slug = slugOf(note);
    if (!slug) return '';
    try {
        const p = post(slug);
        if (!p || get(p.fm, 'title') !== note.title || get(p.fm, 'subtitle') !== note.subtitle) return 'changed';
        const picture = pictureOf(note);
        if (get(p.fm, 'image') !== pictureURL(picture.file) || get(p.fm, 'image_alt') !== picture.alt) return 'changed';
        if (p.ext === '.md') return p.body === forSite(note.body) ? 'live' : 'changed';
        return plain(p.body) === plain(pandoc(['-f', MD, '-t', 'html', '--wrap=none'], forSite(note.body))) ? 'live' : 'changed';
    } catch {
        return 'changed';
    }
}

// A picture stays in the vault until this particular note is published.
const pictures = join(ESSAYS, 'Pictures');
const isPicture = file => typeof file === 'string' && /^opening-[a-f0-9]{16}\.webp$/.test(file);
const pictureURL = file => file ? '/writing/files/' + file : '';

function upload(bytes) {
    let data;
    try {
        data = run('uv', ['run', join(HERE, 'picture.py')], { input: bytes, encoding: null, timeout: 30000 });
    } catch {
        throw new Fail(422, 'Could not prepare this picture. Use a JPEG, PNG, WebP, HEIC, or AVIF up to 64 megapixels.');
    }
    const file = 'opening-' + hash(data) + '.webp';
    mkdirSync(pictures, { recursive: true, mode: 0o700 });
    const path = join(pictures, file);
    if (!existsSync(path)) writeFileSync(path, data, { flag: 'wx', mode: 0o600 });
    return { file };
}

function pictureOf(n) {
    const file = get(n.fm, 'top_picture');
    if (file && !isPicture(file)) throw new Fail(422, 'This top picture has an invalid name.');
    return { file, alt: get(n.fm, 'picture_alt') };
}

// --- What the page asks for ---

function canTrash(n) {
    return !n.name.startsWith(GUEST) && (n.status === 'draft' || n.status === 'idea') && !n.url;
}

function trash({ name, hash: seen }) {
    // Only a regular essay file, still the same note the list showed. Never trash a folder or link.
    if (!noteNames().includes(name)) throw new Fail(404, 'Note not found. Reload the list.');
    const n = read(name);
    if (!canTrash(n)) throw new Fail(403, 'Only unpublished drafts and ideas can be deleted.');
    if (n.hash !== seen) throw new Fail(409, 'This note changed. Reload the list before deleting it.');
    const file = notePath(name);
    try {
        run('/usr/bin/trash', [file]);
    } catch {
        throw new Fail(500, 'Could not move the Strata note to the Trash.');
    }
    if (existsSync(file)) throw new Fail(500, 'The note is still in Strata. Reload the list.');
    return { trashed: true };
}

function list() {
    return noteNames().map(name => {
        try {
            const n = read(name);
            return { name, title: n.title, subtitle: n.subtitle, status: n.status, date: n.date, trashHash: canTrash(n) ? n.hash : undefined, words: (n.body.match(/\S+/g) || []).length };
        } catch {
            return { name, title: basename(name, '.md'), subtitle: '', status: '', date: '', words: 0 };
        }
    });
}

function open(name) {
    const n = read(name);
    const slug = slugOf(n);
    const kind = slug && get(post(slug)?.fm || '', 'kind');
    return { name, hash: n.hash, kind: kind || 'essay', title: n.title, subtitle: n.subtitle, status: n.status, date: n.date, url: n.url, live: live(n), picture: pictureOf(n), ...blocks(n.body) };
}

function save({ name, hash: seen, title, subtitle, body, force, rename, picture }) {
    const n = read(name);
    if (n.hash !== seen && !force) throw new Fail(409, 'This note changed in Obsidian');
    if (typeof body !== 'string' || typeof title !== 'string' || typeof subtitle !== 'string') throw new Fail(400, 'Nothing to save');
    title = title.trim() || n.title;
    let fm = n.fm;
    if (title !== n.title) fm = set(fm, 'title', title);
    if (subtitle.trim() !== n.subtitle) fm = set(fm, 'subtitle', subtitle.trim());
    if (picture !== undefined) {
        if (!picture || typeof picture.alt !== 'string' || (picture.file !== '' && !isPicture(picture.file))) throw new Fail(400, 'Invalid picture');
        if (picture.file && picture.file !== get(fm, 'top_picture') && !existsSync(join(pictures, picture.file))) {
            throw new Fail(422, 'The picture is missing. Choose it again.');
        }
        fm = picture.file ? set(fm, 'top_picture', picture.file) : drop(fm, 'top_picture');
        const alt = picture.file && picture.alt.trim();
        fm = alt ? set(fm, 'picture_alt', alt) : drop(fm, 'picture_alt');
    }
    const raw = `---\n${fm}---\n${body}`;
    let path = notePath(name);
    writeFileSync(path, raw);
    // the vault keeps a note's title in its file name too; the page asks once the title is settled
    const renamed = title.replace(/[/\\:]/g, '-').trim() + '.md';
    const folder = dirname(path);
    if (rename && renamed !== basename(name) && !renamed.startsWith('.') && !readdirSync(folder).some(f => f.toLowerCase() === renamed.toLowerCase())) {
        renameSync(path, join(folder, renamed));
        name = join(dirname(name), renamed);
    }
    const now = read(name);
    return { name, hash: now.hash, live: live(now) };
}

function publish({ name, hash: seen }) {
    let n = read(name);
    if (n.hash !== seen) throw new Fail(409, 'This note changed in Obsidian');
    const text = forSite(n.body);
    if (!text.trim()) throw new Fail(422, 'There is no text to publish yet');
    const link = /!?\[\[[^\]]*\]\]/.exec(text);
    if (link) throw new Fail(422, `This note has an Obsidian link or embed, which the site cannot show: ${link[0]}`);
    if (get(n.fm, 'map')) throw new Fail(422, 'A piece with a map is published from a session, not from here');
    refresh();
    // every image the page would show has to be one the site holds, however the note writes it
    const page = pandoc(['-f', MD, '-t', 'html', '--wrap=none'], text);
    const sources = [...page.matchAll(/<img\b[^>]*?\ssrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/gi)].map(m => m[1] ?? m[2] ?? m[3]);
    if (sources.length !== (page.match(/<img\b/gi) || []).length) throw new Fail(422, 'This note has an image written in a way the editor cannot check');
    for (const given of sources) {
        const src = given.replace(/&amp;/g, '&').replace(/^https:\/\/davalerio\.com(?=\/)/, '').split(/[?#]/)[0];
        let held = false;
        try { held = src.startsWith('/') && !src.includes('..') && existsSync(join(SITE, decodeURIComponent(src))); } catch {}
        if (!held) throw new Fail(422, `This image is not on the site: ${given}`);
    }
    let slug = slugOf(n);
    const twin = slug && noteNames().find(f => f !== name && get(split(readFileSync(notePath(f), 'utf8'))?.fm || '', 'url') === n.url);
    if (twin) throw new Fail(422, `Another note carries this piece's address: ${twin.slice(0, -3)}`);
    const old = slug && post(slug);
    if (slug && !old) throw new Fail(422, `The site has no piece at /writing/${slug}/ to update`);
    if (name.startsWith(GUEST) && (!old || get(old.fm, 'kind') !== 'conversation')) {
        throw new Fail(422, 'This transcript needs the address of its published conversation');
    }
    if (!slug) {
        slug = slugify(n.title);
        if (!slug) throw new Fail(422, 'The title has nothing to make a web address from');
        if (post(slug)) throw new Fail(422, `Another piece is already published at /writing/${slug}/`);
    }
    const date = old ? get(old.fm, 'date').slice(0, 10) : today();
    let fm = old ? set(old.fm, 'title', n.title) : `title: ${scalar(n.title)}\ndate: '${date}'\nkind: essay\n`;
    fm = n.subtitle ? set(fm, 'subtitle', n.subtitle) : drop(fm, 'subtitle');
    const { file, alt } = pictureOf(n);
    const previous = get(fm, 'image');
    if (previous && !isPicture(previous.replace(/^\/writing\/files\//, ''))) {
        throw new Fail(422, 'This piece has a custom opening picture. Its credits need to be preserved outside the editor.');
    }
    if (previous !== pictureURL(file)) {
        fm = drop(drop(fm, 'image_caption'), 'image_frame');
    }
    if (file) {
        const path = join(pictures, file);
        if (!existsSync(path)) throw new Fail(422, 'The picture is missing. Choose it again.');
        const bytes = readFileSync(path);
        if (file !== 'opening-' + hash(bytes) + '.webp') throw new Fail(422, 'The picture changed. Choose it again.');
        writeFileSync(join(SITE, 'writing/files', file), bytes);
        fm = set(fm, 'image', pictureURL(file));
    } else fm = drop(fm, 'image');
    fm = alt ? set(fm, 'image_alt', alt) : drop(fm, 'image_alt');
    if (old) rmSync(old.path);
    writeFileSync(join(SITE, '_writing/posts', slug + '.md'), `---\n${fm}---\n${text}`);
    try {
        run('uv', ['run', '--no-project', '--with', 'pyyaml', 'python3', '_writing/build.py'], { cwd: SITE });
        git('add', '-A');
        if (git('status', '--porcelain').trim()) {
            git('commit', '-q', '-m', `${old ? 'Update' : 'Publish'} ${n.title}`);
            git('push', '-q', 'origin', 'HEAD:main');
        }
    } catch (e) {
        try { refresh(); } catch {}
        throw new Fail(500, `Publishing failed, and nothing went live: ${String(e.stderr || e.message).trim().split('\n').slice(-3).join(' ')}`);
    }
    // the note as it stands now, in case it was changed while the site was building
    n = read(name);
    let note = set(set(n.fm, 'status', 'published'), 'url', `${URL_BASE}${slug}/`);
    if (name.startsWith(GUEST)) note = set(note, 'published_date', date);
    else if (n.date !== date) note = set(note, 'date', date);
    writeFileSync(notePath(name), `---\n${note}---\n${n.body}`);
    n = read(name);
    return { hash: n.hash, status: n.status, date: n.date, url: n.url, live: live(n) };
}

// --- The server ---

const OWNER = (() => {
    const d = JSON.parse(run('tailscale', ['status', '--json']));
    return d.User[String(d.Self.UserID)].LoginName;
})();

function json(res, status, data) {
    res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }).end(JSON.stringify(data));
}

function body(req, binary = false) {
    return new Promise((ok, fail) => {
        const chunks = [];
        let size = 0;
        req.on('data', c => {
            if ((size += c.length) > (binary ? 32 : 16) * 1024 ** 2) {
                fail(new Fail(413, binary ? 'Choose a picture under 32 MB.' : 'Note too large'));
            } else chunks.push(c);
        });
        req.on('end', () => { try { ok(binary ? Buffer.concat(chunks) : JSON.parse(Buffer.concat(chunks).toString('utf8'))); } catch { fail(new Fail(400, 'Not understood')); } });
        req.on('error', fail);
    });
}

if (!ESSAYS || !existsSync(ESSAYS) || !existsSync(CONVERSATIONS)) {
    console.error('EDITOR_ESSAYS must name the Essays folder beside Conversations');
    process.exit(1);
}
// the log says at each start whether this process can reach GitHub to publish
try {
    refresh();
    git('push', '--dry-run', '-q', 'origin', 'HEAD:main');
    console.log('publishing: the site checkout is current and GitHub takes a push');
} catch (e) {
    console.error(`publishing: not ready: ${String(e.stderr || e.message).trim()}`);
}

createServer(async (req, res) => {
    if (req.headers['tailscale-user-login'] !== OWNER) return res.writeHead(403).end('Not yours');
    try {
        const url = new URL(req.url, 'http://x');
        const path = normalize(decodeURIComponent(url.pathname));
        if (path.startsWith('/api/')) {
            if (req.method === 'POST') {
                if (req.headers['x-editor'] !== '1') throw new Fail(403, 'Not from the editor');
                if (path === '/api/picture') return json(res, 200, upload(await body(req, true)));
                const data = await body(req);
                if (path === '/api/trash') return json(res, 200, trash(data));
                if (path === '/api/save') return json(res, 200, save(data));
                if (path === '/api/publish') return json(res, 200, publish(data));
            } else if (path.startsWith('/api/picture/') && isPicture(path.slice(13))) {
                return sendFile(req, res, join(pictures, path.slice(13)));
            } else if (path === '/api/notes') return json(res, 200, list());
            else if (path === '/api/note') return json(res, 200, open(url.searchParams.get('name')));
            else if (path === '/api/hash') return json(res, 200, { hash: read(url.searchParams.get('name')).hash });
            throw new Fail(404, 'Not found');
        }
        if (path === '/' || /^\/(ideas|published)\/?$/.test(path) || path.startsWith('/e/')) return sendFile(req, res, join(HERE, 'index.html'));
        if (path === '/editor.js' || path === '/editor.css') return sendFile(req, res, join(HERE, path));
        // the site's own stylesheet, fonts and images, so the page looks as the published one does
        if (path.split('/').some(s => s.startsWith('.') || s.startsWith('_'))) return res.writeHead(404).end('Not found');
        sendFile(req, res, join(ROOT, path));
    } catch (e) {
        if (!(e instanceof Fail)) console.error(e);
        json(res, e instanceof Fail ? e.status : 500, { error: e instanceof Fail ? e.message : 'Something went wrong on the mini' });
    }
}).listen(PORT, '127.0.0.1', () => console.log(`editor on http://127.0.0.1:${PORT}/ for ${OWNER}`));
